import { useQuery } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useMemo } from "react";
import type { ReactNode } from "react";

import { useAuth } from "@/features/identity/AuthContext";
import { queryClient } from "@/shared/api/query";
import { api, unwrap } from "@/shared/api/typed";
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
  const query = useQuery(
    {
      // Per user: a sign-in as someone else never reuses the previous user's context.
      queryKey: ["access-context", userId],
      queryFn: () => unwrap(api.GET("/api/v1/context/")),
      enabled: userId !== undefined,
    },
    queryClient,
  );
  const { refetch } = query;
  const reload = useCallback(async () => {
    await refetch();
  }, [refetch]);
  const data: AccessContextData | null = query.data ?? null;
  // Settled (loaded or failed) for the current user; a failure leaves no permissions.
  const settled = userId === undefined || !query.isPending;

  const value = useMemo<AccessValue>(() => {
    const current = userId !== undefined ? data : null;
    const permissions = new Set(current?.permissions ?? []);
    const modules = current?.modules ?? [];
    return {
      ready: settled,
      modules,
      // The backend remains authoritative; this only decides what the UI offers.
      can: (permission) => current?.is_superuser === true || permissions.has(permission),
      isSuperuser: current?.is_superuser === true,
      isModuleEnabled: (code) => modules.some((m) => m.code === code && m.enabled),
      reload,
    };
  }, [data, userId, settled, reload]);

  return <AccessContext value={value}>{children}</AccessContext>;
}

export function useAccess(): AccessValue {
  const context = useContext(AccessContext);
  if (!context) throw new Error("useAccess must be used within an AccessProvider");
  return context;
}
