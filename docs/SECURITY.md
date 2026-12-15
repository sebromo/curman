# Security

This document describes the security controls that are **implemented**. Authorization details are
in [AUTHORIZATION.md](AUTHORIZATION.md); deployment hardening in [DEPLOYMENT.md](DEPLOYMENT.md).

## Accounts and authentication

- Session authentication with CSRF protection on every unsafe request (`/api/v1/auth/session/`
  sets the CSRF cookie). JSON API only; no token or basic authentication.
- **Identity model** ([ADR 0003](adr/0003-identity-model-and-oidc.md)): `organization.Person` is
  the authoritative record of an individual. Every account except a superuser's belongs to
  exactly one person (`Person.user`, one-to-one, `PROTECT`); a deferred PostgreSQL constraint
  trigger refuses at commit any non-superuser account without a person, and a person cannot drop
  their account. Accounts are never matched to people by e-mail or names: the link is set only by
  `organization.services.attach_account`, which is audited. The former `UserPersonLink` table is
  kept read-only as history. Person e-mails are stored lower-case and unique (case-insensitive)
  in the database.
- **No self-registration.** Accounts are opened only from their person by an administrator
  holding `identity.add_user` institution-wide (`/api/v1/people/`, Institution › People). The
  first administrator is created by the operator with `manage.py createsuperuser`. The API can
  never set `is_superuser` or `is_staff`, and has no endpoint that creates or edits an account
  directly (`/api/v1/users/` is read-only plus explicit lifecycle actions).
- **Account states** (`identity.User.account_status`): *pending* (opened, not yet activated),
  *active*, *suspended* and *deactivated*. Only an active account can authenticate; Django's
  `is_active` is derived from the status and a database check keeps the two consistent.
  Transitions are explicit services with a mandatory reason for suspension and deactivation,
  audited as `account.<action>` with the previous and new status: activate (pending → active,
  only once the account has a password or an institutional identity), suspend, deactivate and
  reactivate (back to pending if it still has no credential). Nobody changes their own account's
  status; only superusers manage superuser accounts. Accounts are never deleted.
- **Person status is separate** from account status: an inactive person (no longer affiliated)
  cannot sign in whatever their account status, and reactivating the person does not undo a
  suspension or deactivation of the account. Both checks are applied by the authentication
  backend (`AccountBackend`) on every request, so an existing session stops authenticating at
  once. A person can be deleted only when registered by mistake: no account and no history.
- **Activation links**: opening an account creates a single-use token
  (`secrets.token_urlsafe(32)`) valid `CURMAN_ACCOUNT_INVITATION_SECONDS` (default 7 days). Only
  its SHA-256 hash is stored (`AccountActivation`); the token is never returned by the API,
  written to the audit trail or logged, and issuing a new link revokes the previous ones. The
  link carries the token in the URL fragment (`/accept-invitation#token=…`), which browsers do not
  send to the server, so it never appears in proxy access logs; the page removes it from the
  address bar. The owner activates the account by choosing a password, or with the institutional
  identity provider. Activation also verifies the e-mail address (`Person.email_verified_at`).
- **E-mail delivery status** is recorded and shown (*sent*, *failed*, *not configured*,
  *issued by the operator*); it is never assumed. Without e-mail, or when delivery failed, the
  operator issues the link on the server with `manage.py issue_activation_link <e-mail>` and hands
  it over through a secure channel; administrators may also set a password
  (`/api/v1/users/{id}/set-password/`), which still requires an explicit activation.
- **E-mail changes** keep the person, the account and its institutional identities (they are
  keyed by ids and `(issuer, subject)`, never by e-mail). The username follows the e-mail when it
  was the e-mail; the change is audited (`organization.change_email`) and the address becomes
  unverified until its owner opens the verification link sent to the new address
  (`/verify-email#token=…`, confirmed by an explicit click so mail scanners do not consume it).
- Passwords are validated with Django's validators (length, similarity, common, numeric) and
  stored with Django's default hasher. Accounts are opened with an unusable password.
- **Session expiry:** a session ends after `CURMAN_SESSION_IDLE_SECONDS` (default 7200) without
  activity (`SESSION_SAVE_EVERY_REQUEST`), and in any case `CURMAN_SESSION_ABSOLUTE_SECONDS`
  (default 43200, 12 hours) after login, however active it is
  (`identity.middleware.AbsoluteSessionLifetimeMiddleware`). The login time is stored in the
  session at login and survives key rotation, so neither activity nor a password change extends
  the lifetime; a session authenticated outside the API login (Django admin) starts its clock on
  its first request. Changing one's password keeps the current session and invalidates the others
  (`update_session_auth_hash`).
- **Login protection:** request throttling (`login` 10/min per client, the client being the address
  the nearest trusted proxy appended to `X-Forwarded-For`, see `CURMAN_NUM_PROXIES`) plus a
  per-username lockout:
  after `CURMAN_LOGIN_FAILURE_LIMIT` consecutive failures (default 5) logins for that username are
  refused (HTTP 429) for `CURMAN_LOGIN_LOCKOUT_SECONDS` (default 900), even with the right password.
  Counters live in the database cache table `curman_cache` so they are shared by all gunicorn
  workers without extra infrastructure. A successful login or a password change resets them. A
  login containing `@` is compared case-insensitively (usernames that are e-mails are stored
  lower-case). Failed logins give the same answer whether or not the account exists.
  The sign-in page asks for the identifier and the password together and offers every configured
  institutional provider to everyone: there is no identifier-first step, because CurMan has no
  endpoint that tells which method an account uses (one would also have to avoid revealing which
  accounts exist), and the page never infers a method or an identity from the identifier.
- **Password reset** by e-mail only when `CURMAN_EMAIL_HOST` is configured (development prints the
  message to the console). The request is by username, always answers 204 (no account
  enumeration; nothing is sent to an account that may not sign in), is throttled
  (`password_reset` 5/hour), and sends a one-hour, single-use link built from
  `CURMAN_PUBLIC_ORIGIN`, which production requires to be `https://`, with its values in the URL
  fragment (`/reset-password#uid=…&token=…`). Without e-mail the feature is disabled.

## Institutional sign-in (OpenID Connect)

Optional. Providers are managed by superusers in Administration > Authentication
([ADR 0005](adr/0005-operator-managed-identity-providers.md)), or set by environment variables
(see [DEVELOPMENT.md](DEVELOPMENT.md)), which then appear there read-only. CurMan is an OIDC
*client* (relying party), never an identity provider.

- Authorization-code flow with PKCE (`S256`), `state` and `nonce`, through `joserfc` and
  `requests`. `state`, `nonce` and the code verifier live in the server-side session for at most
  `OIDC_STATE_SECONDS` (600 s), are single-use and compared in constant time; a callback from
  another browser or a replayed one is refused.
- The ID token is validated: signature with the provider's published keys (asymmetric algorithms
  only, keys re-fetched once when the key id is unknown), `iss` equal to the configured issuer
  (also checked against the discovery document), `aud` containing the client id (`azp` required
  and checked when there are several audiences), `exp`, `iat` and `nonce`. The discovery
  document, endpoints and issuer must be `https://`.
- An external identity is keyed by `(issuer, subject)` (`identity.ExternalIdentity`, unique in the
  database), never by e-mail. **No automatic provisioning and no binding by e-mail equality**: an
  unknown identity is refused (`not_registered`) and the attempt is audited with a hashed
  fingerprint only. Binding happens in three controlled ways, each audited: the account's owner,
  signed in, links their identity from *My account*; the owner completes an activation link with
  the provider; or an administrator registers the subject given by the institution's directory.
  An identity cannot be bound to a second account; it can be revoked (kept as history).
- After a successful callback, the same account checks apply as for passwords (account active,
  person active), the session key is rotated and the sign-in is audited with `method: oidc`.
  Superusers may use a provider only when that provider sets `ALLOW_SUPERUSER=true`. A provider
  can restrict sign-in to e-mail domains (`ALLOWED_DOMAINS`), which then also requires the
  provider to state `email_verified`.
- Redirects after sign-in only go to a relative path of CurMan (`next` is validated against
  open redirects). The client secret is used only in the back-channel token request; it is never
  sent to the browser, returned by the API (the public provider list has only code, name and
  domains) or logged. Authorization codes, access, refresh and ID tokens are not stored or
  logged; `manage.py check_oidc_providers` audits only a fingerprint of the configuration.
- Production refuses to start with an invalid provider configuration (non-`https` issuer,
  missing client id or secret, unknown client authentication method, or a non-`https`
  `CURMAN_PUBLIC_ORIGIN`).

### Authentication settings (Administration > Authentication)

- Only active superusers reach these endpoints (`/api/v1/auth-config/…`); role permissions never
  grant them. Every change also needs the operator's password again within the last 10 minutes;
  failed confirmations are audited and rate-limited (`auth_config`, 10/min, also for tests).
- Client secrets are encrypted at rest (Fernet from `cryptography`, key derived from
  `CURMAN_SECRETS_KEY`, separate from `DJANGO_SECRET_KEY`) and write-only: responses show only
  whether a secret is set and since when; no log or audit record contains it. Rotate a client
  secret by entering a new one. Rotate the key itself with `CURMAN_SECRETS_KEY=<new>,<old>`,
  `manage.py rotate_secrets_key`, then remove `<old>`. Back the key up apart from the database
  backups. `migrate` stops (`access_control.E001`) if stored secrets exist without a key, and
  warns (`W001`) for a secret no configured key opens.
- A provider is enabled only after a passing discovery test of its current settings; edits to
  an enabled provider are tested before they are saved. One that was ever used to link accounts
  is disabled, never deleted. The test sign-in validates a real round trip and signs nobody in.
- Requests to providers are HTTPS only, follow no redirects, time out and are size-capped.
- Password sign-in cannot be switched off from this screen, so a wrong provider setting can never
  lock the operator out.

## Audit of security events

`login` (with its method, password or OIDC), `login_failed` (username and consecutive-failure
count only), `login_locked`, `oidc.login_denied` (hashed identity fingerprint and reason),
`password_change`, `password_reset_requested`, `password_reset`, `password_set_by_admin`, account
creation, activation links issued and used, `account.activate|suspend|deactivate|reactivate`
(with the reason), identity links and revocations, person activation/deactivation (with the
reason) and e-mail changes, `organization.attach_account`, OIDC configuration checks,
authentication settings changes and tests (`auth_config.*`, a secret change only as
`secret: replaced`), role edits
and role assignments/revocations are recorded in the append-only audit trail. Passwords, tokens and reset links are never recorded;
`audit.snapshot()` drops any field whose name contains `password`, `token` or `secret`.

## Authorization hardening

See [AUTHORIZATION.md](AUTHORIZATION.md). In short: every operation is authorized in the backend
(module state, permission, organizational scope), institution-wide grants and revocations require
institution-wide authority, and nobody can grant a permission they do not hold themselves.

## Transport and deployment

Production settings refuse to start with a weak `DJANGO_SECRET_KEY`, missing/wildcard
`DJANGO_ALLOWED_HOSTS`, missing `DJANGO_CSRF_TRUSTED_ORIGINS` or database password, or a non-HTTPS
public origin while e-mail reset is on. They enable secure cookies, HSTS and HTTPS redirects unless
`CURMAN_ALLOW_INSECURE_HTTP=true` (local trials only). Uploaded files are stored privately and
served only through authorized endpoints. API errors never include stack traces or SQL.

The Nginx container (`docker/nginx/`) sends `X-Content-Type-Options`, `X-Frame-Options: DENY`,
`Referrer-Policy` and a restrictive `Permissions-Policy` on every response, from a shared snippet
included in each `location` (an `add_header` inside a location would otherwise drop the
server-level ones). The single-page application additionally gets a Content Security Policy
(`docker/nginx/spa-csp.conf`): only same-origin scripts, styles, fonts, images (plus `data:`) and
API calls; no inline scripts; no framing. The Django admin is not routed or proxied in
production; it exists only in development. Django's own responses (the API and file downloads) carry a
policy that allows nothing (`default-src 'none'`, `frame-ancestors 'none'`), set with Django 6's
built-in `SECURE_CSP`. HSTS is set by Django in production (one year, subdomains
included). `manage.py check --deploy` passes without errors (a test enforces it); its remaining
warning, `SECURE_HSTS_PRELOAD`, is left off on purpose: browser preload lists are hard to leave and
the decision belongs to the institution that owns the domain.

Without `CURMAN_EMAIL_HOST`, the mail backend is `common.mail.DisabledEmailBackend`, which raises
on any send attempt, so a message is never silently dropped; password reset by e-mail and
notification e-mails are disabled in that case.

## Exports and personal data

CSV/XLSX exports (process reports, master tables) neutralise spreadsheet formulas: text cells
starting with `=`, `+`, `-`, `@`, tab or carriage return are prefixed with `'`. Backups contain personal data (see
`docs/DEVELOPMENT.md`).

## Uploads (evidence and regulatory source documents)

Every upload passes `common/uploads.validate_upload`: extension allow-list (`ALLOWED_TYPES`,
narrowed per use: regulatory source documents accept only PDF, DOCX and TXT), size limit
(`CURMAN_EVIDENCE_MAX_BYTES`), magic-byte check, then content inspection in
`common/content_checks.py`:

- PDF: refused if it declares JavaScript, launch actions, embedded files, rich media or XFA forms,
  or lacks an end-of-file marker (truncated).
- DOCX/XLSX: must be a valid zip package with `[Content_Types].xml` and the part matching the
  extension; macro projects (`vbaProject.bin`) are refused; entry count
  (`CURMAN_EVIDENCE_MAX_ZIP_ENTRIES`), total uncompressed size (`CURMAN_EVIDENCE_MAX_UNZIPPED_BYTES`) and
  compression ratio are bounded against decompression bombs.
- PNG/JPEG: header structure is checked. TXT/CSV: must be valid UTF-8 without NUL bytes.

This is structural inspection, not antivirus scanning. Files are stored outside the web root
(`CURMAN_PRIVATE_STORAGE_ROOT`) under random names with their SHA-256 recorded, and downloaded only through the authorized endpoint with
`Content-Disposition: attachment`. Verification is a reasoned decision: rejecting or reversing a
decision requires notes, every decision is kept in an append-only review history, and by default
the uploader cannot verify their own file (`CURMAN_EVIDENCE_SEPARATE_VERIFIER`). Regulatory source
documents follow the same storage rules: their checksum is recomputed before verification, and
they are downloadable only with `regulatory_framework.view_instrumentdocument`, each download
audited (see REGULATORY-FRAMEWORK.md).

## Known limitations

- No multi-factor authentication and no institutional single sign-on (an external identity
  provider is out of scope by architecture decision).
- The lockout is per username; a distributed attack across many usernames is limited only by the
  per-client throttle.
- Uploaded files are not scanned by an antivirus engine; content inspection is structural only.
