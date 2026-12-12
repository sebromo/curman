from datetime import date

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit import services as audit
from apps.identity.models import User

from .models import (
    AcademicPeriod,
    InstitutionProfile,
    OrganizationalUnit,
    Person,
    UnitReorganization,
    UserPersonLink,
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


@transaction.atomic
def link_user_to_person(*, user_id: int, person_id: int, actor: User) -> UserPersonLink:
    if not actor.has_perm("organization.add_userpersonlink"):
        raise PermissionDenied
    user = User.objects.select_for_update().get(pk=user_id)
    person = Person.objects.select_for_update().get(pk=person_id)
    if UserPersonLink.objects.filter(user=user, ended_at__isnull=True).exists():
        raise ValidationError(_("This account is already linked to a person."))
    if UserPersonLink.objects.filter(person=person, ended_at__isnull=True).exists():
        raise ValidationError(_("This person is already linked to an account."))
    link = UserPersonLink.objects.create(user=user, person=person, linked_by=actor)
    audit.record(
        actor=actor,
        action="organization.link_user",
        entity=link,
        changes={"user": user.pk, "person": person.pk},
    )
    return link


@transaction.atomic
def unlink_user_from_person(*, link_id: int, actor: User) -> UserPersonLink:
    if not actor.has_perm("organization.change_userpersonlink"):
        raise PermissionDenied
    link = UserPersonLink.objects.select_for_update().get(pk=link_id)
    if link.ended_at is not None:
        raise ValidationError(_("The link has already ended."))
    link.ended_at = timezone.now()
    link.save(update_fields=["ended_at"])
    audit.record(actor=actor, action="organization.unlink_user", entity=link)
    return link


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
