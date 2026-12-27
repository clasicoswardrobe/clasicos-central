# Phase 1b increment 3: Shopify orders import, design note

Clasicos Central. Approved by the owner, 27 December 2026 (D-1 to D-7, Q1 to Q7).

Built on the import framework from increment 2. The spec (`phase-1b-api-spec.md`) is not available, so this note is
based on the build plan, the owner's answers in chat on 27 December 2026, and two real Shopify exports
(`orders_export.csv`, 3 orders; `refund.csv`, 1 order). The real files are not copied into the project. The test file
will be made-up data in the same layout.

Section 2 lists what the owner has decided. Section 3 lists the points still open. Nothing is built until every point
in section 3 has an answer.

## 1. What the Shopify export looks like

- One row per item. An order with two items has two rows. The second row repeats only the order name, the order
  date and the item columns; the money, status and address columns are blank.
- 79 columns. Every item seen has a blank `Lineitem sku`.
- Every order shows tax 0.00, labelled "IGST 18%", even when delivered inside Kerala. The labels cannot be trusted.
- An order discount is in `Discount Amount`, on the order's first row. `Lineitem discount` was 0.00 on every item seen.
- There is no refund date and no list of refunded items: only the order total `Refunded Amount`, and `Cancelled at`
  when the order was cancelled.
- Item names follow a pattern, but not always the same one:
  "Kantha cotton coord set - CLS0170 - lavender / L" has a product code;
  "Net Cotta Kurti with Yoke Heavy Embroidery - White / M" has none.

## 2. Decided by the owner (27 December 2026)

### D-1. Matching an item to a product (decision 38)

Items have no SKU, so each item name is matched to a product variant once, and the match is saved
(`shopify_line_map`). A SKU is used first wherever Shopify gives one.

- When an item name has no saved match, the row is **held**. The owner picks the variant once; the app saves the match
  and writes every held row with that name.
- The app suggests a variant to make this quick. A name with a product code, colour and size suggests the SKU built
  the same way as the products import built them: "CLS0170 - lavender / L" suggests `CLS0170-LAVENDER-L`.
  A name without a code suggests nothing. The owner always confirms; a suggestion is never saved on its own.

### D-2. GST on each item

Shopify's tax figures and labels are ignored. The app works the GST out itself, per piece, using the GST rate rules
already in the app (the same ones invoices use):

- the price per piece **after its share of any discount**, **before tax**, up to and including ₹2,500: 5%;
- above ₹2,500: 18%.

Revenue is the taxable value (price minus GST, decision D1). Inside Kerala (state code 32) the tax is CGST plus SGST;
any other state, IGST (decision 37).

Note: the kurti rule in the demo database still compares ₹2,500 with the price *including* tax. The owner adds a new
rule (based on the price before tax) from a chosen date in the GST rates screen. The app does this already; no code
change.

### D-3. Order discounts

An order discount is shared across the order's items in proportion to their price, the way the app's own invoices
share a bill discount. Each item's price after its share decides its rate (D-2).

Example (order CLS1856): two items at ₹699 and a ₹139.80 discount: ₹69.90 each, ₹629.10 per piece, 5%.

### D-4. Sale date

The sale date is the shipping date, `Fulfilled at`, read as an Indian date (decision 39). The order date
(`Created at`) is also kept on each row, for sales trends. A new `order_date` column is added to the sales ledger.

### D-5. Only shipped items count

- An item counts as a sale only when Shopify shows it as shipped (`Lineitem fulfillment status` = fulfilled).
- Items not shipped are **skipped**: not an error, not saved. This covers orders not yet shipped, orders cancelled
  before shipping, and test orders such as the ₹1 order CLS1863.
- When a skipped item ships later, the next export picks it up. The duplicate check stops anything being counted
  twice.

### D-6. Returns after shipping (option B)

The Shopify export cannot say when a refund happened or which item was returned, so the owner records each return in
the app, against the imported order item:

- return date, quantity, reason (the existing credit-note reasons), and whether the piece can be sold again;
- the amount taken off is worked out from the item's own taxable value per piece, as credit notes do;
- it writes a minus row on the return date; the sale row is never changed (decision A);
- no stock change, because Shopify sales do not change stock in 1b (decision 36).

### D-7. Shipping charged to the customer

Clasicos never charges customers for shipping (Q4). No shipping line is built. If an order ever shows shipping above
₹0, it is held for review. If shipping is charged one day, it becomes its own line, apart from product sales, taxed at
the goods' rate; which rate applies on an order with mixed rates goes to the CA first.

## 3. Points for the owner to decide

### Q1. Shopify tax that is not 0.00

Decision 37 says: use Shopify's tax when it is given. The owner says Shopify always shows 0.00, and the labels seen are
wrong.

**Proposal:** always work the tax out (D-2). If an order ever shows tax above 0.00, import it but mark it for review,
so the owner can see the difference. This changes decision 37.

Your answer: Approved by the owner, 27 December 2026: always work the tax out; an order showing tax above 0.00 is imported and marked for review.

### Q2. Where the return screen lives, and what it is called

D-6 is new work that the build plan did not include for this increment.

**Proposal:** build it in this increment, as an owner-only endpoint `POST /sales-ledger/{row id}/returns`. The amount is
always worked out by the app, never typed. A return cannot be more than the quantity shipped minus earlier returns.

Your answer: Approved by the owner, 27 December 2026: built in this increment, as proposed.

### Q3. A shipped order with a refund but no return entered

**Proposal:** when an export shows `Refunded Amount` above 0 on a shipped order, and the owner has not entered a return
for it, the order's rows are marked "refund not entered", and the held-rows list shows them. Nothing is worked out
from the refund amount itself.

Your answer: Approved by the owner, 27 December 2026: as proposed.

### Q4. Does Clasicos charge customers for shipping?

All four orders seen show ₹0 shipping. This decides how much of D-7 is needed now.

- If **never**: build no shipping line now. If an order ever shows shipping above ₹0, it is held for review.
- If **sometimes**: shipping is a separate line taxed at the GST rate of the goods (composite supply). When an order's
  items have different rates (some 5%, some 18%), which rate applies is a CA question. Until the CA
  answers, such an order is held for review.

Your answer: Approved by the owner, 27 December 2026: Clasicos never charges for shipping. No shipping line is built; an order showing shipping above ₹0 is held for review.

### Q5. Partly shipped orders: the shipping date

The export has one `Fulfilled at` per order. When an order ships in two parts, it is not known whether that date is
the first shipment or the last. No sample shows it.

**Proposal:** use the order's `Fulfilled at` for every shipped item, and check it against a real partly shipped order
when one happens.

Your answer: Approved by the owner, 27 December 2026: as proposed.

### Q6. Item discounts and order discounts together

`Lineitem discount` was 0.00 on every item seen, so it is not known whether `Discount Amount` already includes item
discounts.

**Proposal:** an item's own discount comes off that item first. Only the rest of `Discount Amount` (order total minus
the item discounts) is shared across the items. If the item discounts add up to more than `Discount Amount`, the order
is a row error. Check against a real order with an item discount when one happens.

Your answer: Approved by the owner, 27 December 2026: as proposed.

### Q7. Checks that catch a misread file

**Proposal:** each order is checked before it is saved. If any check fails, every row of that order is a row error,
so a half-read order is never saved.

- currency is INR;
- the items' prices minus the discount equal `Subtotal`;
- the delivery country is India, and the delivery state is a known Indian state.

Your answer: Approved by the owner, 27 December 2026: as proposed.

## 4. Questions to add for the CA

- **CA question 1 (reword):** the owner has said the ₹2,500 limit is before tax. Ask the CA only about pieces priced
  between about ₹2,625 and ₹2,950 including tax. The app removes 5% to get the price before tax, which puts them above
  ₹2,500 (so 18%); removing 18% would put them below.
- **CA question 7 (correct):** the export shows the label "IGST 18%" with 0.00 tax, not "CGST 2.5% and SGST 2.5%".

## 5. How it fits together (for the reviewer)

- **Parser:** `app/modules/finance/parsers/shopify_orders.py`, registered for type `shopify_orders`, channel `shopify`.
- **Keep list:** only the columns the parser uses. Names, emails, phones, addresses, notes, payment references,
  device ids and the staff name are dropped before the file is stored (increment 2, P5).
- **Row key:** `SHOPIFY/<order name>/<item position in the order>`, for example `SHOPIFY/CLS1856/2`. The order name is
  kept exactly as Shopify writes it (decision 40).
- **Each saved row:** source `import`, channel `shopify`, no store location, flagged `no_invoice` (the Lambda match comes
  in Phase 1c), cost basis `unknown` until increment 4 sets the cost per SKU.
- **Delivery state:** Shopify's state code (KL, TN) is turned into the GST state code (32, 33). The city is kept.
- **Skipped rows:** the import framework gains a "skipped" result, counted in `rows_skipped` with the reason in the
  summary.
- **Migration `0008_held_rows.py`:** `shopify_line_map`, held rows, `order_date` on the sales ledger, and returns.
- **Endpoints, all owner only:** `GET /held-rows`, `POST /held-rows/{id}/map`, `GET /sales-ledger`, and the return
  endpoint (Q2).
- **Tests:** `tests/test_1b_shopify_orders.py` with a made-up export in the real layout: spec 11.1 item 4, re-import,
  a two-item order, an order discount, an unshipped order, a cancelled order, a held item and its mapping, a return,
  and the GST rate on each side of ₹2,500.

## 6. Not in this increment

- Stock changes for Shopify sales (Phase 4, decision 36).
- Matching Shopify orders to Lambda invoices (Phase 1c).
- Cost per SKU (increment 4).
- Web screens (their own plan, after the API is approved).
