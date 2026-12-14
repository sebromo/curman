"""Validates the configured OpenID Connect providers (discovery document, issuer, keys) and
records a configuration change in the audit trail. Run it after changing CURMAN_OIDC_*."""

import hashlib
import json
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.audit import services as audit
from apps.audit.models import AuditRecord

from ... import oidc

_PUBLIC = (
    "name",
    "enabled",
    "issuer",
    "discovery_url",
    "client_id",
    "token_auth_method",
    "scopes",
    "audience",
    "allowed_domains",
    "allow_superuser",
)


class Command(BaseCommand):
    help = "Checks the OIDC providers and audits configuration changes (never the secrets)."

    def handle(self, *args: Any, **options: Any) -> None:
        public = {
            code: {k: raw.get(k) for k in _PUBLIC} for code, raw in settings.OIDC_PROVIDERS.items()
        }
        fingerprint = hashlib.sha256(
            json.dumps(public, sort_keys=True, default=str).encode()
        ).hexdigest()
        last = (
            AuditRecord.objects.filter(action="oidc.provider_configuration")
            .order_by("-id")
            .values_list("changes", flat=True)
            .first()
        )
        if not isinstance(last, dict) or last.get("fingerprint") != fingerprint:
            audit.record(
                actor=None,
                action="oidc.provider_configuration",
                entity_type="identity.externalidentity",
                entity_label="providers",
                changes={"fingerprint": fingerprint, "providers": public},
            )
            self.stdout.write("Provider configuration change recorded in the audit trail.")
        failures = 0
        for code, provider in oidc.providers().items():
            try:
                oidc.metadata(provider)
                oidc._keys(provider, refresh=True)
            except oidc.OIDCError:
                failures += 1
                self.stderr.write(f"{code}: discovery or keys unavailable at {provider.issuer}")
            else:
                self.stdout.write(
                    f"{code}: ok ({provider.issuer}); redirect URI {provider.redirect_uri}"
                )
        if failures:
            raise CommandError(f"{failures} provider(s) could not be verified.")
