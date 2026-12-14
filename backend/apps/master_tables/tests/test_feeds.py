"""Indicators fed by dataset views: mapping checks, pushing observations and revisions, scope."""

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import translation
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.indicators.models import IndicatorObservation
from apps.indicators.tests.test_indicators import published_definition
from apps.master_tables import feeds
from apps.master_tables.models import MasterTableDefinition, TableIndicatorFeed, TableView
from apps.organization.models import OrganizationalUnit

from .test_views_analysis import VIEW_PERMS, data, definition, lab  # noqa: F401

pytestmark = pytest.mark.django_db

URL = "/api/v1/master-tables/feeds/"
FEED_PERMS = [
    *VIEW_PERMS,
    "master_tables.view_tableindicatorfeed",
    "master_tables.add_tableindicatorfeed",
    "master_tables.change_tableindicatorfeed",
    "indicators.add_indicatorobservation",
    "indicators.change_indicatorobservation",
]
BY_PERIOD_AND_UNIT = {
    "group_by": ["period", "unit_code"],
    "aggregates": [
        {"code": "n_passed", "fn": "sum", "column": "passed"},
        {"code": "n_enrolled", "fn": "sum", "column": "enrolled"},
    ],
}


@pytest.fixture
def view(definition: MasterTableDefinition, admin: User) -> TableView:  # noqa: F811
    spec = {**BY_PERIOD_AND_UNIT, "filters": [{"column": "unit_code", "op": "eq", "value": "DEP"}]}
    return TableView.objects.create(
        definition=definition, name="Pass rate", created_by=admin, spec=spec
    )


@pytest.fixture
def author(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> User:
    user = make_user("author")
    grant(user, FEED_PERMS, faculty)
    return user


def _feed(view: TableView, author: User, **fields: Any) -> TableIndicatorFeed:
    return TableIndicatorFeed.objects.create(
        view=view,
        indicator_code="completion-rate",
        unit_column="unit_code",
        numerator_column="n_passed",
        denominator_column="n_enrolled",
        created_by=author,
        **fields,
    )


def test_push_records_then_revises_only_what_changed(
    view: TableView,
    data: None,  # noqa: F811
    author: User,
    admin: User,
    faculty: OrganizationalUnit,
    dept: OrganizationalUnit,
) -> None:
    indicator = published_definition(faculty, admin)
    feed = _feed(view, author)

    assert feeds.push(feed_id=feed.pk, actor=author) == {"created": 2, "revised": 0, "unchanged": 0}
    observation = IndicatorObservation.objects.get(definition=indicator, period="2025-2")
    assert observation.responsible_unit == dept
    latest = observation.revisions.get()
    assert latest.value == Decimal("66.6667")  # (30 + 10) / (40 + 20) as a percentage
    assert "Pass rate" in latest.source

    # Pushing again changes nothing; a changed view adds a revision, never overwrites.
    assert feeds.push(feed_id=feed.pk, actor=author) == {"created": 0, "revised": 0, "unchanged": 2}
    view.spec["aggregates"] = [
        {"code": "n_passed", "fn": "min", "column": "passed"},
        {"code": "n_enrolled", "fn": "sum", "column": "enrolled"},
    ]
    view.save()
    assert feeds.push(feed_id=feed.pk, actor=author) == {"created": 0, "revised": 2, "unchanged": 0}
    assert observation.revisions.count() == 2
    feed.refresh_from_db()
    assert feed.last_pushed_at is not None


def test_a_bad_row_rolls_back_the_whole_push(
    view: TableView,
    data: None,  # noqa: F811
    author: User,
    admin: User,
    faculty: OrganizationalUnit,
) -> None:
    published_definition(faculty, admin)
    view.spec = BY_PERIOD_AND_UNIT  # the lab's row has no "passed" values
    view.save()
    feed = _feed(view, author)
    with pytest.raises(ValidationError) as error:
        feeds.push(feed_id=feed.pk, actor=author)
    assert "LAB" not in str(error.value) and "2026-1" in str(error.value)
    assert not IndicatorObservation.objects.exists()


def test_pushing_needs_permission_to_record_observations(
    view: TableView,
    data: None,  # noqa: F811
    admin: User,
    faculty: OrganizationalUnit,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
) -> None:
    published_definition(faculty, admin)
    reader = make_user("reader")
    grant(reader, FEED_PERMS[:-2], faculty)
    feed = _feed(view, reader)
    with pytest.raises(PermissionDenied):
        feeds.push(feed_id=feed.pk, actor=reader)
    assert not IndicatorObservation.objects.exists()


@pytest.mark.parametrize(
    "body",
    [
        {"indicator_code": "nope"},
        {"period_column": "nope"},
        {"unit_column": "nope"},
        {"numerator_column": ""},
        {"denominator_column": "unit_code"},
    ],
)
def test_feeds_are_checked_against_the_view_and_the_indicator(
    body: dict[str, Any],
    view: TableView,
    data: None,  # noqa: F811
    author: User,
    admin: User,
    faculty: OrganizationalUnit,
    client_for: Callable[..., APIClient],
) -> None:
    published_definition(faculty, admin)
    payload = {
        "view": view.pk,
        "indicator_code": "completion-rate",
        "unit_column": "unit_code",
        "numerator_column": "n_passed",
        "denominator_column": "n_enrolled",
    }
    response = client_for(author).post(URL, {**payload, **body}, format="json")
    assert response.status_code == 400, response.content


def test_api_creates_and_pushes_a_feed_in_scope(
    view: TableView,
    data: None,  # noqa: F811
    author: User,
    admin: User,
    faculty: OrganizationalUnit,
    lab: OrganizationalUnit,  # noqa: F811
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[..., APIClient],
) -> None:
    published_definition(faculty, admin, measurement_type="count", numerator_definition="")
    created = client_for(author).post(
        URL,
        {
            "view": view.pk,
            "indicator_code": "completion-rate",
            "unit_column": "unit_code",
            "value_column": "n_enrolled",
        },
        format="json",
    )
    assert created.status_code == 201, created.content
    feed_id = created.json()["id"]
    assert TableIndicatorFeed.objects.get(pk=feed_id).created_by == author

    pushed = client_for(author).post(f"{URL}{feed_id}/push/")
    assert pushed.status_code == 200, pushed.content
    assert pushed.json() == {"created": 2, "revised": 0, "unchanged": 0}

    outsider = make_user("outsider")
    grant(outsider, FEED_PERMS, lab)
    assert client_for(outsider).post(f"{URL}{feed_id}/push/").status_code == 404


def test_push_refuses_a_partial_result(
    view: TableView,
    data: None,  # noqa: F811
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    admin: User,
    faculty: OrganizationalUnit,
    dept: OrganizationalUnit,
) -> None:
    """Someone who reads only one department's tables cannot push their part as the figure."""
    published_definition(faculty, admin)
    pusher = make_user("dept-only")
    grant(pusher, FEED_PERMS, dept)
    feed = _feed(view, pusher)
    with pytest.raises(ValidationError, match="LAB"):
        feeds.push(feed_id=feed.pk, actor=pusher)
    assert not IndicatorObservation.objects.exists()


def test_push_refuses_two_rows_for_the_same_period_and_unit(
    definition: MasterTableDefinition,  # noqa: F811
    data: None,  # noqa: F811
    author: User,
    admin: User,
    faculty: OrganizationalUnit,
) -> None:
    published_definition(faculty, admin)
    by_program = TableView.objects.create(
        definition=definition,
        name="By program",
        created_by=admin,
        spec={**BY_PERIOD_AND_UNIT, "group_by": ["period", "unit_code", "program"]},
    )
    feed = _feed(by_program, author)
    with translation.override("en"), pytest.raises(ValidationError) as caught:
        feeds.push(feed_id=feed.pk, actor=author)
    assert any("Group the view" in m for m in caught.value.messages)
    assert not IndicatorObservation.objects.exists()


def test_push_needs_the_indicators_module(
    view: TableView,
    data: None,  # noqa: F811
    author: User,
    admin: User,
    faculty: OrganizationalUnit,
) -> None:
    from apps.module_registry.models import ModuleState

    published_definition(faculty, admin)
    feed = _feed(view, author)
    ModuleState.objects.update_or_create(code="indicators", defaults={"enabled": False})
    with translation.override("en"), pytest.raises(ValidationError, match="indicators module"):
        feeds.push(feed_id=feed.pk, actor=author)
