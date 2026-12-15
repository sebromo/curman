"""Re-encrypts every stored secret under the first CURMAN_SECRETS_KEY key (ADR 0005).

Rotation: put the new key first in CURMAN_SECRETS_KEY (new,old), restart, run this command, then
remove the old key and restart again."""

from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.audit import services as audit

from ... import secret_store
from ...models import IdentityProvider


class Command(BaseCommand):
    help = "Re-encrypts the stored client secrets under the first CURMAN_SECRETS_KEY key."

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        if not secret_store.is_configured():
            raise CommandError("CURMAN_SECRETS_KEY is not set.")
        rotated, failed = 0, []
        for provider in IdentityProvider.objects.select_for_update().exclude(
            client_secret_encrypted=""
        ):
            try:
                provider.client_secret_encrypted = secret_store.rotate(
                    provider.client_secret_encrypted
                )
            except secret_store.SecretsKeyError:
                failed.append(provider.code)
                continue
            provider.save(update_fields=["client_secret_encrypted"])
            rotated += 1
        if failed:
            raise CommandError(
                f"No configured key opens the secret of: {', '.join(failed)}. Nothing was changed."
            )
        audit.record(
            actor=None,
            action="auth_config.secrets_key_rotated",
            entity_type="access_control.identityprovider",
            entity_label="secrets",
            changes={"secrets": rotated},
        )
        self.stdout.write(f"Re-encrypted {rotated} secret(s) under the current key.")
