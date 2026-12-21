import { api } from "../api/client";

/**
 * Page views and errors only, with route patterns and error codes, never field values
 * (Phase 2, section 12). IDs are replaced by ":id" before sending; the server refuses anything else.
 */
const queue: { type: "page_view" | "error"; route: string; code?: string }[] = [];
let timer: ReturnType<typeof setTimeout> | null = null;

export function routePattern(path: string): string {
  return path
    .replace(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi, ":id")
    .replace(/\/\d+(?=\/|$)/g, "/:n")
    .replace(/[^a-z0-9\-/:]/gi, "")
    .toLowerCase()
    .slice(0, 100) || "/";
}

function flush() {
  timer = null;
  const events = queue.splice(0, 50);
  if (!events.length || import.meta.env.MODE === "test") return;
  void api.post("/client-events", { events }, { retries: 0 }).catch(() => {});
}

function push(e: (typeof queue)[number]) {
  queue.push(e);
  if (!timer) timer = setTimeout(flush, 5000);
}

export function reportPageView(path: string): void {
  push({ type: "page_view", route: routePattern(path) });
}

export function reportError(path: string, code: string): void {
  push({ type: "error", route: routePattern(path), code: code.replace(/[^a-z0-9_]/g, "_").slice(0, 60) });
}
