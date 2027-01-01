import { useQuery, type QueryClient } from "@tanstack/react-query";
import { api, type ApiError } from "../../api/client";
import type { ChangePreview, CostChoice, CostMissing, FillPreview } from "../../api/types";
import { invalidate } from "../../app/query";
import { t, tEnum, tn } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { formatPaise } from "../../lib/money";

/** "Latest batch", "Typed ₹450.00". */
export function methodText(c: Pick<CostChoice, "method" | "unit_cost_paise">): string {
  return c.method === "entered" ? t("costs.typed", { amount: formatPaise(c.unit_cost_paise ?? 0) }) : tEnum("cost_method", c.method);
}

/** "Latest batch, from 01 Apr 2026". */
export function methodFromText(c: Pick<CostChoice, "method" | "unit_cost_paise" | "start_date">): string {
  return t("costs.method_from", { method: methodText(c), date: formatDate(c.start_date) });
}

/** The product's own method in force today. Choices come newest start first, and none starts in the future. */
export function productChoice(choices: CostChoice[]): CostChoice | undefined {
  return choices.find((c) => c.variant_id === null);
}

const MISSING: CostMissing[] = ["no_choice", "no_stock", "unclear_bill", "average_off"];

/** "4 sales are before any stock with a cost was entered.", one line for each reason. */
export function stillWithoutLines(by: FillPreview["still_without_cost_by_reason"]): string[] {
  return MISSING.filter((m) => by[m]).map((m) => tn(`costs.still_${m}`, by[m]!));
}

/** "SHOPIFY/CLS2001/1" or "RETURN/SHOPIFY/CLS2001/1/1" -> "CLS2001". */
export function orderOf(sourceRef: string): string {
  const parts = sourceRef.split("/");
  return (parts[0] === "RETURN" ? parts[2] : parts[1]) ?? sourceRef;
}

export type CostScope = { product_id: string } | { product_ids: string[] };

/** Previews are worked out by the system and save nothing, so they are read again whenever a screen opens. */
function usePreview<T>(path: string, scope: CostScope) {
  return useQuery<T, ApiError>({
    queryKey: [path, scope],
    queryFn: ({ signal }) => api.post<T>(path, scope, { signal, retries: 1 }),
    staleTime: 0,
  });
}
export const useFillPreview = (scope: CostScope) => usePreview<FillPreview>("/sku-costs/fill/preview", scope);
export const useChangePreview = (productId: string) => usePreview<ChangePreview>("/sku-costs/change/preview", { product_id: productId });

/** After any save here: the cost screens, the ledger and the number on the menu. */
export function costsChanged(qc: QueryClient): void {
  invalidate(qc, "/sku-costs", "/sales-ledger");
}
