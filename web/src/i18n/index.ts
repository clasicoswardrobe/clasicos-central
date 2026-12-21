/**
 * Every on-screen string lives in one file per language (Phase 2, 3 and 11), so Malayalam, Hindi
 * and Tamil can be added later without touching components. Keys are type-checked: a missing or
 * misspelt key fails the build. ESLint (i18next/no-literal-string) refuses bare text in JSX.
 */
import { en } from "./en";

type Leaves<T, P extends string = ""> = {
  [K in keyof T & string]: T[K] extends string ? `${P}${K}` : Leaves<T[K], `${P}${K}.`>;
}[keyof T & string];

export type MessageKey = Leaves<typeof en>;
type Vars = Record<string, string | number | null | undefined>;

const messages: Record<string, unknown> = en;

function lookup(key: string): string {
  let cur: unknown = messages;
  for (const part of key.split(".")) {
    cur = (cur as Record<string, unknown> | undefined)?.[part];
  }
  return typeof cur === "string" ? cur : key;
}

/** t("invoice.saved", { number: "INV-2026-27-0001" }) */
export function t(key: MessageKey, vars?: Vars): string {
  const s = lookup(key);
  return vars ? s.replace(/\{(\w+)\}/g, (_m, k: string) => String(vars[k] ?? "")) : s;
}

/** Plural form: picks `${key}_one` or `${key}_other` and fills {count}. */
export function tn(key: string, count: number, vars?: Vars): string {
  const k = `${key}_${count === 1 ? "one" : "other"}`;
  return t(k as MessageKey, { count: new Intl.NumberFormat("en-IN").format(count), ...vars });
}

/** Free-form labels that come from data (enum values) with a fallback to the raw value. */
export function tEnum(group: string, value: string | null | undefined): string {
  if (!value) return "—";
  const s = lookup(`enums.${group}.${value}`);
  return s === `enums.${group}.${value}` ? value.replace(/_/g, " ") : s;
}
