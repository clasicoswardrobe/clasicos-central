# Phase 1b screens, batch 1: design note

Clasicos Central. Approved by the owner, 28 December 2026 (W-1 to W-7, with option A for W-3 and W-6).

Batch 1 is the six screens for what Increments 1 to 3 built (HLD, "Phase 1b screens"; build plan, working rule 5).
The spec's section 13 is not available, so this note is based on the HLD, the build plan, the APIs as built, and the
existing Phase 2 screens. Every question in section 3 is answered: the owner accepted each suggestion.

## 1. Rules for every screen

- **Owner only.** Staff never see these screens or their menu items (the APIs already refuse staff).
- **Same look as the rest of the app.** Built from the existing design system: the same lists, filters, dialogs,
  buttons, upload box and messages as the products import, invoices and returns screens. No new colours or styles.
- **Every screen works on every device.** The "main device" column is the one the layout is designed for first; on
  the others the same screen still works, as lists become cards on a phone.
- **Amounts are shown in rupees** (₹1,234.50), with GST worked out by the system. Nothing on these screens asks the
  owner to type an amount.
- **Saving twice never saves twice.** Each save sends a one-time key, as invoices already do, so a double tap or a
  dropped connection cannot import a file twice or enter a return twice.
- **Everything updates at once.** Matching a held item, entering a return or undoing an import updates the menu
  counts, the lists and the sales ledger straight away, without reloading the page.
- **Built and checked** with screen tests for each screen, the existing test suite, and a look on phone, tablet and
  desktop sizes before review.

## 2. The six screens

### S-1. GST rate rules (built first)

Where: Catalogue, next to Categories. Main device: desktop.

- A list of rules: what each covers (a category, or an HSN code), the rate (for example "5% up to ₹2,500, 18%
  above"), what the ₹2,500 is measured on ("price before tax" or "price including tax"), whether it is measured after
  discount, and the date it starts. Rules no longer in force are shown greyed out under the one that replaced them.
- **Add a rule**: pick the category or type an HSN code; a flat rate, or two rates with the price limit; what the
  limit is measured on; after discount or not; the start date; a note.
- A rule is never edited. To change a rate, the owner adds a new rule from a new date, and the old rule stays for the
  sales before that date. This is how the system keeps old invoices correct.
- A rule cannot start on a date when invoices were already issued; the screen says so and suggests today.
- A rule added by mistake can be removed only if no invoice has used it. The screen shows a Remove button only then.
- **Check a price**: pick a product and type a price, and the screen shows the rate it would get today. Useful for
  checking a rule with the CA.

### S-2. Shopify orders import

Where: Money, "Shopify imports". Main device: desktop.

- **Upload**: drop or choose the orders export from Shopify. The file is checked but nothing is saved yet.
- **Preview**: the counts in plain words, for example:
  - 12 items ready to add to sales
  - 3 items waiting for a product match (they go to Held items)
  - 2 items not shipped yet (they come in with a later export)
  - 5 items already imported
  - 1 item with a problem, with the list of problems and the row in the file each one is on
  - the shipping dates the file covers
- **Confirm** adds the ready items. If there are problems, the owner must tick "add the rest and leave these out"
  first. **Discard** throws the preview away.
- **Past imports**: each import with its date, who did it, the dates it covered and its counts. Opening one shows its
  counts and its problem list.
- **Undo an import**: asks for a reason and warns what will be removed. It is refused, with the reason shown, once a
  return has been entered against one of its sales.

### S-3. Held items

Where: Money, "Held items", with the number waiting shown on the menu item. Main device: desktop and tablet.

- A list of Shopify items waiting: the item name as Shopify wrote it, the order, the shipping date, the price and
  quantity, and why it is waiting ("no product matched", "SKU not in the catalogue", or "order has a shipping
  charge").
- Where the name has a product code, the suggested product is shown with a **Match** button.
- Otherwise, **Find product** opens a search by name or SKU, the same search used on invoices.
- Matching shows how many waiting items have the same name ("this will add 4 items to sales") before saving.
- Items held for a shipping charge look different: no Match button, and a short line saying why and what to do (see
  question W-6), so they do not sit in the waiting count forever.
- A "Done" tab shows items already matched, with the product they were matched to.

### S-4. Refund reminders

Where: Money, "Refund reminders", with the number waiting shown on the menu item. Main device: desktop and phone.

- Shopify sales whose order now shows a refund, with no return entered yet: the order, the item, the shipping date,
  the quantity, and the amount.
- Each has an **Enter return** button that opens S-5 for that sale. The reminder goes away once the return is saved.

### S-5. Shopify return

Where: a dialog, opened from a Shopify sale in the sales ledger (S-6) or from a refund reminder (S-4). Main device:
desktop and phone.

- Shows the sale: order, item, shipping date, quantity sold and quantity already returned.
- Asks for the return date (today by default), the quantity, the reason (the same list as store returns) and "can be
  sold again".
- Shows the amount being reversed before saving (see question W-3).
- A store sale opened here says "store sales are returned from the invoice, with a credit note" and links to the
  invoice.

### S-6. Sales ledger

Where: Money, "Sales ledger". Main device: desktop.

- Every sale and return row from every channel, newest first: date, channel, where it came from (invoice, credit
  note, Shopify import, Shopify return), order or invoice number, product and SKU, quantity, amount before tax, and
  any review marks (for example "no invoice" or "Shopify showed tax").
- Filters: channel, where it came from, dates, product, review mark, and a single import.
- Opening a row shows all its details, links to its invoice or import, and its returns. Shopify sales have the
  **Enter return** button (S-5).
- Cost and profit columns are not shown yet; they come with Increment 4 and the profit screens in batch 2.

## 3. Questions for the owner

### W-1. Where the screens go in the menu

Suggestion: the four Shopify and sales screens go in the Money group with Expenses (Sales ledger, Shopify imports,
Held items, Refund reminders), and GST rate rules goes in Catalogue next to Categories, because the rules are set per
category. On a phone they are under "More", like Expenses.

### W-2. A count on the menu for waiting work

Suggestion: Held items and Refund reminders show how many are waiting next to their menu item, so the owner sees work
without opening the screen. Nothing is added to Home in this batch; Home's figures are planned for batch 2.

### W-3. Showing the return amount before saving

The system works out the return amount itself. To show it before the owner saves, there are two ways:

- **A. (suggested)** A small addition to the system that answers "what would this return be?" without saving it.
  The screen shows exactly the figure that will be saved.
- **B.** The screen works it out by itself with the same rule. No change to the system, but the figure shown could
  in rare cases differ by a paisa from the one saved.

### W-4. Fixing a wrong product match

Today a saved match cannot be changed. Undoing the import does not fix it either: undo removes that import's sales
and held items, but the saved match stays, so importing the file again applies the wrong match again. Suggestion:
leave a "change match" screen out of batch 1, but make it easy to add later through W-7. Until then, a wrong match is
fixed by asking for it to be corrected in the system directly.

### W-5. Downloading the sales ledger

Suggestion: no download button in batch 1. Downloads (CSV and PDF) come with the reports in batch 2, so every report
downloads the same way.

### W-6. Items held for a shipping charge

Today they can never leave the held list: fixing the order in Shopify and importing again does not help, because
the system already knows the item and counts it as already imported. Undoing the whole import is the only way out.
Three ways to fix this:

- **A. (suggested)** A **Check again** button. The owner fixes the order in Shopify, imports the new export, and
  the held item is checked against the new file: if the shipping charge is now ₹0, it goes on to matching as usual.
  This needs a small change to the import: a held item in a new file is checked again rather than counted as
  already imported.
- **B.** An **Add without shipping** button: the item goes into sales without the shipping charge, marked for review.
  The shipping is left out of the books.
- **C.** A **Dismiss** button: the item never goes into sales, with a reason. Only right if the order was not a real
  sale.

### W-7. Keep the Shopify item name on every Shopify sale

Today the item name is kept only for items that were held first. An item matched straight away at import keeps only
its SKU. Suggestion: keep the Shopify item name on every Shopify sale row (a small change to the system). It shows in
the sales ledger, and a future "change match" tool can then find every row that came from a name.

## 4. Not in batch 1

- Cost, margin and profit figures: Increment 4 and batch 2.
- Razorpay, ads, shared costs, till, sales history, alerts and Home figures: batch 2.
- Changing the products import screen: it stays as it is.
