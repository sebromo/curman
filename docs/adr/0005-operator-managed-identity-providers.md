# ADR 0005 — Identity providers managed by the operator, with encrypted secrets

- Status: accepted
- Date: 2026-12-15
- Amends: [ADR 0003](0003-identity-model-and-oidc.md) (where providers are configured)

## Context

ADR 0003 configured OpenID Connect providers only through `CURMAN_OIDC_*` environment variables
so that client secrets never reached the database. In practice the person responsible for the
installation (the operator who created the first superuser) needs to register providers, rotate
their client secrets, test them and see when they last worked, without shell access to the
server or a restart, and with every change audited. Mature platforms do this from an
administration screen with write-only, encrypted secrets.

## Decision

- **Administration > Authentication** lets superusers, and only superusers, register OpenID
  Connect providers, edit them, enable or disable each one, enter or rotate the client secret,
  test discovery and connectivity, run a test sign-in, and see the last successful validation and
  the history of tests and changes. Institutional administrators with role permissions cannot
  reach it. Every change also needs the operator's password again within the last 10 minutes
  (`AUTH_CONFIG_CONFIRM_SECONDS`).
- Providers are stored in `access_control.IdentityProvider`. The code is fixed after creation
  (bound identities and the callback URI refer to it). A provider can be enabled only after a
  discovery test of its current settings passed (a database constraint also requires a secret).
  Changing the issuer, discovery URL, client ID, secret, method or scopes clears that; on an
  enabled provider the new settings are tested first and refused if they fail, so an edit cannot
  break sign-in for its users. A provider through which accounts were ever linked cannot be
  deleted, only disabled.
- **Secrets are encrypted at rest** with Fernet (AES-128-CBC + HMAC-SHA256, `cryptography`,
  already installed through `joserfc` and now a direct dependency) under a key derived from
  `CURMAN_SECRETS_KEY`, which is separate from `DJANGO_SECRET_KEY`. They are write-only: no
  response, log or audit record contains them; the API only says whether one is set and since
  when. Several comma-separated keys are accepted (the first encrypts) and
  `manage.py rotate_secrets_key` re-encrypts, so the key can be rotated. `install.sh` and
  `scripts/setup-env.sh` generate the key; `install.sh update` adds one to older installations.
  A system check that runs with `migrate` stops the deployment when stored secrets exist but no
  key is set.
- **Tests**: the discovery test fetches the discovery document and keys afresh and checks the
  issuer (exact match), HTTPS endpoints, signing keys, the code flow, PKCE S256, the token
  authentication method, signing algorithms, scopes, the stored secret and the callback URI
  (HTTPS and an allowed host). The test sign-in makes a real round trip with the provider, which
  proves the client ID, the secret and the registered callback, validates the ID token like a
  real sign-in, then signs nobody in and binds nothing. Only the outcome of each check is kept
  (`ProviderCheck`), never claims or tokens. Tests are rate-limited (`auth_config`, 10/min).
- **Outbound requests** to providers (configured here or in the environment) are HTTPS only
  (plain HTTP only to localhost), never follow redirects, time out after
  `OIDC_HTTP_TIMEOUT` and are capped at `OIDC_MAX_RESPONSE_BYTES`.
- **No lockout**: local password sign-in is not configurable on this screen and always remains
  available; superusers use a provider only when it explicitly allows them.
- **Environment providers keep working** unchanged and appear on the screen read-only; they can
  be tested there. A stored provider cannot take an environment provider's code.
- Every change is audited (`auth_config.provider_create|update|enable|disable|delete`, tests,
  failed password confirmations, key rotation) with the changed fields only; a secret change is
  recorded as `secret: replaced`.

## Consequences

- Client secrets of stored providers are in the database, encrypted. Whoever holds both a
  database backup and `CURMAN_SECRETS_KEY` can read them: the key must be backed up separately
  from the data and protected like `DJANGO_SECRET_KEY`. Losing the key means re-entering the
  secrets; nothing else is affected.
- Two new tables (`access_control_identityprovider`, `access_control_providercheck`); no
  existing table changes.
- The rest of ADR 0003 stands: identities are still bound only by `(issuer, subject)`, never by
  e-mail, and sign-in never creates people or accounts.
