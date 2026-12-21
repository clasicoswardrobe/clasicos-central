# Phase 1a acceptance sheet (spec 12.2)

## 1. Stock and cost: five products

Count date: ________  Location: ________  Counted by: ________

For each product, get the system figures from `GET /api/v1/stock?location_id=…` and the purchase bills. Average cost is `stock_value_paise ÷ qty_on_hand`.

| # | SKU | System qty | Counted qty | Match? | System avg cost (₹) | Cost from bills (₹) | Match? |
|---|-----|-----------:|------------:|:------:|-----------------:|---------------------:|:------:|
| 1 | | | | | | | |
| 2 | | | | | | | |
| 3 | | | | | | | |
| 4 | | | | | | | |
| 5 | | | | | | | |

## 2. Every sale has an invoice: one week of trial

| Day | Store till count | Online orders | Invoices issued (`GET /invoices?from=&to=`) | Match? |
|-----|-----------------:|--------------:|--------------------------------------------:|:------:|
| | | | | |

Owner signature: ____________________  Date: __________
