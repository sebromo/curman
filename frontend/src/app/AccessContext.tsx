import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { useAuth } from "@/features/identity/AuthContext";
import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";

export type ModuleInfo = components["schemas"]["Module"];
type AccessContextData = components["schemas"]["Context"];

interface AccessValue {
  /** False until the permission/module context of the signed-in user has loaded. */
  ready: boolean;
  modules: ModuleInfo[];
  can: (permission: string) => boolean;
  /** Superusers only: the operator's settings (authentication). The backend enforces it. */
  isSuperuser: boolean;
  isModuleEnabled: (code: string) => boolean;
  reload: () => Promise<void>;
}

const AccessContext = createContext<AccessValue | null>(null);

export function AccessProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const userId = user?.id;
  const [data, setData] = useState<AccessContextData | null>(null);
  const [loadedFor, setLoadedFor] = useState<number | undefined>(undefined);
  const [reloads, setReloads] = useState(0);
  const reload = useCallback(() => {
    setReloads((n) => n + 1);
    return Promise.resolve();
  }, []);

  useEffect(() => {
    if (userId === undefined) return;
    let cancelled = false;
    apiRequest<AccessContextData>("/api/v1/context/")
      .then((loaded) => {
        if (!cancelled) {
          setData(loaded);
          setLoadedFor(userId);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setData(null);
          setLoadedFor(userId);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [userId, reloads]);

  const value = useMemo<AccessValue>(() => {
    const current = userId !== undefined && loadedFor === userId ? data : null;
    const permissions = new Set(current?.permissions ?? []);
    const modules = current?.modules ?? [];
    return {
      ready: userId === undefined || loadedFor === userId,
      modules,
      // The backend remains authoritative; this only decides what the UI offers.
      can: (permission) => current?.is_superuser === true || permissions.has(permission),
      isSuperuser: current?.is_superuser === true,
      isModuleEnabled: (code) => modules.some((m) => m.code === code && m.enabled),
      reload,
    };
  }, [data, userId, loadedFor, reload]);

  return <AccessContext value={value}>{children}</AccessContext>;
}

export function useAccess(): AccessValue {
  const context = useContext(AccessContext);
  if (!context) throw new Error("useAccess must be used within an AccessProvider");
  return context;
}
