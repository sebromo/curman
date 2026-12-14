"""Copying dataset views, with their charts and feeds, to a new version of their format."""

from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.indicators.tests.test_indicators import published_definition
from apps.master_tables import services, versions
from apps.master_tables.models import (
    MasterTableDefinition,
    TableChart,
    TableIndicatorFeed,
    TableView,
)
from apps.organization.models import OrganizationalUnit

from .test_feeds import BY_PERIOD_AND_UNIT, FEED_PERMS
from .test_views_analysis import data, definition, lab  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def view(definition: MasterTableDefinition, admin: User, faculty: OrganizationalUnit) -> TableView:  # noqa: F811
    published_definition(faculty, admin)
    view = TableView.objects.create(
        definition=definition, name="Pass rate", created_by=admin, spec=BY_PERIOD_AND_UNIT
    )
    TableChart.objects.create(
        view=view, title="Passed", category="period", values=["n_passed"], created_by=admin
    )
    TableIndicatorFeed.objects.create(
        view=view,
        indicator_code="completion-rate",
        unit_column="unit_code",
        numerator_column="n_passed",
        denominator_column="n_enrolled",
        created_by=admin,
    )
    return view


def _next_version(
    current: MasterTableDefinition, admin: User, drop: str | None = None
) -> MasterTableDefinition:
    draft = services.new_version(definition_id=current.pk, actor=admin)
    if drop:
        draft.columns.get(code=drop).delete()
    return services.publish_definition(definition_id=draft.pk, actor=admin)


def test_view_is_copied_with_its_charts_and_feeds(
    view: TableView,
    definition: MasterTableDefinition,  # noqa: F811
    admin: User,
    faculty: OrganizationalUnit,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[..., APIClient],
) -> None:
    v2 = _next_version(definition, admin)
    author = make_user("author")
    grant(author, FEED_PERMS, faculty)
    url = f"/api/v1/master-tables/views/{view.pk}/copy-to-version/"

    listed = client_for(author).get(f"/api/v1/master-tables/views/{view.pk}/").json()
    assert listed["definition_status"] == "retired"
    # Without a version, the copy goes to the current published one.
    res = client_for(author).post(url, {}, format="json")
    assert res.status_code == 201, res.content
    copy = TableView.objects.get(pk=res.json()["id"])
    assert copy.definition == v2 and copy.source == view and copy.spec == view.spec
    assert list(copy.charts.values_list("title", flat=True)) == ["Passed"]
    assert copy.feeds.get().indicator_code == "completion-rate"
    # The original keeps reading the old version, with its charts and feeds.
    assert view.charts.count() == 1 and view.feeds.count() == 1

    again = client_for(author).post(url, {"definition": v2.pk}, format="json")
    assert again.status_code == 400
    same = client_for(author).post(url, {"definition": definition.pk}, format="json")
    assert same.status_code == 400


def test_a_view_that_no_longer_fits_is_not_copied(
    view: TableView,
    definition: MasterTableDefinition,  # noqa: F811
    admin: User,
) -> None:
    v2 = _next_version(definition, admin, drop="passed")
    with pytest.raises(ValidationError):
        versions.copy_view(view_id=view.pk, definition_id=v2.pk, actor=admin)
    assert not TableView.objects.filter(definition=v2).exists()
    assert not TableChart.objects.filter(view__definition=v2).exists()
