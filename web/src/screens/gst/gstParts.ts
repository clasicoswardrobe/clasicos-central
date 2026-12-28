import type { GstFilingStatus } from "../../api/types";
import type { Tone } from "../../design/components";

/** "2026-11" -> "November 2026". */
export function monthLabel(period: string): string {
  const [y, m] = period.split("-").map(Number) as [number, number];
  return new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(Date.UTC(y, m - 1, 1)));
}

export function filingTone(status: GstFilingStatus): Tone {
  return status === "filed" ? "success" : status === "partly_filed" ? "warning" : status === "not_filed" ? "info" : "neutral";
}

/** Financial years from this one back to 2017-18, when GST began. */
export function yearOptions(currentFy: string): string[] {
  const out: string[] = [];
  for (let y = Number(currentFy.slice(0, 4)); y >= 2017; y--) out.push(`${y}-${String((y + 1) % 100).padStart(2, "0")}`);
  return out;
}

/** The financial year a month belongs to. */
export function fyOf(period: string): string {
  const [y, m] = period.split("-").map(Number) as [number, number];
  const start = m >= 4 ? y : y - 1;
  return `${start}-${String((start + 1) % 100).padStart(2, "0")}`;
}

export const GST_FILING_PATHS = ["/gst-filings", "/expenses", "/home"];
