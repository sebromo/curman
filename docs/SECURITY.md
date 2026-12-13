# Security

This document describes the security controls that are **implemented**. Authorization details are
in [AUTHORIZATION.md](AUTHORIZATION.md); deployment hardening in [DEPLOYMENT.md](DEPLOYMENT.md).

## Accounts and authentication

- Session authentication with CSRF protection on every unsafe request (`/api/v1/auth/session/`
  sets the CSRF cookie). JSON API only; no token or basic authentication.
- **No self-registration.** Accounts are created by an administrator holding `identity.add_user`
  institution-wide (`/api/v1/users/`), or by the operator. The first administrator is created by the
  operator with `manage.py createsuperuser`. The API can never set `is_superuser` or `is_staff`.
- Passwords are validated with Django's validators (length, similarity, common, numeric) and
  stored with Django's default hasher. An account created without an initial password has an
  unusable password until it is reset or set by an administrator.
- **Session expiry:** a session ends after `CURMAN_SESSION_IDLE_SECONDS` (default 7200) without
  activity (`SESSION_SAVE_EVERY_REQUEST`), and in any case `CURMAN_SESSION_ABSOLUTE_SECONDS`
  (default 43200, 12 hours) after login, however active it is
  (`identity.middleware.AbsoluteSessionLifetimeMiddleware`). The login time is stored in the
  session at login and survives key rotation, so neither activity nor a password change extends
  the lifetime; a session authenticated outside the API login (Django admin) starts its clock on
  its first request. Changing one's password keeps the current session and invalidates the others
  (`update_session_auth_hash`).
- **Login protection:** request throttling (`login` 10/min per client) plus a per-username lockout:
  after `CURMAN_LOGIN_FAILURE_LIMIT` consecutive failures (default 5) logins for that username are
  refused (HTTP 429) for `CURMAN_LOGIN_LOCKOUT_SECONDS` (default 900), even with the right password.
  Counters live in the database cache table `curman_cache` so they are shared by all gunicorn
  workers without extra infrastructure. A successful login or a password change resets them.
- **Password reset** by e-mail only when `CURMAN_EMAIL_HOST` is configured (development prints the
  message to the console). The request is by username, always answers 204 (no account
  enumeration), is throttled (`password_reset` 5/hour), and sends a one-hour, single-use link built
  from `CURMAN_PUBLIC_ORIGIN`, which production requires to be `https://`. Without e-mail the
  feature is disabled and administrators set passwords (`/api/v1/users/{id}/set-password/`).
- **Deactivation** (`/api/v1/users/{id}/deactivate/`) keeps the account and its history; the user
  can no longer log in, any existing session stops authenticating on the next request, and all
  role permissions stop applying. Administrators cannot deactivate themselves; only superusers can
  manage superuser accounts. Accounts are never deleted through the API.
- Accounts are not people: identity ↔ institutional person is an explicit `organization` link,
  never inferred from e-mail equality or names.

## Audit of security events

`login`, `login_failed` (username and consecutive-failure count only), `login_locked`,
`password_change`, `password_reset_requested`, `password_reset`, `password_set_by_admin`,
`create`/`update`/`activate`/`deactivate` of accounts, role edits and role assignments/revocations
are recorded in the append-only audit trail. Passwords, tokens and reset links are never recorded;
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
API calls; no inline scripts; no framing. The proxied Django admin is excluded from that CSP
because it uses inline scripts. HSTS is set by Django in production (one year, subdomains
included). `manage.py check --deploy` passes without errors (a test enforces it); its remaining
warning, `SECURE_HSTS_PRELOAD`, is left off on purpose: browser preload lists are hard to leave and
the decision belongs to the institution that owns the domain.

Without `CURMAN_EMAIL_HOST`, the mail backend is `common.mail.DisabledEmailBackend`, which raises
on any send attempt, so a message is never silently dropped; password reset by e-mail and
notification e-mails are disabled in that case.

## Exports and personal data

CSV/XLSX exports (process reports, master tables, survey results) neutralise spreadsheet formulas:
text cells starting with `=`, `+`, `-`, `@`, tab or carriage return are prefixed with `'`. Survey
results respect the minimum group size; identified survey answers require
`surveys.view_identified_responses`, which no seeded role holds and wildcard grants never include.
Each survey version must carry a data-protection notice before publication (its wording must be
validated by the institution against Law 1581/2012). Backups contain personal data (see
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
