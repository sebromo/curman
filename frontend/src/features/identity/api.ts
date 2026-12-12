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
