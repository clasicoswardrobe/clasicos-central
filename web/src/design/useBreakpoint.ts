import { useSyncExternalStore } from "react";

/** Phase 2, 3.1: xs < 600, sm 600-899, md 900-1199, lg 1200+. */
export type Breakpoint = "xs" | "sm" | "md" | "lg";

const QUERIES: [Breakpoint, string][] = [
  ["lg", "(min-width: 1200px)"],
  ["md", "(min-width: 900px)"],
  ["sm", "(min-width: 600px)"],
];

function current(): Breakpoint {
  if (typeof window === "undefined" || !window.matchMedia) return "lg";
  for (const [bp, q] of QUERIES) if (window.matchMedia(q).matches) return bp;
  return "xs";
}

function subscribe(cb: () => void) {
  if (typeof window === "undefined" || !window.matchMedia) return () => {};
  const mqs = QUERIES.map(([, q]) => window.matchMedia(q));
  mqs.forEach((m) => m.addEventListener("change", cb));
  return () => mqs.forEach((m) => m.removeEventListener("change", cb));
}

export function useBreakpoint(): Breakpoint {
  return useSyncExternalStore(subscribe, current, () => "lg");
}

export function isWide(bp: Breakpoint): boolean {
  return bp === "md" || bp === "lg";
}
