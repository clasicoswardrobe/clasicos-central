# Phase 1b: decisions in force

Clasicos Central. Copied from the decisions table in `phase-1b-build-plan.md` (updated 26 December 2026), for the team.
If this copy and the plan differ, the plan is right and this file is out of date.

| # | Decision |
|---|---|
| D1 | Revenue is net of GST (taxable value) everywhere. |
| D2 | A channel fee goes to a product only by order reference. Untagged fees stay at channel level, so product profits add up to more than channel profit, and the report says so. |
| D3 | Cost of imported rows: owner picks per SKU (latest batch, weighted average, or entered). With no basis, a row is revenue only and is counted as "without cost". |
| D4 | TCS and TDS are separate lines, not a cost. |
| D5 | Shared costs are split by fixed % per channel only (versioned). No sales-share basis. |
| D6 | Suggested settlement match needs the exact amount and a date within ±3 days of payout (configurable). The owner confirms every match. |
| D7 | Only Shopify and Razorpay in 1b. No generic marketplace import. |
| D8 | Pre-system store daily totals allowed as source history, with no product detail. GST-inclusive, entered with a GST rate, taxable value backed out with `back_out_taxable`. |
| D9/10 | Importers built to the spec section 6 headers now; fixed when real files arrive. |
| D11 | `expenses.payment_type` added, nullable. Only cash expenses paid at a store reduce that store's expected cash. |
| D12 | Till is owner only. |
| D13 | Import files kept encrypted (existing `storage.save`), retention 6 years by default. |
| D14 | Loss-making product: product profit for the month after ad spend below 0 (basis to be confirmed, see open items). |
| A | Cancelling an invoice writes reversing negative ledger rows on the cancel date. The ledger is append-only. |
| B | A credit-note discount line writes a ledger row with qty 0, negative revenue, cogs 0, return_flag false. |
| C | Migration backfills ledger rows for every existing invoice, credit note and cancellation. |
| D | Damaged (non-resellable) return: revenue negative, cogs not added back, returns_cost is the batch cost (a loss on the return date). A later write-off of that piece is not counted again. |
| E | Return spike: monthly returned qty ÷ sold qty above 20%, with at least 5 sold (both settings). |
| G | Shopify orders: every order imported once from the CSV, invoiced only by the Lambda (no system invoice in 1b). Revenue from the CSV in 1b; the Lambda match comes in 1c. Refunds and cancels become return rows. Stock does not change (decision 36). COGS from the per-SKU basis (D3). |
| H | Approved write-offs at cost appear as a separate "stock losses" line under combined profit, not in product or channel profit. |
| I | Ad spend split by sales share over the ISO week (Mon to Sun). A week with spend and no sales stays as a Shopify channel cost, shown as "unallocated ad spend" (decision 25). |
| J | Shared expense with no fixed-% rule accepted and shown as "unallocated shared cost" under combined profit. |
| K | Till adjustment (±₹X, with reason) changes the next open day's expected cash. A closed day never changes (decision 23). |
| L | Pre-system daily totals split by GST rate per store per day. |
| 27 | Old Lambda invoices: fields extracted outside this repo; this repo only imports the CSV (1c). |
| 28 | Damage entries: group records (DMG number, SKU, batch, qty, reason, date). Reason list fixed. Write-off only against an entry on the Damaged list. |
| 29 | Shopify headers: build with spec names; if the real file differs, stop and ask. |
| 30 | Average cost basis: weighted average by quantity. |
| 31 | Imported sale with no cost is accepted, shown as "without cost", never blocked. |
| 33 | Apparel GST rate follows the price charged per piece after discount: up to ₹2,500, 5%; above, 18% (CA points open; 1c). |
| 35 | COD: Shopify takes none. Physical store cash sales and some WhatsApp orders are COD. Marketplace COD comes from settlements (Phase 4/5). |
| 36 | Shopify sales do not reduce stock in 1b. |
| 37 | Tax on Shopify rows: use Shopify's tax if given; if 0.00, calculate from the GST-inclusive price using decision 33's rate. Split CGST/SGST inside Kerala (state code 32), IGST outside. |
| 38 | Blank Shopify SKU: `shopify_line_map` links each line name to one variant; owner maps each new name once. SKU used first where present. |
| 39 | Dates: IST business dates; full timestamp kept for audit. |
| 40 | Order name matching key is exactly as Shopify writes it (for example CLS1900). |
| 41 | Meta export needs a day breakdown and campaign id (open; Increment 8 waits). |
| 42 | Razorpay: combined payments and settlements file. Settlement = sum of its payments' credits; fee is inclusive of GST. Two fee points open for the CA. |
| 43 | Bank statements deferred. Settlements can import but stay "unmatched" until bank data exists. |
