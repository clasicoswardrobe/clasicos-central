/** One option value for display: sizes and short codes in capitals (l -> L, 3xl -> 3XL), words with a capital first letter. */
export function formatOptionValue(v: unknown): string {
  const s = String(v);
  if (/^\d?x{0,3}[sml]$|^\d?xl$|^x{1,3}l$/i.test(s) || (s.length <= 3 && /^[a-z]+$/i.test(s))) return s.toUpperCase();
  return (s.charAt(0).toUpperCase() + s.slice(1)).replace(/([a-z])-(?=[a-z])/gi, "$1 ");
}

/**
 * A variant's options for display: "L · White · 3/4". Keys starting with "_" hold import
 * bookkeeping (for example `_shopify`) and are never shown, nor are objects or empty values.
 */
export function formatOptions(attrs: Record<string, unknown> | null | undefined): string {
  if (!attrs) return "";
  return Object.entries(attrs)
    .filter(([k, v]) => !k.startsWith("_") && v !== null && v !== "" && (typeof v === "string" || typeof v === "number" || typeof v === "boolean"))
    .map(([, v]) => formatOptionValue(v))
    .join(" · ");
}
