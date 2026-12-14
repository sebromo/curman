"""Reports identity records that do not satisfy the identity model (ADR 0003) and binds an
account to a person when the operator says so. Nothing is linked automatically."""

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from apps.identity.models import User
from apps.organization import selectors as org_selectors
from apps.organization import services as org_services
from apps.organization.models import Person

from ... import accounts


class Command(BaseCommand):
    help = (
        "Lists accounts without a person (they cannot sign in) and people whose e-mail equals "
        "such an account's e-mail (candidates only: equal e-mail never links by itself). "
        "--link USER_ID PERSON_ID --actor USERNAME binds an account to a person explicitly."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--link", nargs=2, type=int, metavar=("USER_ID", "PERSON_ID"))
        parser.add_argument("--actor", help="Superuser recorded as the author of --link.")

    def handle(self, *args: Any, **options: Any) -> None:
        if options["link"]:
            self._link(*options["link"], actor_name=options["actor"])
            return
        orphans = User.objects.exclude(pk__in=org_selectors.linked_user_ids()).filter(
            is_superuser=False
        )
        if not orphans.exists():
            self.stdout.write("Every non-superuser account belongs to a person.")
        for user in orphans.order_by("pk"):
            self.stdout.write(f"account {user.pk} ({user.username}): no person")
            if user.email:
                for person in Person.objects.filter(email=user.email.strip().lower()):
                    taken = " (already has an account)" if person.user_id else ""
                    self.stdout.write(
                        f"    candidate person {person.pk} ({person}) has the same e-mail{taken}"
                    )
        superusers = User.objects.filter(is_superuser=True).count()
        self.stdout.write(f"{superusers} superuser account(s) (allowed without a person).")

    @transaction.atomic
    def _link(self, user_id: int, person_id: int, *, actor_name: str | None) -> None:
        actor = User.objects.filter(username=actor_name, is_superuser=True).first()
        if actor is None:
            raise CommandError("--actor must name a superuser account.")
        user = User.objects.filter(pk=user_id).first()
        person = Person.objects.filter(pk=person_id).first()
        if user is None or person is None:
            raise CommandError("Unknown account or person.")
        old_email = user.email
        try:
            org_services.attach_account(person_id=person.pk, user_id=user.pk, actor=actor)
            person.refresh_from_db()
            accounts.sync_from_person(user=user, person=person, old_email=old_email, actor=actor)
        except Exception as exc:  # report validation and permission errors plainly
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Account {user.pk} now belongs to person {person.pk}.")
