"""Regression tests: institution-wide assignment/revocation, scope, escalation and role editing."""

import datetime
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from apps.access_control import services
from apps.access_control.models import Role, RoleAssignment
from apps.identity.models import User
from apps.organization.models import OrganizationalUnit

pytestmark = pytest.mark.django_db

ASSIGN = ["access_control.add_roleassignment", "access_control.change_roleassignment"]
VIEWER_PERMS = ["evidence.view_evidenceitem"]


@pytest.fixture
def viewer_role() -> Role:
    from apps.access_control.serializers import permissions_for

    role = Role.objects.create(code="viewer", name="Viewer")
    role.permissions.set(permissions_for(VIEWER_PERMS))
    return role


@pytest.fixture
def unit_admin(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> User:
    user = make_user("unit-admin")
    grant(user, [*ASSIGN, *VIEWER_PERMS], faculty)
    return user


@pytest.fixture
def institution_admin(make_user: Callable[..., User], grant: Callable[..., Any]) -> User:
    user = make_user("inst-admin")
    grant(user, [*ASSIGN, *VIEWER_PERMS, "access_control.view_roleassignment"])
    return user


def assign(actor: User, target: User, role: Role, unit: OrganizationalUnit | None) -> Any:
    return services.assign_role(
        user_id=target.pk,
        role_id=role.pk,
        scope_unit_id=unit.pk if unit else None,
        start_date=None,
        end_date=None,
        actor=actor,
    )


def test_institution_wide_assignment_needs_institution_scope(
    unit_admin: User,
    institution_admin: User,
    viewer_role: Role,
    make_user: Callable[..., User],
) -> None:
    target = make_user("target")
    with pytest.raises(PermissionDenied):
        assign(unit_admin, target, viewer_role, None)
    assert assign(institution_admin, target, viewer_role, None).scope_unit is None


def test_unit_assignment_only_inside_actor_scope(
    unit_admin: User,
    viewer_role: Role,
    dept: OrganizationalUnit,
    other_faculty: OrganizationalUnit,
    make_user: Callable[..., User],
) -> None:
    target = make_user("target")
    assert assign(unit_admin, target, viewer_role, dept).scope_unit == dept  # descendant
    with pytest.raises(PermissionDenied):
        assign(unit_admin, target, viewer_role, other_faculty)


def test_institution_wide_revocation_needs_institution_scope(
    unit_admin: User,
    institution_admin: User,
    viewer_role: Role,
    make_user: Callable[..., User],
) -> None:
    assignment = assign(institution_admin, make_user("target"), viewer_role, None)
    with pytest.raises(PermissionDenied):
        services.revoke_assignment(assignment_id=assignment.pk, actor=unit_admin)
    revoked = services.revoke_assignment(assignment_id=assignment.pk, actor=institution_admin)
    assert revoked.is_active is False
    with pytest.raises(ValidationError):
        services.revoke_assignment(assignment_id=assignment.pk, actor=institution_admin)


def test_no_privilege_escalation_through_roles(
    unit_admin: User, faculty: OrganizationalUnit, make_user: Callable[..., User]
) -> None:
    from apps.access_control.serializers import permissions_for

    powerful = Role.objects.create(code="powerful", name="Powerful")
    powerful.permissions.set(permissions_for(["evidence.verify_evidenceversion"]))
    with pytest.raises(PermissionDenied):
        assign(unit_admin, make_user("target"), powerful, faculty)


def test_inactive_users_and_duplicates_are_refused(
    institution_admin: User, viewer_role: Role, make_user: Callable[..., User]
) -> None:
    inactive = make_user("gone", is_active=False)
    with pytest.raises(ValidationError):
        assign(institution_admin, inactive, viewer_role, None)
    target = make_user("target")
    assign(institution_admin, target, viewer_role, None)
    with pytest.raises(ValidationError):
        assign(institution_admin, target, viewer_role, None)


def assign_period(
    actor: User,
    target: User,
    role: Role,
    unit: OrganizationalUnit | None,
    start: datetime.date,
    end: datetime.date | None,
) -> Any:
    return services.assign_role(
        user_id=target.pk,
        role_id=role.pk,
        scope_unit_id=unit.pk if unit else None,
        start_date=start,
        end_date=end,
        actor=actor,
    )


def test_overlapping_periods_of_the_same_role_and_scope_are_refused(
    institution_admin: User,
    viewer_role: Role,
    make_user: Callable[..., User],
    faculty: OrganizationalUnit,
) -> None:
    target = make_user("target")
    d = datetime.date
    assign_period(institution_admin, target, viewer_role, None, d(2030, 1, 1), d(2030, 6, 30))
    # A future period that starts on the last day of the first one overlaps (dates inclusive).
    with pytest.raises(ValidationError) as err:
        assign_period(institution_admin, target, viewer_role, None, d(2030, 6, 30), None)
    overlap = next(
        c for c in RoleAssignment._meta.constraints if c.name == "access_assignment_no_overlap"
    )
    assert err.value.messages == [str(overlap.violation_error_message)]
    # The next day, another scope, or after a revocation, the role can be assigned again.
    assign_period(institution_admin, target, viewer_role, None, d(2030, 7, 1), None)
    unit_grant = assign_period(institution_admin, target, viewer_role, faculty, d(2030, 1, 1), None)
    services.revoke_assignment(assignment_id=unit_grant.pk, actor=institution_admin)
    assign_period(institution_admin, target, viewer_role, faculty, d(2030, 1, 1), None)


def test_database_refuses_overlapping_assignments_without_the_service(
    viewer_role: Role, make_user: Callable[..., User]
) -> None:
    target = make_user("target")
    RoleAssignment.objects.create(user=target, role=viewer_role)
    with pytest.raises(IntegrityError), transaction.atomic():
        RoleAssignment.objects.create(user=target, role=viewer_role)


def test_expired_and_revoked_assignments_grant_nothing(
    institution_admin: User, viewer_role: Role, make_user: Callable[..., User]
) -> None:
    target = make_user("target")
    assignment = assign(institution_admin, target, viewer_role, None)
    assert services.has_permission(target, VIEWER_PERMS[0])
    RoleAssignment.objects.filter(pk=assignment.pk).update(
        start_date=datetime.date(2020, 1, 1), end_date=datetime.date(2020, 12, 31)
    )
    assert not services.has_permission(target, VIEWER_PERMS[0])
    RoleAssignment.objects.filter(pk=assignment.pk).update(end_date=None, is_active=False)
    assert not services.has_permission(target, VIEWER_PERMS[0])


def test_inactive_account_loses_all_permissions(
    institution_admin: User, viewer_role: Role, make_user: Callable[..., User]
) -> None:
    target = make_user("target")
    assign(institution_admin, target, viewer_role, None)
    target.is_active = False
    target.save()
    assert not services.has_permission(target, VIEWER_PERMS[0])


def test_api_enforces_the_same_rules(
    unit_admin: User,
    viewer_role: Role,
    client_for: Callable[[User | None], APIClient],
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    faculty: OrganizationalUnit,
) -> None:
    grant(unit_admin, ["access_control.view_roleassignment"], faculty)
    client = client_for(unit_admin)
    target = make_user("target")
    response = client.post(
        "/api/v1/assignments/", {"user": target.pk, "role": viewer_role.pk}, format="json"
    )
    assert response.status_code == 403
    assert not RoleAssignment.objects.filter(user=target).exists()


def test_role_editing_needs_institution_scope_and_held_permissions(
    unit_admin: User,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[[User | None], APIClient],
    faculty: OrganizationalUnit,
) -> None:
    grant(unit_admin, ["access_control.add_role", "access_control.view_role"], faculty)
    response = client_for(unit_admin).post(
        "/api/v1/roles/", {"code": "x", "name": "X", "permission_codes": []}, format="json"
    )
    assert response.status_code == 403

    manager = make_user("role-manager")
    grant(manager, ["access_control.add_role", "access_control.view_role"])
    escalate = client_for(manager).post(
        "/api/v1/roles/",
        {"code": "y", "name": "Y", "permission_codes": ["audit.view_auditrecord"]},
        format="json",
    )
    assert escalate.status_code == 403
    ok = client_for(manager).post(
        "/api/v1/roles/",
        {"code": "z", "name": "Z", "permission_codes": ["access_control.view_role"]},
        format="json",
    )
    assert ok.status_code == 201, ok.json()
