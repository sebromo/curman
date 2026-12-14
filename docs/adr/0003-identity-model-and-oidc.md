# ADR 0003 — Canonical identity model and OpenID Connect sign-in

- Status: accepted
- Date: 2026-12-13

## Context

People (`organization.Person`) and accounts (`identity.User`) were separate registries joined by
an optional, re-linkable `UserPersonLink`; names and e-mail were edited independently in both,
and accounts could exist without a person. Institutions also need to sign in through their own
identity provider (single sign-on), which the project rules excluded ("no external identity
provider") until a concrete requirement existed. The institution has now stated it.

## Decision

- **Person is the authoritative record of the individual.** It owns names, the primary e-mail
  (normalized to lower case, unique among people, with a verification timestamp) and the
  person's own active/inactive status. Positions and memberships stay in their own models.
- **An account belongs to exactly one person, for good.** `Person.user` is a one-to-one,
  `PROTECT`ed relation. A PostgreSQL deferred constraint trigger refuses, at commit, any
  non-superuser account without a person. Superusers created by the operator
  (`createsuperuser`) are the only exception. `UserPersonLink` is kept read-only as the history
  of the former links. Accounts are created only through a person.
- **The account's personal data is a copy maintained by the services**: `username` and `email`
  are the person's primary e-mail, and the names are the person's names. The account
  administration screen reads them from the person and cannot edit them.
- **Account lifecycle** is an explicit `User.account_status` (pending, active, suspended,
  deactivated). `is_active` is derived from it (`active` only), enforced by a check constraint, so
  Django's authentication, sessions and permissions keep working unchanged. Person status is a
  separate dimension: an inactive person cannot sign in whatever their account's status, and
  reactivating a person does not undo an account suspension.
- **Activation** uses random single-use tokens stored only as SHA-256 hashes
  (`AccountActivation`), with an expiry, a recorded delivery outcome and revocation of earlier
  tokens. Links carry the token in the URL fragment so it never reaches server logs.
- **Authentication identities** are separate from the account: the local password (Django's own
  credential) and any number of `ExternalIdentity` rows keyed by `(issuer, subject)`, unique,
  never by e-mail.
- **OpenID Connect**: authorization-code flow with PKCE (S256), state and nonce bound to the
  session, ID-token validation with `joserfc` (signature against the provider's JWKS, issuer,
  audience, authorized party, expiry, issued-at, nonce). Providers are configured only through
  environment variables, so secrets never reach the database or the browser. Login never creates
  people or accounts and never binds an identity by e-mail equality. Identities are bound only by
  (a) the owner of a signed-in local account, (b) the recipient of an activation link who then
  authenticates with the provider, or (c) an administrator registering the provider's subject.
  Ordinary identities can never reach a superuser account; a superuser may use OIDC only when the
  operator enables it explicitly.
- Libraries: `joserfc` (JOSE/JWT, maintained by the Authlib author) and `requests` for the HTTP
  calls to the provider. No protocol or cryptography is implemented by hand.

## Consequences

- `POST /api/v1/users/` and editing personal data through `/api/v1/users/{id}/` are removed;
  accounts are created through `/api/v1/people/`. This is an intentional breaking change.
- The `organization.0xxx` migration refuses to run if two people share an e-mail; the operator
  resolves the duplicates first. Legacy accounts without a person cannot sign in until they are
  registered as people (`manage.py reconcile_identities` lists them; nothing is linked
  automatically).
- The platform makes outbound HTTPS requests to the configured providers (discovery, JWKS,
  token endpoint). No other infrastructure is added.
