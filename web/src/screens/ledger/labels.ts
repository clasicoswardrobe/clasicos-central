import type { GstRule, LedgerRow } from "../../api/types";
import { t, tEnum } from "../../i18n";
import { formatPaise } from "../../lib/money";

/** "5%", or "5% up to ₹2,500.00, 18% above". */
export function rateText(r: Pick<GstRule, "rate_below" | "rate_above" | "threshold_paise">): string {
  const pct = (x: string) => `${Number(x)}%`;
  if (r.threshold_paise === null || r.rate_above === null) return pct(r.rate_below);
  return t("gst.rate_split", { below: pct(r.rate_below), limit: formatPaise(r.threshold_paise), above: pct(r.rate_above) });
}

/** What the price limit is measured on: "Price before tax, after discount". */
export function basisText(r: Pick<GstRule, "threshold_basis" | "threshold_after_discount" | "threshold_paise">): string {
  if (r.threshold_paise === null || !r.threshold_basis) return "—";
  return t("gst.basis_text", {
    basis: tEnum("threshold_basis", r.threshold_basis),
    discount: r.threshold_after_discount ? t("gst.after_discount") : t("gst.before_discount"),
  });
}

/** The order or invoice number a ledger row came from: "CLS2001", "INV-2026-27-0001". */
export function refNumber(r: Pick<LedgerRow, "source" | "source_ref">): string {
  const parts = r.source_ref.split("/");
  if (r.source === "import") return parts[1] ?? r.source_ref; // SHOPIFY/<order>/<n>
  if (r.source === "return") return parts[2] ?? r.source_ref; // RETURN/SHOPIFY/<order>/<n>/<k>
  if (parts[0] === "CANCEL") return parts[1] ?? r.source_ref; // CANCEL/<invoice number>/<line>
  return parts[0] ?? r.source_ref; // <invoice or credit note number>/<line>
}

/** What a row is: store invoice, store credit note, invoice cancelled, Shopify sale, Shopify return. */
export function sourceText(r: Pick<LedgerRow, "source" | "source_ref" | "qty">): string {
  if (r.source === "invoice") {
    if (r.source_ref.startsWith("CANCEL/")) return t("ledger.kind_cancel");
    return Number(r.qty) < 0 ? t("ledger.kind_credit_note") : t("ledger.kind_invoice");
  }
  return tEnum("ledger_source", r.source);
}

/** Product and SKU, falling back to the name Shopify wrote. */
export function productText(r: Pick<LedgerRow, "product_name" | "sku_snapshot" | "item_name">): string {
  return [r.product_name ?? r.item_name, r.sku_snapshot].filter(Boolean).join(" · ") || "—";
}

/** The cost of a row, a minus on a return that can be sold again, or "Without cost" (product costs note, P-8). */
export function costText(r: Pick<LedgerRow, "cogs_basis" | "cogs_paise">): string {
  return r.cogs_basis === "unknown" ? t("costs.without_cost") : formatPaise(r.cogs_paise);
}

/** How the cost was worked out: "Latest batch", or "Store batches" for store sales. */
export function costMethodText(r: Pick<LedgerRow, "cogs_basis" | "cost_method">): string {
  return r.cogs_basis === "fifo_batch" ? t("ledger.cost_store") : tEnum("cost_method", r.cost_method);
}

/** A Shopify sale a return can be entered against (D-6). */
export function isShopifySale(r: Pick<LedgerRow, "source" | "channel">): boolean {
  return r.source === "import" && r.channel === "shopify";
}
