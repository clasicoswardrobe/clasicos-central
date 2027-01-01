import type { HeldRow, LedgerRow, Page } from "../api/types";
import { useAuth } from "./auth";
import { useItem } from "./query";

/**
 * Waiting work shown beside the menu items (design note W-2): Shopify items held for a product match, Shopify
 * refunds with no return entered, and sales without a cost (product costs note P-1). Owner only. Every save that
 * changes them invalidates "/held-rows" or "/sales-ledger", so the counts update straight away.
 */
export function useWorkCounts(): Record<string, number> {
  const { isOwner } = useAuth();
  const held = useItem<Page<HeldRow>>("/held-rows", { limit: 1 }, { enabled: isOwner });
  const refunds = useItem<Page<LedgerRow>>("/held-rows", { kind: "refund_not_entered", limit: 1 }, { enabled: isOwner });
  const costs = useItem<Page<LedgerRow>>("/sales-ledger", { without_cost: true, limit: 1 }, { enabled: isOwner });
  return {
    "/held-items": held.data?.total_estimate ?? 0,
    "/product-costs": costs.data?.total_estimate ?? 0,
    "/refund-reminders": refunds.data?.total_estimate ?? 0,
  };
}
