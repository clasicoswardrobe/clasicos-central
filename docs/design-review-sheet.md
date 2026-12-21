# Phase 2 design review sheet (spec 10.3)

Phase 2 is done when every screen below is signed off on every device.

App version (git commit): ____________  Review date: __________  Reviewer: ____________

## How to review

1. Open the app on each device: `http://<computer's address>:8080` (see "Try it on a phone" in the README).
2. Sign in as the owner (`owner`), then again as staff (`asha`). Staff must never see costs, margins, expenses, alerts, or the cancel and approve buttons.
3. For each screen, tick a device box when it looks right and works there. Write anything to change in Notes.
4. While you look, check that:
   - the words are clear and the buttons are easy to tap;
   - nothing is cut off or runs off the side of the screen;
   - figures are in ₹ and dates in Indian time.

Devices: **A** 360 px Android phone (Chrome) · **I** 390 px iPhone (Safari) · **T** 768 px tablet, upright and sideways · **D** 1280 px desktop · **W** 1920 px wide desktop

## Screens

| # | Screen | Where | A | I | T | D | W | Approved | Notes |
|---|---|---|:-:|:-:|:-:|:-:|:-:|:-:|---|
| 1 | Sign in | open the app signed out | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 2 | Home (owner) | Home | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 3 | Home (staff) | Home, as `asha` | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 4 | New invoice | the + button, or Invoices → New | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 5 | Invoice saved, share PDF | after saving an invoice | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 6 | Invoice list | Invoices | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 7 | Invoice detail: cancel, dispatch, COD | open an invoice | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 8 | Return (credit note) | invoice → Return items | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 9 | Customers list | Customers | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 10 | Customer detail | open a customer | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 11 | New customer | Customers → New | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 12 | Products list | Products | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 13 | Product detail and new variant | open a product | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 14 | New product | Products → New | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 15 | Variant detail and price history | open a variant | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 16 | Stock | Stock | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 17 | Stock movements | Stock → Movements | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 18 | Mark damaged | variant → Mark damaged | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 19 | Counts list | Counts | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 20 | Count entry and submit | open a count | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 21 | Write-offs list and request | Write-offs | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 22 | Write-off detail and approve | open a write-off | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 23 | Purchases list | Purchases | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 24 | New purchase or receive stock | Purchases → New | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 25 | Purchase detail and reverse | open a purchase | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 26 | Suppliers | Suppliers | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 27 | Expenses list | Expenses | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 28 | Expense entry and bill upload | Expenses → New | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 29 | Alerts | Alerts | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 30 | Categories and fields | Settings → Categories | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 31 | Locations and GSTIN | Settings → Locations | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 32 | Users | Settings → Users | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 33 | Expense categories | Settings → Expense categories | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 34 | This device (default location) | Settings → This device | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 35 | Profile and sign out | Profile | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 36 | Change password | Profile → Change password | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 37 | My day (staff) | My day | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| 38 | Messages: offline, clock wrong, update ready | turn on flight mode on a phone | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |

## Decide at the review

- **Brand colours and logo.** The colours and icon are neutral placeholders until you choose them.
- **Side-by-side layouts.** The spec's layout table (section 9) shows some list and detail screens side by side on a tablet or desktop: customers, catalogue and expenses. In this build they open as separate pages on every device. Say which ones you want side by side.
- **Staff receiving stock.** Recording a purchase is owner-only in the API, so staff don't see "Receive stock". Say whether staff should be able to receive deliveries.

## Business checks (spec 10.4)

| Check | Result | Time taken | Done by | Date |
|---|---|---|---|---|
| Staff make a three-item invoice with real products from a phone in under 60 seconds | ☐ Pass ☐ Fail | | | |
| The owner sees the day's sales, alerts and COD status on Home without opening another screen | ☐ Pass ☐ Fail | | | |

## Sign-off

All screens approved on all devices: ☐ Yes

Owner signature: ____________________  Date: __________
