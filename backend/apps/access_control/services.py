"""Central authorization: roles grant Django permissions, optionally scoped to an org subtree."""

from datetime import date
from typing import Any

from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext as _

from apps.audit import services as audit
from apps.identity.models import User
from apps.organization.models import OrganizationalUnit

from .models import Role, RoleAssignment, ScopeType


def _grants(user: User, perm: str) -> list[RoleAssignment]:
    app_label, _sep, codename = perm.partition(".")
    return list(
        RoleAssignment.objects.active()
        .filter(
            user=user,
            role__permissions__content_type__app_label=app_label,
            role__permissions__codename=codename,
        )
        .select_related("scope_unit")
    )


def has_permission(user: Any, perm: str, unit: OrganizationalUnit | None = None) -> bool:
    """True if `user` holds `perm` — globally when `unit` is None (any scope counts), otherwise
    only if one of the grants covers `unit` (institution scope, or an ancestor-or-self unit)."""
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return False
    if user.is_superuser:
        return True
    grants = _grants(user, perm)
    if unit is None:
        return bool(grants)
    return any(
        g.scope_type == ScopeType.INSTITUTION
        or (g.scope_unit is not None and unit.path.startswith(g.scope_unit.path))
        for g in grants
    )


def has_institution_scope(user: Any, perm: str) -> bool:
    """True only for superusers or an institution-wide grant (needed for root-level operations)."""
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return False
    return bool(user.is_superuser) or any(
        g.scope_type == ScopeType.INSTITUTION for g in _grants(user, perm)
    )


def require(user: User, perm: str, unit: OrganizationalUnit | None = None) -> None:
    if not has_permission(user, perm, unit):
        raise PermissionDenied


def scope_q(user: Any, perm: str, lookup: str) -> Q | None:
    """None = unrestricted. Otherwise a Q limiting rows to the user's granted subtrees, where
    `lookup` is the ORM path to the unit's `path` field (e.g. "responsible_unit__path")."""
    if user.is_superuser:
        return None
    grants = _grants(user, perm)
    if any(g.scope_type == ScopeType.INSTITUTION for g in grants):
        return None
    q = Q(pk__in=[])
    for g in grants:
        if g.scope_unit is not None:
            q |= Q(**{f"{lookup}__startswith": g.scope_unit.path})
    return q


def permission_codenames(user: User) -> list[str]:
    rows = (
        Permission.objects.filter(
            roles__assignments__in=RoleAssignment.objects.active().filter(user=user)
        )
        .values_list("content_type__app_label", "codename")
        .distinct()
    )
    return sorted(f"{app}.{code}" for app, code in rows)


def require_institution_scope(user: Any, perm: str) -> None:
    """Institution-wide operations need an institution-wide grant (or superuser)."""
    if not has_institution_scope(user, perm):
        raise PermissionDenied


def _require_holds_role_permissions(
    actor: User, role: Role, unit: OrganizationalUnit | None
) -> None:
    """No privilege escalation: an actor can only hand out permissions it holds over the same
    scope (institution-wide for institution-wide assignments)."""
    if actor.is_superuser:
        return
    for app, code in role.permissions.values_list("content_type__app_label", "codename"):
        perm = f"{app}.{code}"
        allowed = (
            has_institution_scope(actor, perm)
            if unit is None
            else has_permission(actor, perm, unit)
        )
        if not allowed:
            raise PermissionDenied(
                _("You cannot assign a role with permissions you do not hold: %(perm)s.")
                % {"perm": perm}
            )


@transaction.atomic
def assign_role(
    *,
    user_id: int,
    role_id: int,
    scope_unit_id: int | None,
    start_date: date | None,
    end_date: date | None,
    actor: User,
) -> RoleAssignment:
    perm = "access_control.add_roleassignment"
    unit = OrganizationalUnit.objects.get(pk=scope_unit_id) if scope_unit_id else None
    if unit is None:
        require_institution_scope(actor, perm)
    else:
        require(actor, perm, unit)
    role = Role.objects.get(pk=role_id)
    _require_holds_role_permissions(actor, role, unit)
    target = User.objects.select_for_update().get(pk=user_id)
    if not target.is_active:
        raise ValidationError(_("Roles cannot be assigned to an inactive account."))
    assignment = RoleAssignment(
        user=target,
        role=role,
        scope_unit=unit,
        assigned_by=actor,
        scope_type=ScopeType.UNIT if unit else ScopeType.INSTITUTION,
    )
    if start_date:
        assignment.start_date = start_date
    assignment.end_date = end_date
    if end_date and end_date < assignment.start_date:
        raise ValidationError(_("The end date cannot precede the start date."))
    # Overlapping periods are refused by the `access_assignment_no_overlap` constraint; checking
    # it first turns that into a readable error (the user row lock above serializes the race).
    assignment.validate_constraints()
    assignment.save()
    audit.record(
        actor=actor,
        action="access.assign_role",
        entity=assignment,
        changes={"user": user_id, "role": role_id, "scope_unit": scope_unit_id},
    )
    return assignment


@transaction.atomic
def revoke_assignment(*, assignment_id: int, actor: User) -> RoleAssignment:
    assignment = (
        RoleAssignment.objects.select_for_update(of=("self",))
        .select_related("scope_unit")
        .get(pk=assignment_id)
    )
    perm = "access_control.change_roleassignment"
    if assignment.scope_unit is None:
        require_institution_scope(actor, perm)
    else:
        require(actor, perm, assignment.scope_unit)
    if not assignment.is_active:
        raise ValidationError(_("The assignment is already revoked."))
    assignment.is_active = False
    assignment.save(update_fields=["is_active"])
    audit.record(actor=actor, action="access.revoke_role", entity=assignment)
    return assignment


@transaction.atomic
def save_role(
    *, role: Role | None, data: dict[str, Any], permissions: list[Permission], actor: User
) -> Role:
    """Roles apply institution-wide, so managing them needs institution scope, and nobody can
    put into a role a permission they do not hold institution-wide."""
    perm = "access_control.add_role" if role is None else "access_control.change_role"
    require_institution_scope(actor, perm)
    if role is not None and role.is_system and not actor.is_superuser:
        raise PermissionDenied(_("System roles are maintained by seed_roles."))
    if not actor.is_superuser:
        for p in permissions:
            if not has_institution_scope(actor, f"{p.content_type.app_label}.{p.codename}"):
                raise PermissionDenied(
                    _("You cannot grant a permission you do not hold: %(perm)s.")
                    % {"perm": f"{p.content_type.app_label}.{p.codename}"}
                )
    before = audit.snapshot(role) if role is not None else {}
    target = role or Role()
    for name, value in data.items():
        setattr(target, name, value)
    target.save()
    target.permissions.set(permissions)
    audit.record(
        actor=actor,
        action="access.save_role",
        entity=target,
        changes={
            **audit.diff(before, audit.snapshot(target)),
            "permissions": sorted(f"{p.content_type.app_label}.{p.codename}" for p in permissions),
        },
    )
    return target
