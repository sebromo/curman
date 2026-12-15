"""Discovery, connectivity and callback checks of an OpenID Connect provider, for the operator's
test on the authentication settings screen (ADR 0005).

Each check is {"check": name, "outcome": ok|warn|fail, "detail": short text}. Details carry only
what the provider publishes or the configuration says (issuer, algorithms, counts, HTTP status),
never secrets. The documents are fetched fresh, not from the sign-in cache."""

from typing import Any
from urllib.parse import urlparse

from django.conf import settings
from django.http.request import validate_host
from joserfc.errors import JoseError
from joserfc.jwk import KeySet

from . import oidc

OK, WARN, FAIL = "ok", "warn", "fail"
Check = dict[str, str]


def _check(name: str, outcome: str, detail: str = "") -> Check:
    return {"check": name, "outcome": outcome, "detail": detail[:300]}


def callback_checks(code: str) -> list[Check]:
    """The redirect URI CurMan sends must be HTTPS (unless the installation is an explicit local
    trial) and on a host this installation answers to."""
    uri = oidc.redirect_uri(code)
    parsed = urlparse(uri)
    insecure_allowed = bool(getattr(settings, "ALLOW_INSECURE_HTTP", False)) or settings.DEBUG
    if parsed.scheme != "https" and not insecure_allowed:
        return [_check("callback_uri", FAIL, uri)]
    host = (parsed.hostname or "").lower()
    allowed = [*settings.ALLOWED_HOSTS, *(["localhost", "127.0.0.1"] if settings.DEBUG else [])]
    if not host or not validate_host(host, allowed):
        return [_check("callback_uri", FAIL, uri)]
    return [_check("callback_uri", OK if parsed.scheme == "https" else WARN, uri)]


def _listed(document: dict[str, Any], name: str) -> list[str] | None:
    value = document.get(name)
    return [str(v) for v in value] if isinstance(value, list) else None


def discovery_checks(provider: oidc.Provider) -> list[Check]:
    results: list[Check] = []
    scopes = provider.scopes.split()
    results.append(_check("scopes_include_openid", OK if "openid" in scopes else FAIL))
    if provider.source == oidc.DATABASE:
        results.append(_check("client_secret", OK if provider.client_secret else FAIL))
    results.extend(callback_checks(provider.code))

    try:
        document = oidc.fetch_json(provider.discovery_url)
    except oidc.FetchError as exc:
        results.append(_check("discovery_reachable", FAIL, exc.reason))
        return results
    results.append(_check("discovery_reachable", OK, provider.discovery_url))

    issuer = str(document.get("issuer", ""))
    results.append(_check("issuer_matches", OK if issuer == provider.issuer else FAIL, issuer))

    endpoints = [
        str(document.get(n, "")) for n in ("authorization_endpoint", "token_endpoint", "jwks_uri")
    ]
    insecure = [e or "-" for e in endpoints if not oidc.is_secure_url(e)]
    results.append(_check("endpoints_https", FAIL if insecure else OK, ", ".join(insecure)))

    if not insecure:
        try:
            keys = KeySet.import_key_set(oidc.fetch_json(endpoints[2]))  # type: ignore[arg-type]
            signing = [k for k in keys.keys if k.get("use") in (None, "sig")]
            results.append(_check("keys_available", OK if signing else FAIL, str(len(signing))))
        except oidc.FetchError as exc:
            results.append(_check("keys_available", FAIL, exc.reason))
        except JoseError, ValueError, TypeError, KeyError:
            results.append(_check("keys_available", FAIL, "invalid"))

    response_types = _listed(document, "response_types_supported") or []
    results.append(_check("code_flow", OK if "code" in response_types else FAIL))

    pkce = _listed(document, "code_challenge_methods_supported")
    if pkce is None:
        # Many providers support S256 without advertising it; the test sign-in proves it.
        results.append(_check("pkce_s256", WARN, "not advertised"))
    else:
        results.append(_check("pkce_s256", OK if "S256" in pkce else FAIL, ", ".join(pkce)))

    # The specification's default when the provider lists nothing.
    methods = _listed(document, "token_endpoint_auth_methods_supported") or ["client_secret_basic"]
    results.append(
        _check(
            "token_auth_method",
            OK if provider.token_auth_method in methods else FAIL,
            ", ".join(methods),
        )
    )

    algorithms = _listed(document, "id_token_signing_alg_values_supported") or ["RS256"]
    usable = [a for a in algorithms if a in oidc._ALGORITHMS]
    results.append(_check("signing_algorithms", OK if usable else FAIL, ", ".join(algorithms)))

    supported = _listed(document, "scopes_supported")
    if supported is None:
        results.append(_check("scopes_supported", WARN, "not advertised"))
    else:
        missing = [s for s in scopes if s not in supported]
        results.append(_check("scopes_supported", WARN if missing else OK, ", ".join(missing)))
    return results


def passed(results: list[Check]) -> bool:
    return all(r["outcome"] != FAIL for r in results)
