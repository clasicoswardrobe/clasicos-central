import { useEffect, useState, useSyncExternalStore } from "react";
import { api } from "../api/client";
import type { Location, Page } from "../api/types";
import { CLOCK_WARN_MS, clockSkewMs, onClockChange, serverNow } from "../lib/clock";
import { todayIst } from "../lib/dates";
import { deviceLocation } from "../lib/device";
import { isOnline, onOnlineChange } from "../lib/online";
import { useItem } from "./query";

export function useOnline(): boolean {
  return useSyncExternalStore(onOnlineChange, isOnline, () => true);
}

export function useClockSkew(): number {
  return useSyncExternalStore(onClockChange, clockSkewMs, () => 0);
}

export function useClockWarning(): boolean {
  return Math.abs(useClockSkew()) > CLOCK_WARN_MS;
}

/** Today's IST date by the server's clock, never the device's. */
export function useToday(): string {
  useClockSkew();
  return todayIst(serverNow());
}

export function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return v;
}

export function useLocations() {
  return useItem<Page<Location>>("/locations", undefined, { staleTime: 5 * 60_000 });
}

/** Locations that can sell (an active store or godown with a GSTIN). */
export function sellingLocations(locs: Location[] | undefined): Location[] {
  return (locs ?? []).filter((l) => l.active && (l.type === "store" || l.type === "godown"));
}

/** The location this device uses by default; falls back to the first store. */
export function useDeviceLocation(): [string | null, Location[]] {
  const locs = useLocations();
  const [id, setId] = useState(deviceLocation());
  useEffect(() => {
    const on = () => setId(deviceLocation());
    window.addEventListener("cc-device-location", on);
    return () => window.removeEventListener("cc-device-location", on);
  }, []);
  const selling = sellingLocations(locs.data?.items);
  const chosen = selling.find((l) => l.id === id)?.id ?? selling.find((l) => l.type === "store")?.id ?? selling[0]?.id ?? null;
  return [chosen, selling];
}

export function useDocumentTitle(title: string): void {
  useEffect(() => {
    document.title = title ? `${title} · Clasicos` : "Clasicos";
  }, [title]);
}

export async function fetchAll<T>(path: string, params: Record<string, string | number | boolean | undefined> = {}): Promise<T[]> {
  const out: T[] = [];
  let cursor: string | undefined;
  for (let i = 0; i < 20; i++) {
    const page = await api.get<Page<T>>(path, { ...params, limit: 200, cursor });
    out.push(...page.items);
    if (!page.next_cursor) break;
    cursor = page.next_cursor;
  }
  return out;
}
