import {
  QueryClient,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryKey,
} from "@tanstack/react-query";
import { useMemo } from "react";
import { api, ApiError } from "../api/client";
import type { Page } from "../api/types";

/**
 * Cache rules (Phase 2, 8.2): GET responses are fresh for 30 s unless a screen says otherwise
 * (home and lookups 10 s, stock 0). After a write, related lists and details are invalidated.
 * Retries for GET are done in the API client (1, 3, 8 s), so the query layer does not retry again.
 */
export const STALE = { default: 30_000, home: 10_000, lookup: 10_000, stock: 0 } as const;

export function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: STALE.default,
        retry: false,
        refetchOnWindowFocus: false,
        throwOnError: false,
      },
      mutations: { retry: false },
    },
  });
}

type Params = Record<string, string | number | boolean | null | undefined>;

export function useItem<T>(path: string | null, params?: Params, opts: { staleTime?: number; enabled?: boolean } = {}) {
  return useQuery<T, ApiError>({
    queryKey: [path, params ?? {}],
    queryFn: ({ signal }) => api.get<T>(path!, params, { signal }),
    enabled: !!path && (opts.enabled ?? true),
    staleTime: opts.staleTime,
  });
}

/** A cursor-paginated list with "Load more". */
export function useList<T>(path: string, params: Params = {}, opts: { staleTime?: number; enabled?: boolean } = {}) {
  const q = useInfiniteQuery<Page<T>, ApiError>({
    queryKey: [path, "list", params],
    queryFn: ({ pageParam, signal }) => api.get<Page<T>>(path, { ...params, cursor: pageParam as string | undefined }, { signal }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    staleTime: opts.staleTime,
    enabled: opts.enabled ?? true,
  });
  const items = useMemo(() => q.data?.pages.flatMap((p) => p.items) ?? [], [q.data]);
  const first = q.data?.pages[0];
  return { ...q, items, total: first?.total_estimate, totalCapped: first?.total_is_capped };
}

/** A write: invalidates the given path prefixes on success. */
export function useWrite<TBody, TOut>(fn: (body: TBody) => Promise<TOut>, invalidate: string[] = []) {
  const qc = useQueryClient();
  return useMutation<TOut, ApiError, TBody>({
    mutationFn: fn,
    onSuccess: () => {
      for (const prefix of invalidate) {
        void qc.invalidateQueries({
          predicate: (q) => typeof q.queryKey[0] === "string" && (q.queryKey[0] as string).startsWith(prefix),
        });
      }
    },
  });
}

export function invalidate(qc: QueryClient, ...prefixes: string[]): void {
  for (const prefix of prefixes) {
    void qc.invalidateQueries({
      predicate: (q: { queryKey: QueryKey }) => typeof q.queryKey[0] === "string" && (q.queryKey[0] as string).startsWith(prefix),
    });
  }
}
