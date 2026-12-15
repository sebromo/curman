import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useCallback } from "react";

import { ApiError, apiRequest } from "./client";
import { queryClient } from "./query";

export interface ApiData<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
}

/**
 * Loads a GET endpoint through the shared query cache; `path` null skips the request. Screens
 * that ask for the same path share one request, and stale responses are ignored.
 */
export function useApiData<T>(path: string | null, fallbackError: string): ApiData<T> {
  const query = useQuery(
    {
      queryKey: ["api", path],
      queryFn: () => apiRequest<T>(path ?? ""),
      enabled: path !== null,
      // Keep showing the previous data while another path or a reload is in flight.
      placeholderData: keepPreviousData,
    },
    queryClient,
  );
  const { refetch } = query;
  const reload = useCallback(() => void refetch(), [refetch]);
  const error = query.error;
  return {
    data: query.data ?? null,
    error: error === null ? null : error instanceof ApiError ? error.message : fallbackError,
    loading: path !== null && query.isFetching,
    reload,
  };
}
