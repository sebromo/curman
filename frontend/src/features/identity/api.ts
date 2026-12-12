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
