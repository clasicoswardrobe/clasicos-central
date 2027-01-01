# Phase 1b increment 4: cost per SKU, design note

Clasicos Central. Approved by the owner, 1 January 2027 (C-1 to C-15 and section 4). Built.

The spec (`phase-1b-api-spec.md`) is not available, so this note is based on the build plan, the code as it is, and the
owner's answers in chat on 1 January 2027.

## 1. What it does

Shopify does not say which purchase a sold piece came from, so imported sales have no cost today. The owner chooses how
each product's cost is worked out, and the app fills in the cost of its Shopify sales. Store sales are not touched:
they keep their FIFO cost.

## 2. Decided by the owner (1 January 2027)

| # | Decision |
|---|---|
| C-1 | Three methods: latest batch, weighted average, and a typed cost. Weighted average is built but **switched off** until the CA accepts it (CA question 17). |
| C-2 | Only stock we had on the **sale date** counts. The day of the import makes no difference. |
| C-3 | A purchase counts from its **bill date**, not the day it was typed in. |
| C-4 | Opening stock counts from the day it was entered. Earlier sales stay without cost until a cost is typed for that period. |
| C-5 | Only purchases and opening stock are used. Damaged pieces, count corrections and reversed purchases never count. |
| C-6 | Weighted average uses the quantity **bought**: 10 at ₹460 and 30 at ₹420 is ₹430. Selling stock does not change it. |
| C-7 | Two bills on the same date: latest batch uses the one entered last. |
| C-8 | Stock with a cost of ₹0 is ignored. If nothing else is available, the sale is without cost. |
| C-9 | The choice is made for a product and all its SKUs follow. A single SKU can have its own choice. |
| C-10 | Every choice has a start date. Sales before it keep the earlier choice. |
| C-11 | With no choice, a sale is revenue only and shown as without cost (D3). Nothing is assumed. |
| C-12 | A typed cost is per piece, including transport and other charges, without GST: the same as a purchase's cost. |
| C-13 | Filling sales that have no cost: the app shows how many sales and the total first, and fills them only when the owner confirms. Later imports get their cost automatically. |
| C-14 | A saved cost never changes by itself. The owner asks for it, sees old and new figures, gives a reason, and the old figure is kept in the history. |
| C-15 | The cost screen is built straight after this increment is approved, ahead of screens batch 2. |

## 3. Example

One kurti. Bought 10 at ₹460 (bill 1 November) and 30 at ₹420 (bill 20 November). Typed cost ₹450 from 1 April, then
latest batch from 1 November.

| Sale date | Choice that applies | Cost per piece |
|---|---|---|
| 15 March | none | without cost |
| 10 October | typed | ₹450 |
| 5 November | latest batch | ₹460 |
| 25 November | latest batch | ₹420 |

Weighted average, once switched on, would give ₹430 on 25 November and ₹460 on 5 November.

## 4. How the details follow (approved with this note)

These come from the decisions above or from rules already in force.

1. **SKU and product choices together.** A SKU's own choice wins from its start date. Before that date the product's
   choice applies. A SKU can go back to following its product from a chosen date.
2. **Returns follow their sale.** When a sale gets or changes its cost, returns entered against it change with it, by
   decision D: a piece that can be sold again takes its cost off; a damaged piece is booked as a loss.
3. **A typed cost must be above ₹0.**
4. **Start date.** It may be in the past, so old sales can be given a cost. It may not be in the future.
5. **Choices are never deleted.** A wrong one is replaced or removed with a reason (C-17), and both stay in the history. Replacing a
   choice does not change saved costs (C-14).
6. **Rounding.** A sale's cost is worked out for the whole quantity and rounded once, to the paisa.
7. **A later reversed purchase.** Costs already saved from it stay until the owner asks for a change (C-14).

## 5. How it fits together (for the reviewer)

- Migration `0013_sku_costs.py` (the plan said 0011, which is now taken): dated cost choices for a product or a SKU,
  and a history of changed costs. The dated choices replace the plan's `variants.cost_rule_code`, which could hold
  only one choice with no date.
- New `app/modules/finance/sku_costs.py`, owner only: read and set choices, preview and fill sales without cost,
  preview and change saved costs. Saving needs an Idempotency-Key and is audited.
- The Shopify import and the release of held items use the same calculation when they write a row.
- Ledger rows from store invoices stay append-only.
- Tests `tests/test_1b_sku_costs.py`: the table in section 3, the ₹430 average and that it is refused while switched
  off, each decision above, returns, held items, staff refused, and nothing changing on a repeated request.

## 6. Found while building (decided by the owner, 1 January 2027)

| # | Decision |
|---|---|
| C-16 | The same SKU twice on one bill at different prices: the app does not keep which line came last, so "latest batch" has no clear answer. Such a sale stays without cost, with the reason shown; the owner can type a cost. |
| C-17 | A choice made by mistake can be removed, with a reason. The choice before it applies again. It stays in the history, and saved costs do not change. |

Switching weighted average on, once the CA agrees, is one server setting: `AVERAGE_COST_ENABLED=true`.

## 7. Not in this increment

- Stock changes for Shopify sales (Phase 4, decision 36).
- Profit figures (Increment 10).
- The cost screen: its own design note, straight after this (C-15).
