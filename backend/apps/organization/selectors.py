from dataclasses import dataclass
from typing import Any

from django.db.models import Count, Prefetch, Q, QuerySet
from django.utils import timezone

from apps.identity.models import User

from .models import (
    AcademicPeriod,
    Appointment,
    Committee,
    CommitteeMembership,
    InstitutionProfile,
    OrganizationalUnit,
    Person,
    UnitType,
)


def people_with_accounts() -> QuerySet[Person]:
    """People with their account and current positions loaded (see `current_positions`)."""
    today = timezone.localdate()
    return Person.objects.select_related("user").prefetch_related(
        Prefetch(
            "appointments",
            queryset=Appointment.objects.filter(
                Q(end_date__isnull=True) | Q(end_date__gte=today), start_date__lte=today
            ).select_related("unit"),
            to_attr="current_appointments",
        )
    )


def current_positions(person: Person) -> list[str]:
    """ "Position — unit" of the person's current appointments."""
    appointments = getattr(person, "current_appointments", None)
    if appointments is None:
        today = timezone.localdate()
        appointments = person.appointments.filter(
            Q(end_date__isnull=True) | Q(end_date__gte=today), start_date__lte=today
        ).select_related("unit")
    return [f"{a.position} — {a.unit.name}" for a in appointments]


def person_of(user: User) -> Person | None:
    """The person an account belongs to (None only for superusers and legacy accounts)."""
    return Person.objects.filter(user=user).first()


def linked_user_ids() -> QuerySet[Person, Any]:
    """Ids of accounts that belong to a person (for `pk__in` filters)."""
    return Person.objects.filter(user__isnull=False).values("user_id")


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
    """The institutional person a login account belongs to (`Person.user`), or None."""
    if user is None or not getattr(user, "pk", None):
        return None
    return Person.objects.filter(user_id=user.pk).first()


def users_for_person(person_id: int) -> list[int]:
    """The login account of a person, as a list (empty or one id)."""
    return list(
        Person.objects.filter(pk=person_id, user__isnull=False).values_list("user_id", flat=True)
    )


def is_active_committee_member(person_id: int, committee_id: int, on: Any = None) -> bool:
    day = on or timezone.localdate()
    return CommitteeMembership.objects.filter(
        Q(end_date__isnull=True) | Q(end_date__gte=day),
        committee_id=committee_id,
        person_id=person_id,
        start_date__lte=day,
    ).exists()


# --- Institutional setup -------------------------------------------------------------------
# The foundational sections of the institution, in the order an institution normally configures
# them. `requires` lists the sections whose records a section's forms need (a unit needs a unit
# type; a committee needs a responsible unit). `required` separates what the platform needs to
# operate from what is recommended. The permission and scope rules are applied by the view.


@dataclass(frozen=True)
class SetupArea:
    code: str
    required: bool
    requires: tuple[str, ...]
    view_permission: str | None  # None: readable by every signed-in user
    add_permission: str
    scope_lookup: str | None = None  # ORM path to the unit's `path` for scoped counts


SETUP_AREAS: tuple[SetupArea, ...] = (
    SetupArea("institution", True, (), None, "organization.change_institutionprofile"),
    SetupArea("unit_types", True, (), "organization.view_unittype", "organization.add_unittype"),
    SetupArea(
        "units",
        True,
        ("unit_types",),
        "organization.view_organizationalunit",
        "organization.add_organizationalunit",
        "path",
    ),
    SetupArea(
        "periods", True, (), "organization.view_academicperiod", "organization.add_academicperiod"
    ),
    SetupArea("people", False, (), "organization.view_person", "organization.add_person"),
    SetupArea(
        "committees",
        False,
        ("units",),
        "organization.view_committee",
        "organization.add_committee",
        "responsible_unit__path",
    ),
)

_SETUP_QUERYSETS: dict[str, Any] = {
    "unit_types": UnitType.objects.all(),
    "units": OrganizationalUnit.objects.all(),
    "periods": AcademicPeriod.objects.all(),
    "people": Person.objects.all(),
    "committees": Committee.objects.all(),
}


def setup_counts(area: SetupArea, scope: Q | None = None) -> tuple[int, int]:
    """(total, active) records of a foundational section, limited to `scope` when given."""
    if area.code == "institution":
        exists = InstitutionProfile.objects.exists()
        return int(exists), int(exists)
    qs = _SETUP_QUERYSETS[area.code].all()
    if scope is not None:
        qs = qs.filter(scope)
    counts = qs.aggregate(total=Count("pk"), active=Count("pk", filter=Q(is_active=True)))
    return counts["total"], counts["active"]
