import type { HeldRow, LedgerRow, Page } from "../api/types";
import { useAuth } from "./auth";
import { useItem } from "./query";

/**
 * Waiting work shown beside the menu items (design note W-2): Shopify items held for a product match, and Shopify
 * refunds with no return entered. Owner only. Every save that changes them invalidates "/held-rows", so the counts
 * update straight away.
 */
export function useWorkCounts(): Record<string, number> {
  const { isOwner } = useAuth();
  const held = useItem<Page<HeldRow>>("/held-rows", { limit: 1 }, { enabled: isOwner });
  const refunds = useItem<Page<LedgerRow>>("/held-rows", { kind: "refund_not_entered", limit: 1 }, { enabled: isOwner });
  return {
    "/held-items": held.data?.total_estimate ?? 0,
    "/refund-reminders": refunds.data?.total_estimate ?? 0,
  };
}
