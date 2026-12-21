/** Server clock tracking (Phase 2, 8.9). Every API response carries X-Server-Time. */

let offsetMs = 0;
let known = false;
const listeners = new Set<() => void>();

export const CLOCK_WARN_MS = 2 * 60 * 1000;

export function noteServerTime(header: string | null, receivedAt = Date.now()): void {
  if (!header) return;
  const server = Date.parse(header);
  if (Number.isNaN(server)) return;
  const next = server - receivedAt;
  const changed = !known || Math.abs(next - offsetMs) > 1000;
  offsetMs = next;
  known = true;
  if (changed) listeners.forEach((l) => l());
}

/** The server's idea of now, from the last response. */
export function serverNow(): Date {
  return new Date(Date.now() + offsetMs);
}

export function clockSkewMs(): number {
  return known ? offsetMs : 0;
}

export function onClockChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
