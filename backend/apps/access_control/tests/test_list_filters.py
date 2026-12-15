"""Search, ordering and exact-match filters shared by every scoped list endpoint."""

from collections.abc import Callable

import pytest
from rest_framework.test import APIClient

from apps.access_control.filters import ListOrderingFilter, ListSearchFilter
from apps.identity.models import User
from apps.indicators.views import IndicatorObservationViewSet
from apps.organization.models import OrganizationalUnit

pytestmark = pytest.mark.django_db

URL = "/api/v1/organization/units/"


@pytest.fixture
def units(make_unit: Callable[..., OrganizationalUnit]) -> list[OrganizationalUnit]:
    beta = make_unit("B")
    beta.name = "Beta sciences"
    beta.save()
    alpha = make_unit("A")
    alpha.name = "Alpha arts"
    alpha.save()
    gamma = make_unit("C", alpha)
    gamma.name = "Gamma arts lab"
    gamma.is_active = False
    gamma.save()
    return [alpha, beta, gamma]


def _codes(client: APIClient, query: str) -> list[str]:
    response = client.get(URL + query)
    assert response.status_code == 200, response.content
    return [row["code"] for row in response.json()["results"]]


def test_search_matches_every_word(
    admin: User, client_for: Callable[..., APIClient], units: list[OrganizationalUnit]
) -> None:
    client = client_for(admin)
    assert sorted(_codes(client, "?search=arts")) == ["A", "C"]
    assert _codes(client, "?search=arts lab") == ["C"]
    assert _codes(client, "?search=nothing") == []


def test_search_ignores_accents_in_both_directions(
    admin: User, client_for: Callable[..., APIClient], make_unit: Callable[..., OrganizationalUnit]
) -> None:
    unit = make_unit("D")
    unit.name = "Facultad de Educación"
    unit.save()
    client = client_for(admin)
    assert _codes(client, "?search=educacion") == ["D"]
    assert _codes(client, "?search=EDUCACIÓN") == ["D"]
    assert _codes(client, "?search=facultád") == ["D"]


def test_search_applies_unaccent_only_to_text_fields() -> None:
    from apps.organization.models import OrganizationalUnit as Unit

    search = ListSearchFilter()
    queryset = Unit.objects.all()
    assert search.construct_search("name", queryset) == "name__unaccent__icontains"
    assert search.construct_search("parent__code", queryset) == "parent__code__unaccent__icontains"
    assert search.construct_search("id", queryset) == "id__icontains"
    assert search.construct_search("=code", queryset) == "code__iexact"


def test_ordering_by_a_returned_column_in_both_directions(
    admin: User, client_for: Callable[..., APIClient], units: list[OrganizationalUnit]
) -> None:
    client = client_for(admin)
    assert _codes(client, "?ordering=name") == ["A", "B", "C"]
    assert _codes(client, "?ordering=-name") == ["C", "B", "A"]
    assert _codes(client, "?ordering=-code") == ["C", "B", "A"]


def test_unknown_or_unsafe_ordering_is_ignored(
    admin: User, client_for: Callable[..., APIClient], units: list[OrganizationalUnit]
) -> None:
    client = client_for(admin)
    default = _codes(client, "")
    # Not a field, a relation path, and a column the serializer does not return.
    for query in ("?ordering=nope", "?ordering=type__name", "?ordering=parent", "?ordering=xyz"):
        assert _codes(client, query) == default


def test_exact_filters_combine_with_search_and_ordering(
    admin: User, client_for: Callable[..., APIClient], units: list[OrganizationalUnit]
) -> None:
    client = client_for(admin)
    assert _codes(client, "?is_active=true&ordering=-name") == ["B", "A"]
    assert _codes(client, "?is_active=false&search=arts") == ["C"]
    # A value of the wrong type gives an empty list, not an error.
    assert _codes(client, "?parent=not-a-number") == []


def test_list_parameters_never_hide_a_record_from_retrieve(
    admin: User, client_for: Callable[..., APIClient], units: list[OrganizationalUnit]
) -> None:
    response = client_for(admin).get(f"{URL}{units[0].pk}/?search=nothing&is_active=false")
    assert response.status_code == 200
    assert response.json()["code"] == "A"


def test_filters_never_widen_scope(
    make_user: Callable[..., User],
    grant: Callable[..., object],
    client_for: Callable[..., APIClient],
    units: list[OrganizationalUnit],
) -> None:
    alpha, _beta, _gamma = units
    user = make_user("scoped")
    grant(user, ["organization.view_organizationalunit"], alpha)
    client = client_for(user)
    assert sorted(_codes(client, "?ordering=name")) == ["A", "C"]
    assert _codes(client, "?search=sciences") == []


def test_sortable_fields_use_response_names_and_follow_forward_relations() -> None:
    view = IndicatorObservationViewSet()
    view.action = "list"
    assert view.queryset is not None
    fields = ListOrderingFilter().sortable_fields(view.queryset, view)
    assert fields["definition_code"] == "definition__code"
    assert fields["period"] == "period"
    # Relation ids and computed values are never sortable.
    assert "definition" not in fields
    assert all("__" not in name for name in fields)
