"""Recovery when e-mail cannot be delivered: prints a new activation link for a pending account
so the operator can hand it to the person through another trusted channel. The link replaces
earlier ones; it is shown once and never stored in clear."""

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.identity.models import AccountStatus, User

from ... import accounts
from ...models import ActivationPurpose


class Command(BaseCommand):
    help = "Prints a single-use activation link for a pending account (manual delivery)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("username")

    def handle(self, *args: Any, **options: Any) -> None:
        user = User.objects.filter(username__iexact=options["username"].strip()).first()
        if user is None or user.account_status != AccountStatus.PENDING:
            raise CommandError("No pending account with that username.")
        _activation, token = accounts.issue_activation(
            user, purpose=ActivationPurpose.ACTIVATION, actor=None, deliver=False
        )
        from django.conf import settings

        self.stdout.write(f"{settings.PUBLIC_ORIGIN}/accept-invitation#token={token}")
