import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import type { Language } from "@/shared/i18n";

export type Session = components["schemas"]["Session"];
export type User = components["schemas"]["User"];

export const getSession = (): Promise<Session> => apiRequest<Session>("/api/v1/auth/session/");

export const login = (username: string, password: string): Promise<Session> =>
  apiRequest<Session>("/api/v1/auth/login/", { method: "POST", body: { username, password } });

export const logout = (): Promise<undefined> =>
  apiRequest<undefined>("/api/v1/auth/logout/", { method: "POST" });

export const saveLanguagePreference = (preferredLanguage: Language): Promise<User> =>
  apiRequest<User>("/api/v1/auth/language/", {
    method: "PUT",
    body: { preferred_language: preferredLanguage },
  });

export type AuthOptions = components["schemas"]["AuthOptions"];

export const getAuthOptions = (): Promise<AuthOptions> =>
  apiRequest<AuthOptions>("/api/v1/auth/options/");

export const changePassword = (currentPassword: string, newPassword: string): Promise<undefined> =>
  apiRequest<undefined>("/api/v1/auth/password/", {
    method: "POST",
    body: { current_password: currentPassword, new_password: newPassword },
  });

export const requestPasswordReset = (username: string): Promise<undefined> =>
  apiRequest<undefined>("/api/v1/auth/password-reset/", { method: "POST", body: { username } });

export const confirmPasswordReset = (
  uid: string,
  token: string,
  newPassword: string,
): Promise<undefined> =>
  apiRequest<undefined>("/api/v1/auth/password-reset/confirm/", {
    method: "POST",
    body: { uid, token, new_password: newPassword },
  });

export const acceptInvitation = (token: string, newPassword: string): Promise<undefined> =>
  apiRequest<undefined>("/api/v1/auth/invitation/accept/", {
    method: "POST",
    body: { token, new_password: newPassword },
  });

export const verifyEmail = (token: string): Promise<undefined> =>
  apiRequest<undefined>("/api/v1/auth/email/verify/", { method: "POST", body: { token } });

/** Reasons the backend gives (as `?oidc_error=`) when a provider sign-in or link fails. */
export const OIDC_ERRORS = [
  "not_registered",
  "denied",
  "already_linked",
  "expired",
  "failed",
  "unavailable",
];

export type IdentityProvider = components["schemas"]["OIDCProvider"];
type Redirect = components["schemas"]["OIDCRedirect"];

export const getIdentityProviders = (): Promise<IdentityProvider[]> =>
  apiRequest<IdentityProvider[]>("/api/v1/auth/oidc/providers/");

/** Where the browser goes to sign in with a provider (a full-page navigation, not a fetch). */
export const identityLoginUrl = (provider: string, next = "/"): string =>
  `/api/v1/auth/oidc/${encodeURIComponent(provider)}/login/?${new URLSearchParams({ next }).toString()}`;

/** Starts binding the signed-in account to its identity at the provider. */
export const startIdentityLink = (provider: string): Promise<Redirect> =>
  apiRequest<Redirect>(`/api/v1/auth/oidc/${encodeURIComponent(provider)}/link/`, {
    method: "POST",
  });

/** Starts activating a pending account with the provider instead of a password. */
export const startIdentityActivation = (provider: string, token: string): Promise<Redirect> =>
  apiRequest<Redirect>(`/api/v1/auth/oidc/${encodeURIComponent(provider)}/activate/`, {
    method: "POST",
    body: { token },
  });

/** Values of an e-mailed link: kept in the URL fragment, which never reaches server logs. */
export function linkParameters(hash: string): URLSearchParams {
  return new URLSearchParams(hash.startsWith("#") ? hash.slice(1) : hash);
}
