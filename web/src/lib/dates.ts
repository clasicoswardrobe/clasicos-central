/** Dates and times are shown in IST. The client never uses its own clock for business dates. */

const TZ = "Asia/Kolkata";
const dateFmt = new Intl.DateTimeFormat("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: TZ });
const timeFmt = new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: TZ });

/** "2026-12-21" or an ISO timestamp -> "21 Dec 2026". A date-only string is not shifted by time zone. */
export function formatDate(v: string | Date | null | undefined): string {
  if (!v) return "—";
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v)) {
    const [y, m, d] = v.split("-").map(Number) as [number, number, number];
    return dateFmt.format(new Date(Date.UTC(y, m - 1, d, 6)));
  }
  return dateFmt.format(typeof v === "string" ? new Date(v) : v);
}

/** "3:05 pm" in IST. */
export function formatTime(v: string | Date | null | undefined): string {
  if (!v) return "—";
  return timeFmt.format(typeof v === "string" ? new Date(v) : v).replace(/\s?([ap])\.?m\.?$/i, " $1m").toLowerCase();
}

export function formatDateTime(v: string | null | undefined): string {
  return v ? `${formatDate(v)}, ${formatTime(v)}` : "—";
}

/** Today's IST date as YYYY-MM-DD, taken from the server's clock when we know its offset. */
export function todayIst(serverNow: Date = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" })
    .format(serverNow);
  return parts; // en-CA formats as YYYY-MM-DD
}

/** Financial year label for an IST date: April to March, shown as "2026-27". */
export function financialYear(isoDate: string): string {
  const [y, m] = isoDate.split("-").map(Number) as [number, number];
  const start = m >= 4 ? y : y - 1;
  return `${start}-${String((start + 1) % 100).padStart(2, "0")}`;
}

export type RangePreset = "today" | "this_week" | "this_month" | "this_fy";

/** Inclusive IST date range for a preset; the week starts on Monday. */
export function presetRange(preset: RangePreset, today: string): { from: string; to: string } {
  const [y, m, d] = today.split("-").map(Number) as [number, number, number];
  const iso = (dt: Date) => dt.toISOString().slice(0, 10);
  const base = new Date(Date.UTC(y, m - 1, d));
  switch (preset) {
    case "today":
      return { from: today, to: today };
    case "this_week": {
      const dow = (base.getUTCDay() + 6) % 7;
      return { from: iso(new Date(Date.UTC(y, m - 1, d - dow))), to: today };
    }
    case "this_month":
      return { from: `${today.slice(0, 7)}-01`, to: today };
    case "this_fy": {
      const start = m >= 4 ? y : y - 1;
      return { from: `${start}-04-01`, to: today };
    }
  }
}

/** Current period for counts: "2026-12". */
export function currentPeriod(today: string): string {
  return today.slice(0, 7);
}
