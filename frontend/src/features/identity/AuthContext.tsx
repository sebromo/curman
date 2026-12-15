import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { queryClient } from "@/shared/api/query";
import i18n, { isSupportedLanguage } from "@/shared/i18n";
import type { Language } from "@/shared/i18n";

import * as api from "./api";
import type { User } from "./api";

interface AuthContextValue {
  /** False until the first session lookup completes. */
  ready: boolean;
  user: User | null;
  signIn: (username: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  /** Switches the interface language and, for signed-in users, persists the preference. */
  changeLanguage: (language: Language) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

async function adoptStoredPreference(user: User | null): Promise<void> {
  const preferred = user?.preferred_language;
  if (isSupportedLanguage(preferred) && preferred !== i18n.language) {
    await i18n.changeLanguage(preferred);
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .getSession()
      .then(async (session) => {
        await adoptStoredPreference(session.user);
        if (!cancelled) setUser(session.user);
      })
      .catch(() => undefined)
      .finally(() => {
        if (!cancelled) setReady(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const signIn = useCallback(async (username: string, password: string) => {
    const session = await api.login(username, password);
    await adoptStoredPreference(session.user);
    // Cached data belonged to whoever was signed in before.
    queryClient.clear();
    setUser(session.user);
  }, []);

  const signOut = useCallback(async () => {
    await api.logout();
    queryClient.clear();
    setUser(null);
  }, []);

  const changeLanguage = useCallback(
    async (language: Language) => {
      await i18n.changeLanguage(language);
      if (user) setUser(await api.saveLanguagePreference(language));
    },
    [user],
  );

  const value = useMemo(
    () => ({ ready, user, signIn, signOut, changeLanguage }),
    [ready, user, signIn, signOut, changeLanguage],
  );
  return <AuthContext value={value}>{children}</AuthContext>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within an AuthProvider");
  return context;
}
