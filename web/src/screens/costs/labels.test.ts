import { describe, expect, it } from "vitest";
import type { CostChoice } from "../../api/types";
import { costMethodText, costText } from "../ledger/labels";
import { methodFromText, orderOf, productChoice, stillWithoutLines } from "./labels";

const choice = (over: Partial<CostChoice>): CostChoice => ({
  id: "c", product_id: "p", variant_id: null, start_date: "2026-04-01", method: "latest_batch", unit_cost_paise: null,
  created_at: "2027-01-01T00:00:00Z", replaced_at: null, replaced_reason: null, replacement_id: null, ...over,
});

describe("product cost labels", () => {
  it("says the method and its start date", () => {
    expect(methodFromText(choice({}))).toBe("Latest batch, from 01 Apr 2026");
    expect(methodFromText(choice({ method: "entered", unit_cost_paise: 45000 }))).toBe("Typed ₹450.00, from 01 Apr 2026");
  });
  it("finds the product's own method, not a SKU's", () => {
    const list = [choice({ id: "sku", variant_id: "v", start_date: "2026-12-01" }), choice({ id: "new", start_date: "2026-11-01" }), choice({ id: "old" })];
    expect(productChoice(list)?.id).toBe("new");
    expect(productChoice([list[0]!])).toBeUndefined();
  });
  it("finds the order in a sale's or a return's reference", () => {
    expect(orderOf("SHOPIFY/CLS2001/1")).toBe("CLS2001");
    expect(orderOf("RETURN/SHOPIFY/CLS2001/1/2")).toBe("CLS2001");
  });
  it("gives one line for each reason a sale stays without cost", () => {
    expect(stillWithoutLines({ no_stock: 4, no_choice: 1 })).toEqual([
      "1 sale has no method for its date.", "4 sales are before any stock with a cost was entered.",
    ]);
  });
  it("shows a ledger row's cost and how it was worked out", () => {
    expect(costText({ cogs_basis: "unknown", cogs_paise: 0 })).toBe("Without cost");
    expect(costText({ cogs_basis: "sku_cost", cogs_paise: 45000 })).toBe("₹450.00");
    expect(costMethodText({ cogs_basis: "fifo_batch", cost_method: null })).toBe("Store batches");
    expect(costMethodText({ cogs_basis: "sku_cost", cost_method: "entered" })).toBe("Typed cost");
  });
});
