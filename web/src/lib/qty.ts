/** Quantities travel as decimal strings with up to 3 places (fabric in metres) or whole pieces. */

export type QtyUnit = "piece" | "metre";

export function qtyStep(unit: QtyUnit | undefined): string {
  return unit === "metre" ? "0.001" : "1";
}

/** "2.500" -> "2.5", "3.000" -> "3". */
export function formatQty(q: string | number | null | undefined): string {
  if (q === null || q === undefined || q === "") return "—";
  const s = String(q);
  if (!/^-?\d+(\.\d+)?$/.test(s)) return s;
  return s.includes(".") ? s.replace(/\.?0+$/, "") : s;
}

/** Validates what the user typed; returns the string to send, or null when it is not valid. */
export function parseQty(input: string, unit: QtyUnit | undefined, { allowZero = false } = {}): string | null {
  const s = input.trim();
  const re = unit === "metre" ? /^\d{1,8}(\.\d{1,3})?$/ : /^\d{1,8}$/;
  if (!re.test(s)) return null;
  if (!allowZero && /^0+(\.0+)?$/.test(s)) return null;
  return s;
}

/** Adds or subtracts one step, never below zero, keeping 3 decimals for metres. */
export function stepQty(current: string, unit: QtyUnit | undefined, dir: 1 | -1): string {
  const scale = unit === "metre" ? 1000 : 1;
  const [w = "0", f = ""] = (current || "0").split(".");
  let n = Number(w) * scale + (unit === "metre" ? Number(f.padEnd(3, "0").slice(0, 3)) : 0);
  n = Math.max(0, n + dir * scale);
  if (unit !== "metre") return String(n);
  return formatQty(`${Math.floor(n / 1000)}.${String(n % 1000).padStart(3, "0")}`);
}

export function compareQty(a: string | number, b: string | number): number {
  return Number(a) - Number(b);
}
