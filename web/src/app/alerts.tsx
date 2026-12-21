import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "../api/client";
import type { Alert, AlertPage } from "../api/types";
import { useAuth } from "./auth";

interface AlertsState {
  open: Alert[];
  count: number;
  loaded: boolean;
  refresh: () => Promise<void>;
  markSeen: (id: string) => Promise<void>;
}

const Ctx = createContext<AlertsState>({ open: [], count: 0, loaded: false, refresh: async () => {}, markSeen: async () => {} });
const POLL_MS = 60_000;
const OVERLAP_MS = 5_000; // re-read a few seconds back, so an alert committed during the last poll is not missed

/**
 * Owner alerts (Phase 2, 4.6 and 8.7): one full load, then every 60 seconds only what changed
 * since the last poll's server_time. Paused while the app is hidden; refreshed on focus.
 */
export function AlertsProvider({ children }: { children: ReactNode }) {
  const { isOwner, user } = useAuth();
  const [map, setMap] = useState<Map<string, Alert>>(new Map());
  const [loaded, setLoaded] = useState(false);
  const since = useRef<string | null>(null);
  const busy = useRef(false);

  const poll = useCallback(async () => {
    if (!isOwner || busy.current) return;
    busy.current = true;
    try {
      if (!since.current) {
        const page = await api.get<AlertPage>("/alerts", { status: "open", limit: 200 });
        setMap(new Map(page.items.map((a) => [a.id, a])));
        since.current = page.server_time;
      } else {
        const from = new Date(Date.parse(since.current) - OVERLAP_MS).toISOString();
        const page = await api.get<AlertPage>("/alerts", { since: from, limit: 200 });
        setMap((prev) => {
          const next = new Map(prev);
          for (const a of page.items) {
            if (a.status === "open") next.set(a.id, a);
            else next.delete(a.id);
          }
          return next;
        });
        since.current = page.server_time;
      }
      setLoaded(true);
    } catch {
      /* the next poll tries again; the banner shows if we are offline */
    } finally {
      busy.current = false;
    }
  }, [isOwner]);

  useEffect(() => {
    since.current = null;
    setMap(new Map());
    setLoaded(false);
    if (!isOwner) return;
    void poll();
    let timer: ReturnType<typeof setInterval> | null = null;
    const start = () => {
      if (!timer) timer = setInterval(() => void poll(), POLL_MS);
    };
    const stop = () => {
      if (timer) clearInterval(timer);
      timer = null;
    };
    const onVis = () => {
      if (document.visibilityState === "visible") {
        void poll();
        start();
      } else stop();
    };
    if (document.visibilityState === "visible") start();
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("focus", onVis);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("focus", onVis);
    };
  }, [isOwner, user?.id, poll]);

  const markSeen = useCallback(async (id: string) => {
    await api.post(`/alerts/${id}/seen`);
    setMap((prev) => {
      const next = new Map(prev);
      next.delete(id);
      return next;
    });
  }, []);

  const value = useMemo<AlertsState>(() => {
    const open = [...map.values()].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
    return { open, count: open.length, loaded, refresh: poll, markSeen };
  }, [map, loaded, poll, markSeen]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAlerts(): AlertsState {
  return useContext(Ctx);
}
