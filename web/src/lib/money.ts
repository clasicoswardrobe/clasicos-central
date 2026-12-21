/** Money is integer paise everywhere. These helpers never go through floating point. */

const grouping = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });

/** 12345600 -> "₹1,23,456.00" (Indian digit grouping, always two decimals). */
export function formatPaise(paise: number | null | undefined, opts: { sign?: boolean } = {}): string {
  if (paise === null || paise === undefined || !Number.isFinite(paise)) return "—";
  const n = Math.trunc(paise);
  const neg = n < 0;
  const abs = Math.abs(n);
  const rupees = Math.floor(abs / 100);
  const p = String(abs % 100).padStart(2, "0");
  const sign = neg ? "−" : opts.sign && n > 0 ? "+" : "";
  return `${sign}₹${grouping.format(rupees)}.${p}`;
}

/** Plain rupees for inputs: 105000 -> "1050.00". */
export function paiseToInput(paise: number | null | undefined): string {
  if (paise === null || paise === undefined) return "";
  const neg = paise < 0;
  const abs = Math.abs(Math.trunc(paise));
  return `${neg ? "-" : ""}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, "0")}`;
}

/**
 * "1,050.5" -> 105050. Accepts digits, Indian or western commas, an optional ₹ and at most two
 * decimals. Returns null for anything else, so a field never silently becomes a wrong amount.
 */
export function parseRupeesToPaise(input: string): number | null {
  const s = input.trim().replace(/^₹\s*/, "").replace(/,/g, "");
  const m = /^(\d{1,11})(?:\.(\d{0,2}))?$/.exec(s);
  if (!m) return null;
  const whole = m[1] ?? "0";
  const frac = (m[2] ?? "").padEnd(2, "0");
  return Number(whole) * 100 + Number(frac);
}
