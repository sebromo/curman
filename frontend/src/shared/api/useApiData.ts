import { useCallback, useEffect, useState } from "react";

import { ApiError, apiRequest } from "./client";

export interface ApiData<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
}

interface Settled<T> {
  key: string;
  data: T | null;
  error: string | null;
}

/** Loads a GET endpoint, ignoring stale responses; `path` null skips the request. */
export function useApiData<T>(path: string | null, fallbackError: string): ApiData<T> {
  const [tick, setTick] = useState(0);
  const [settled, setSettled] = useState<Settled<T> | null>(null);
  const reload = useCallback(() => setTick((n) => n + 1), []);
  const key = `${path ?? ""}#${String(tick)}`;

  useEffect(() => {
    if (path === null) return;
    let cancelled = false;
    apiRequest<T>(path)
      .then((body) => {
        if (!cancelled) setSettled({ key, data: body, error: null });
      })
      .catch((caught: unknown) => {
        if (!cancelled)
          setSettled((prev) => ({
            key,
            data: prev?.data ?? null,
            error: caught instanceof ApiError ? caught.message : fallbackError,
          }));
      });
    return () => {
      cancelled = true;
    };
  }, [path, key, fallbackError]);

  return {
    // Keep showing the previous data while a reload is in flight.
    data: settled?.data ?? null,
    error: settled?.key === key ? settled.error : null,
    loading: path !== null && settled?.key !== key,
    reload,
  };
}
