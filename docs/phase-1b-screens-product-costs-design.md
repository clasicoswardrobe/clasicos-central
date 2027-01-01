# Product costs screen: design note

Clasicos Central. Approved by the owner, 1 January 2027 (P-1 to P-9 and section 4). Built and approved.

The screen for Increment 4 (`docs/phase-1b-increment-4-design.md`, C-1 to C-17), built ahead of screens batch 2 (C-15).
It is based on that note, the API as built, the batch 1 screens, and the owner's answers in chat on 1 January 2027.

## 1. Rules for the screen

The batch 1 rules apply: owner only, the same look as the rest of the app, works on phone, tablet and desktop, amounts in
rupees, saving twice never saves twice, and everything updates without reloading. Main device: desktop.

One difference from batch 1: here the owner does type an amount, the cost per piece (C-12).

## 2. Decided by the owner (1 January 2027)

| # | Decision |
|---|---|
| P-1 | The screen is **Product costs**, under Money next to Sales ledger. The menu shows a number when sales have no cost. |
| P-2 | Several products can be ticked and given the same method and start date at once. A typed cost is set one product at a time. |
| P-3 | When several are ticked, products that already have a method are left alone. The screen names them before saving. |
| P-4 | For a product's first method, the start date shows the start of the financial year (now 1 April 2026). It can be changed. |
| P-5 | After a method is saved, the sales that would get a cost are shown straight away, with **Fill** and **Not now**. |
| P-6 | Weighted average is shown greyed out, with "Waiting for the CA", until it is switched on. |
| P-7 | When saved costs differ from the current method, the product's page says how many, with a **Review** button. |
| P-8 | The sales ledger shows each sale's cost, or "Without cost", with a filter for those sales. A sale's own page shows the method used. No profit yet. |
| P-9 | The product's own page shows its method in one line, for the owner only, with a link to this screen. |

## 3. The screens

### K-1. Product costs (the list)

- Each product: its name, the method in force today (for example "Latest batch, from 1 April 2026", "Typed ₹450.00", or
  "Not chosen"), and how many of its sales have no cost.
- Search by product name, and a filter for "has sales without cost".
- Tick boxes, and one to tick every product shown. With some ticked: **Set method** (P-2, P-3).
- Opening a product goes to K-2.

### K-2. One product

- **Notices** at the top, only when they apply: sales without a cost (with **Fill**), and saved costs that differ
  (with **Review**).
- **Methods**: the product's methods by start date, newest first. Each can be changed or removed, with a reason.
- **SKUs**: each SKU, whether it follows the product or has its own method, and its cost per piece today. A SKU with no
  cost says why, for example "No stock with a cost yet" or "One bill has this SKU at two prices".
- **Set method** for the product, or for one SKU. A SKU can go back to following its product.
- **History**: methods replaced or removed, and costs changed, each with its date and reason. Closed until opened.

### K-3. Set or change a method (a dialog)

- Latest batch, weighted average (P-6) or typed cost, and the start date. For a typed cost, the amount per piece with
  the hint "Include transport and other charges. Leave out GST."
- Changing one also asks for a reason.

### K-4. Fill sales without a cost (a dialog)

- "12 sales would get a cost. Total ₹5,520.00", with the sales listed: order, date, SKU, quantity, cost.
- Sales that would still have none are counted with the reason, for example "4 sales are before any stock was entered".
- **Fill** or **Not now**. If the figures changed meanwhile, nothing is saved and the new figures are shown.

### K-5. Review saved costs (a dialog)

- The sales whose saved cost differs: the saved cost, the new cost, and both totals. A sale that would go back to
  "Without cost" is marked.
- Asks for a reason, then **Save new costs**, or **Keep as they are**.

### K-6. Small changes elsewhere

- **Sales ledger:** a cost column and a "without cost" filter. **A sale's page:** its cost and the method used. Store
  sales show their own FIFO cost, as "Store batches".
- **Product page:** the line in P-9.

## 4. How the details follow (approved with this note)

These follow from the decisions above.

1. **The menu number counts sales**, not products: 12 sales without a cost shows 12.
2. **"Already has a method"** (P-3) means any method in force for the product, whatever its start date. A method set
   only on one of its SKUs does not count, and that SKU keeps its own.
3. **After setting several products**, one Fill step covers all of them together (P-5).
4. **On a phone**, one product at a time is set; ticking several is for tablet and desktop, as with other lists.
5. **Returns in the ledger** show their cost with a minus when the piece can be sold again. For a damaged piece, the
   sale's page shows the loss.

## 5. Small additions to the system (for the reviewer)

No migration. In `app/modules/finance/`:

- Setting one method for several products in one save, skipping those that have one, with a preview of which.
- Fill and its preview for several products together.
- The count of sales without a cost, for the menu.
- The sales ledger: a filter for sales without a cost, and the method used on one sale.

Tests: API tests for each addition; browser tests on phone and desktop for choosing, filling, reviewing and removing,
the ledger column, the product page line, accessibility, and that staff cannot see or open any of it.

## 6. Settled while building (approved by the owner at review)

1. In the sales ledger table, review marks now sit under the product name. The cost column left no room for their own.
2. The start date for a product's or SKU's second or later method shows today (P-4 covers only the first).
3. Ticks are cleared when the search or filter changes, so no product out of sight is set by mistake.

## 7. Not in this screen

- Profit and margin figures (Increment 10 and screens batch 2).
- Downloading costs as a file (it comes with the reports).
