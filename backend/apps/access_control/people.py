"""People and their accounts, managed together (ADR 0003).

`organization.Person` is the authoritative record of an individual; their account
(`identity.User`) is created only through them, belongs to them for good (`Person.user`) and
carries a copy of their names and e-mail kept in step here. Person and account have separate
lifecycles: deactivating a person stops them from signing in without touching the account's own
status, and reactivating the person does not undo an account suspension.

These use cases live here, not in `organization`, because they need account administration,
which depends on `organization`.
"""

from datetime import date
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from apps.identity.models import AccountStatus, User
from apps.organization import services as org_services
from apps.organization.models import OrganizationalUnit, Person

from . import accounts
from .models import AccountActivation, ActivationPurpose
from .services import has_permission, require_institution_scope


def _require(actor: User, perm: str, unit: OrganizationalUnit | None = None) -> None:
    if not has_permission(actor, perm, unit):
        raise PermissionDenied


def _first_appointment(person: Person, appointment: dict[str, Any], actor: User) -> None:
    unit = appointment.get("unit")
    if not isinstance(unit, OrganizationalUnit):
        raise ValidationError({"appointment_unit": _("Select the unit of the position.")})
    _require(actor, "organization.add_appointment", unit)
    if not unit.is_active:
        raise ValidationError({"appointment_unit": _("Select an active unit.")})
    start = appointment.get("start_date")
    position = str(appointment.get("position") or "").strip()
    if not position or not isinstance(start, date):
        raise ValidationError({"appointment_position": _("Give the position and its start date.")})
    org_services.create_appointment(
        person_id=person.pk, unit_id=unit.pk, position=position, start_date=start, actor=actor
    )


@transaction.atomic
def create_person(
    *,
    data: dict[str, Any],
    create_account: bool,
    language: str | None,
    actor: User,
    appointment: dict[str, Any] | None = None,
) -> tuple[Person, AccountActivation | None]:
    """Creates the person and, if requested, their pending account and its activation link,
    all or nothing. Returns the person and the activation link record (its delivery status
    says whether the e-mail went out)."""
    _require(actor, "organization.add_person")
    if create_account:
        require_institution_scope(actor, "identity.add_user")
        if not org_services.normalize_email(data.get("email")):
            raise ValidationError({"email": _("An e-mail address is needed to create an account.")})
    person = org_services.create_person(data=data, actor=actor)
    if appointment:
        _first_appointment(person, appointment, actor)
    activation = None
    if create_account:
        user = accounts.open_account(person=person, language=language, actor=actor)
        activation, _token = accounts.issue_activation(
            user, purpose=ActivationPurpose.ACTIVATION, actor=actor
        )
        person.refresh_from_db()
    return person, activation


@transaction.atomic
def open_account(
    *, person_id: int, language: str | None, actor: User
) -> tuple[Person, AccountActivation]:
    """Creates the account of an existing person (never a second one)."""
    _require(actor, "organization.change_person")
    person = Person.objects.select_for_update().get(pk=person_id)
    if person.user_id is not None:
        raise ValidationError(_("This person already has an account."))
    if not person.is_active:
        raise ValidationError(_("Reactivate the person before creating their account."))
    user = accounts.open_account(person=person, language=language, actor=actor)
    activation, _token = accounts.issue_activation(
        user, purpose=ActivationPurpose.ACTIVATION, actor=actor
    )
    person.refresh_from_db()
    return person, activation


@transaction.atomic
def update_person(*, person_id: int, data: dict[str, Any], actor: User) -> Person:
    """Updates the person and carries names and e-mail to their account. A new e-mail is
    unverified: an active account is sent a verification link to it, a pending one a new
    activation link (the old one went to the previous address)."""
    _require(actor, "organization.change_person")
    person = Person.objects.select_for_update(of=("self",)).select_related("user").get(pk=person_id)
    old_email = person.email
    person = org_services.update_person(person_id=person.pk, data=data, actor=actor)
    user = person.user
    if user is None:
        return person
    email_changed = accounts.sync_from_person(
        user=user, person=person, old_email=old_email, actor=actor
    )
    if email_changed:
        user.refresh_from_db()
        if user.account_status == AccountStatus.PENDING:
            accounts.issue_activation(user, purpose=ActivationPurpose.ACTIVATION, actor=actor)
        elif user.account_status == AccountStatus.ACTIVE:
            accounts.issue_activation(
                user, purpose=ActivationPurpose.EMAIL_VERIFICATION, actor=actor
            )
    return person


@transaction.atomic
def set_person_active(*, person_id: int, active: bool, actor: User, reason: str = "") -> Person:
    _require(actor, "organization.change_person")
    if not active and not reason.strip():
        raise ValidationError({"reason": _("Give the reason for this change.")})
    person = Person.objects.select_for_update(of=("self",)).select_related("user").get(pk=person_id)
    if person.user is not None:
        # A superuser's person can only be changed by a superuser.
        accounts.guard_target(actor, person.user)
    return org_services.set_person_active(
        person_id=person.pk, active=active, actor=actor, reason=reason.strip()
    )


@transaction.atomic
def delete_person(*, person_id: int, actor: User) -> None:
    _require(actor, "organization.delete_person")
    org_services.delete_person(person_id=person_id, actor=actor)


@transaction.atomic
def register_account_holder(*, user_id: int, person_type: str, email: str, actor: User) -> Person:
    """Reconciliation: creates the person of an account that has none (a legacy account, or a
    superuser who also works in the institution) and binds them. Explicit, never by matching
    names or e-mail; the person's e-mail becomes the account's e-mail."""
    _require(actor, "organization.add_person")
    require_institution_scope(actor, "identity.change_user")
    user = User.objects.select_for_update().get(pk=user_id)
    accounts.guard_target(actor, user)
    if Person.objects.filter(user=user).exists():
        raise ValidationError(_("This account already belongs to a person."))
    address = org_services.normalize_email(email or user.email)
    if not address:
        raise ValidationError({"email": _("An e-mail address is needed to create an account.")})
    person = org_services.create_person(
        data={
            "person_type": person_type,
            "first_name": user.first_name or user.username,
            "last_name": user.last_name or user.username,
            "email": address,
        },
        actor=actor,
    )
    org_services.attach_account(person_id=person.pk, user_id=user.pk, actor=actor)
    accounts.sync_from_person(user=user, person=person, old_email=user.email, actor=actor)
    return person
