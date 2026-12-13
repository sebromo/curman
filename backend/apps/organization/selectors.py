from typing import Any

from django.db.models import Q
from django.utils import timezone

from .models import CommitteeMembership, OrganizationalUnit, UserPersonLink


def unit_tree(units: Any = None) -> list[dict[str, Any]]:
    """Nested structure of the given units (default: all). Units whose parent is not in the
    set become roots, so a scoped user sees their subtree as the top level."""
    rows = list(units if units is not None else OrganizationalUnit.objects.select_related("type"))
    nodes = {
        u.pk: {
            "id": u.pk,
            "code": u.code,
            "name": u.name,
            "type": u.type.code,
            "is_active": u.is_active,
            "children": [],
        }
        for u in rows
    }
    roots: list[dict[str, Any]] = []
    for u in rows:
        target = nodes.get(u.parent_id) if u.parent_id else None
        (target["children"] if target else roots).append(nodes[u.pk])
    return roots


def descendants(unit: OrganizationalUnit) -> Any:
    return OrganizationalUnit.objects.filter(path__startswith=unit.path)


def person_for_user(user: Any) -> Any:
    """The institutional person explicitly linked to a login account, or None."""
    if user is None or not getattr(user, "pk", None):
        return None
    link = (
        UserPersonLink.objects.select_related("person")
        .filter(user_id=user.pk, ended_at__isnull=True)
        .first()
    )
    return link.person if link else None


def users_for_person(person_id: int) -> list[int]:
    """Login accounts currently linked to a person (at most one)."""
    return list(
        UserPersonLink.objects.filter(person_id=person_id, ended_at__isnull=True).values_list(
            "user_id", flat=True
        )
    )


def is_active_committee_member(person_id: int, committee_id: int, on: Any = None) -> bool:
    day = on or timezone.localdate()
    return CommitteeMembership.objects.filter(
        Q(end_date__isnull=True) | Q(end_date__gte=day),
        committee_id=committee_id,
        person_id=person_id,
        start_date__lte=day,
    ).exists()
