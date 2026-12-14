from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit import services as audit
from apps.identity.models import User

from .models import (
    AcademicPeriod,
    Appointment,
    InstitutionProfile,
    OrganizationalUnit,
    Person,
    UnitReorganization,
)


@transaction.atomic
def reassign_unit(
    *, unit_id: int, new_parent_id: int | None, effective_date: date, reason: str, actor: User
) -> OrganizationalUnit:
    """Moves a unit (and its subtree) under a new parent, keeping a history record."""
    unit = OrganizationalUnit.objects.select_for_update().get(pk=unit_id)
    new_parent = (
        OrganizationalUnit.objects.select_for_update().get(pk=new_parent_id)
        if new_parent_id
        else None
    )
    if new_parent is not None and new_parent.path.startswith(unit.path):
        raise ValidationError(_("A unit cannot be moved under itself or one of its descendants."))
    if new_parent is not None and not new_parent.is_active:
        raise ValidationError(_("The new parent unit is inactive."))
    old_parent_id, old_path = unit.parent_id, unit.path
    new_path = f"{new_parent.path if new_parent else '/'}{unit.pk}/"

    subtree = list(OrganizationalUnit.objects.select_for_update().filter(path__startswith=old_path))
    for node in subtree:
        node.path = new_path + node.path[len(old_path) :]
    unit.parent = new_parent
    OrganizationalUnit.objects.bulk_update(subtree, ["path"])
    OrganizationalUnit.objects.filter(pk=unit.pk).update(parent=new_parent, path=new_path)
    unit.refresh_from_db()

    UnitReorganization.objects.create(
        unit=unit,
        old_parent_id=old_parent_id,
        new_parent=new_parent,
        effective_date=effective_date,
        reason=reason,
        performed_by=actor,
    )
    audit.record(
        actor=actor,
        action="organization.reassign_unit",
        entity=unit,
        changes={"parent": [old_parent_id, new_parent_id]},
        context=reason,
    )
    return unit


@transaction.atomic
def deactivate_unit(*, unit_id: int, actor: User) -> OrganizationalUnit:
    unit = OrganizationalUnit.objects.select_for_update().get(pk=unit_id)
    if unit.children.filter(is_active=True).exists():
        raise ValidationError(_("Deactivate or move the active child units first."))
    unit.is_active = False
    unit.effective_until = unit.effective_until or timezone.localdate()
    unit.save()
    audit.record(actor=actor, action="organization.deactivate_unit", entity=unit)
    return unit


# --- People (callers authorize) --------------------------------------------------------------
#
# `Person` is the authoritative record of an individual (ADR 0003). The account side of these
# operations (creating the account, keeping it in step) is in `access_control.people`, which
# calls these functions.

PERSON_FIELDS = ("person_type", "first_name", "last_name", "institutional_code", "email")


def normalize_email(value: object) -> str:
    """The one normalization of e-mail addresses: trimmed and in lower case."""
    return str(value or "").strip().lower()


def _apply_person_data(person: Person, data: dict[str, object]) -> bool:
    """Sets the given fields; returns True if the e-mail changed (it is then unverified)."""
    old_email = person.email
    for field in PERSON_FIELDS:
        if field in data:
            value = data[field]
            setattr(person, field, value.strip() if isinstance(value, str) else value)
    person.email = normalize_email(person.email)
    changed = person.email != old_email
    if changed:
        person.email_verified_at = None
    if person.user_id is not None and not person.email:
        raise ValidationError({"email": _("A person with an account needs an e-mail address.")})
    if person.email and Person.objects.filter(email=person.email).exclude(pk=person.pk).exists():
        raise ValidationError({"email": _("Another person already has this e-mail address.")})
    person.full_clean(exclude=["user"])
    return changed


def _save_person(person: Person) -> None:
    try:
        with transaction.atomic():
            person.save()
    except IntegrityError:
        # A concurrent request took the address between the check and the save.
        raise ValidationError(
            {"email": _("Another person already has this e-mail address.")}
        ) from None


@transaction.atomic
def create_person(*, data: dict[str, object], actor: User) -> Person:
    person = Person()
    _apply_person_data(person, data)
    _save_person(person)
    audit.record(actor=actor, action="create", entity=person, changes=audit.snapshot(person))
    return person


@transaction.atomic
def update_person(*, person_id: int, data: dict[str, object], actor: User) -> Person:
    """Updates the person. An e-mail change is recorded with both values and leaves the new
    address unverified."""
    person = Person.objects.select_for_update().get(pk=person_id)
    before = audit.snapshot(person)
    email_changed = _apply_person_data(person, data)
    _save_person(person)
    audit.record(
        actor=actor,
        action="organization.change_email" if email_changed else "update",
        entity=person,
        changes=audit.diff(before, audit.snapshot(person)),
    )
    return person


@transaction.atomic
def set_person_active(*, person_id: int, active: bool, actor: User, reason: str = "") -> Person:
    """Deactivation is temporary and reversible; the person and their history stay. An
    inactive person cannot sign in, whatever their account's own status."""
    person = Person.objects.select_for_update().get(pk=person_id)
    if person.is_active == active:
        raise ValidationError(
            _("The person is already active.") if active else _("The person is already inactive.")
        )
    if not active and person.user_id is not None and person.user_id == actor.pk:
        raise ValidationError(_("You cannot deactivate yourself."))
    person.is_active = active
    person.save(update_fields=["is_active", "updated_at"])
    audit.record(
        actor=actor,
        action="organization.activate_person" if active else "organization.deactivate_person",
        entity=person,
        changes={"is_active": [not active, active]},
        context=reason,
    )
    return person


@transaction.atomic
def delete_person(*, person_id: int, actor: User) -> None:
    """Deletes a person registered by mistake. Refused when they have an account or anything
    refers to them (positions, committees, responsibilities in any module): deactivate them."""
    person = Person.objects.select_for_update().get(pk=person_id)
    if person.user_id is not None:
        raise ValidationError(
            _("A person with an account cannot be deleted. Deactivate them instead.")
        )
    snapshot = audit.snapshot(person)
    label = str(person)
    try:
        with transaction.atomic():
            person.delete()
    except ProtectedError:
        raise ValidationError(
            _(
                "This person has recorded history (positions, committees or responsibilities) "
                "and cannot be deleted. Deactivate them instead."
            )
        ) from None
    audit.record(
        actor=actor,
        action="delete",
        entity_type="organization.person",
        entity_id=str(person_id),
        entity_label=label,
        changes=snapshot,
    )


@transaction.atomic
def create_appointment(
    *, person_id: int, unit_id: int, position: str, start_date: date, actor: User
) -> Appointment:
    """Records a position of a person in a unit (callers authorize over the unit)."""
    appointment = Appointment(
        person_id=person_id, unit_id=unit_id, position=position, start_date=start_date
    )
    appointment.full_clean()
    appointment.save()
    audit.record(
        actor=actor, action="create", entity=appointment, changes=audit.snapshot(appointment)
    )
    return appointment


@transaction.atomic
def attach_account(*, person_id: int, user_id: int, actor: User) -> Person:
    """Binds an account to a person, for good: the only way `Person.user` is set. Callers
    authorize (account administration). The database also enforces one account per person and
    one person per account."""
    person = Person.objects.select_for_update().get(pk=person_id)
    if person.user_id is not None:
        raise ValidationError(_("This person already has an account."))
    if Person.objects.filter(user_id=user_id).exists():
        raise ValidationError(_("This account already belongs to a person."))
    if not person.email:
        raise ValidationError({"email": _("An e-mail address is needed to create an account.")})
    person.user_id = user_id
    try:
        with transaction.atomic():
            person.save(update_fields=["user", "updated_at"])
    except IntegrityError:
        raise ValidationError(_("This person already has an account.")) from None
    audit.record(
        actor=actor,
        action="organization.attach_account",
        entity=person,
        changes={"user": [None, user_id]},
    )
    return person


def person_account(person_id: int) -> int | None:
    """Id of the person's account, if any."""
    return Person.objects.filter(pk=person_id).values_list("user_id", flat=True).first()


@transaction.atomic
def mark_email_verified(*, person_id: int, email: str) -> bool:
    """Records that the person proved control of `email`, if it is still their address."""
    person = Person.objects.select_for_update().get(pk=person_id)
    if person.email != normalize_email(email):
        return False
    if person.email_verified_at is None:
        person.email_verified_at = timezone.now()
        person.save(update_fields=["email_verified_at", "updated_at"])
        audit.record(actor=None, action="organization.verify_email", entity=person)
    return True


# --- Institutional configuration (callers authorize: institution-wide permission) -----------

PROFILE_FIELDS = (
    "name",
    "short_name",
    "legal_character",
    "snies_code",
    "tax_id",
    "city",
    "website",
    "primary_color",
    "secondary_color",
)
LOGO_MAX_BYTES = 512 * 1024
# Raster formats only: SVG can carry scripts.
_LOGO_SIGNATURES = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}


def normalize_website(value: str) -> str:
    """Accepts a bare domain ("example.edu") by assuming HTTPS, as browsers do."""
    value = value.strip()
    if value and "://" not in value:
        value = f"https://{value}"
    return value


def current_profile() -> InstitutionProfile | None:
    return InstitutionProfile.objects.first()


@transaction.atomic
def save_institution_profile(*, data: dict[str, object], actor: User) -> InstitutionProfile:
    profile = InstitutionProfile.objects.select_for_update().first()
    created = profile is None
    if profile is None:
        profile = InstitutionProfile()
    before = audit.snapshot(profile)
    for field in PROFILE_FIELDS:
        if field in data:
            setattr(profile, field, data[field])
    profile.website = normalize_website(profile.website)
    profile.full_clean()
    profile.save()
    audit.record(
        actor=actor,
        action="create" if created else "update",
        entity=profile,
        changes=audit.diff(before, audit.snapshot(profile)),
    )
    return profile


@transaction.atomic
def set_institution_logo(*, content: bytes | None, actor: User) -> InstitutionProfile:
    profile = InstitutionProfile.objects.select_for_update().first()
    if profile is None:
        raise ValidationError(_("Configure the institution profile first."))
    if content is None:
        profile.logo, profile.logo_content_type = None, ""
    else:
        if len(content) > LOGO_MAX_BYTES:
            raise ValidationError(_("The logo must not exceed 512 KB."))
        kind = next((t for sig, t in _LOGO_SIGNATURES.items() if content.startswith(sig)), None)
        if kind is None:
            raise ValidationError(_("The logo must be a PNG or JPEG image."))
        profile.logo, profile.logo_content_type = content, kind
    profile.save(update_fields=["logo", "logo_content_type", "updated_at"])
    audit.record(
        actor=actor,
        action="organization.set_logo",
        entity=profile,
        changes={"logo": profile.logo_content_type or None},
    )
    return profile


@transaction.atomic
def set_current_period(*, period_id: int, actor: User) -> AcademicPeriod:
    period = AcademicPeriod.objects.select_for_update().get(pk=period_id)
    if not period.is_active:
        raise ValidationError(_("An inactive period cannot be the current one."))
    previous = list(
        AcademicPeriod.objects.select_for_update().filter(is_current=True).exclude(pk=period.pk)
    )
    AcademicPeriod.objects.filter(pk__in=[p.pk for p in previous]).update(is_current=False)
    period.is_current = True
    period.save(update_fields=["is_current", "updated_at"])
    audit.record(
        actor=actor,
        action="organization.set_current_period",
        entity=period,
        changes={"previous": [p.code for p in previous]},
    )
    return period
