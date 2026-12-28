# GST filings: design note

Approved by the owner, 28 December 2026 (G-1 to G-8, as suggested). Not part of the Phase 1b build plan; built as a
small separate piece while Increment 4 waits (G-8).

## 1. What it is

A place to keep the GST returns already filed, and what was paid with them. Owner only, under Money.

- **GST paid is not an expense.** The monthly payment settles GST collected less GST paid on purchases; revenue and
  purchase costs are already before GST. So filings sit outside Expenses and profit. Only a **late fee or interest** is
  a real cost, and it reaches Expenses on its own (G-4).
- Until this is built, the owner keeps the filed returns and challans in one folder per month.

## 2. Decisions

| # | Decision |
|---|---|
| G-1 | Returns are filed **monthly** (GSTR-1 and GSTR-3B). One entry per month. |
| G-2 | One entry per month, holding both returns. Each document is labelled GSTR-1, GSTR-3B, challan or other. |
| G-3 | Amounts: the total tax paid in cash, plus the late fee and interest (one figure). The CGST / SGST / IGST split is optional; when given, the three add up to the tax paid. |
| G-4 | A late fee saved on a filing also creates an expense in the "GST late fee and interest" category, dated the payment date. Changing the late fee changes that expense. |
| G-5 | Nothing is deleted. A wrong file is replaced with a reason; the old file is kept and shown as an earlier version. Every change to an entry is audited with a reason. Tax records are usually kept about 6 years (the CA confirms). |
| G-6 | Attached files (filed returns, supplier bills, expense bills) join the nightly copy to iCloud. They are stored locked with the data key, so the data key must also be kept off this Mac. |
| G-7 | Any past month can be entered (April 2026 onwards for this year). A month that has not started yet cannot. |
| G-8 | Built now, separately from Increment 4. The HLD and the build plan get a line about it. |

## 3. What each entry holds

| Field | Notes |
|---|---|
| Month | For example November 2026. One entry per month. |
| GSTR-1: filed on, ARN | Optional; the ARN is the acknowledgement number from the portal. |
| GSTR-3B: filed on, ARN | Optional. |
| Tax paid in cash | ₹, 0 or more. |
| Split: CGST, SGST, IGST | Optional; if given, they add up to the tax paid. |
| Paid on, challan number | The payment date and the CPIN or CIN. Paid on is needed when there is tax or a late fee. |
| Late fee and interest | ₹, 0 or more. Creates or updates the matching expense (G-4). |
| Notes | Optional. |

Dates cannot be before the month starts or after today.

A month shows as **Filed** (both returns have a filed date), **Partly filed** (one of them), or **Not recorded**.

## 4. Choices made while building (for the owner to confirm at review)

- **Late fee back to ₹0.** Expenses cannot be deleted, so once a late fee has become an expense it cannot be set back
  to ₹0 here. The screen says so; the owner corrects it in Expenses (by changing the amount) and asks if it must go.
- **The late-fee category is found by a fixed tag**, not by its name, so renaming "GST late fee and interest" does not
  break the link. If the category does not exist, it is created the first time a late fee is saved.
- **Changing an entry needs a reason** (G-5), the same as changing an older expense.

## 5. Screens

- **GST filings** (Money): the financial year's twelve months, April to March, each with its status, tax paid, late
  fee and number of documents. A year picker for earlier years.
- **One month**: the entry (record it, or change it with a reason), and its documents: add a file with its label,
  download, replace with a reason, and see earlier versions.

Same look, phone to desktop, rupees on screen, saving twice never saves twice, and every screen updates without a
reload.
