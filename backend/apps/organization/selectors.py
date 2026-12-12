from typing import Any

from .models import OrganizationalUnit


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
