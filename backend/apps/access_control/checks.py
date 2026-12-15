"""System checks of the stored secrets (ADR 0005). Tagged `database`, so they run with `migrate`
(the deployment's one-shot step before the application starts) and `check --database default`."""

from typing import Any

from django.core.checks import CheckMessage, Error, Tags, Warning, register
from django.db import DatabaseError

from . import secret_store
from .models import IdentityProvider


@register(Tags.database)
def stored_secrets(
    app_configs: Any = None, databases: Any = None, **kwargs: Any
) -> list[CheckMessage]:
    if not databases:
        return []
    try:
        codes = list(
            IdentityProvider.objects.exclude(client_secret_encrypted="").values_list(
                "code", "client_secret_encrypted"
            )
        )
    except DatabaseError:  # the table does not exist yet (first migration)
        return []
    if not codes:
        return []
    if not secret_store.is_configured():
        return [
            Error(
                "Identity providers have stored client secrets but CURMAN_SECRETS_KEY is not set.",
                hint="Restore the CURMAN_SECRETS_KEY used when they were saved (see .env backup).",
                id="access_control.E001",
            )
        ]
    unreadable = []
    for code, token in codes:
        try:
            secret_store.decrypt(token)
        except secret_store.SecretsKeyError:
            unreadable.append(code)
    if unreadable:
        return [
            Warning(
                f"No CURMAN_SECRETS_KEY key opens the client secret of: {', '.join(unreadable)}. "
                "They cannot be used until the key is restored or the secret re-entered.",
                id="access_control.W001",
            )
        ]
    return []
