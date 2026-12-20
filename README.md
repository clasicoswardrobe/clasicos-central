# Clasicos Central: Phase 1a API

This is the Phase 1a core of the business platform, built to `phase-1a-api-spec.md`. It covers the catalogue, purchases with FIFO batches, the stock ledger, GST invoices with gap-free numbers, cancellations, COD, credit notes, counts, write-offs, expenses, owner alerts, the one-time Shopify import, CA exports and backups.

It is built with Python 3.13, FastAPI, SQLAlchemy Core with psycopg 3, PostgreSQL 16 and Alembic.

## Run it

```sh
docker compose up -d db                 # Postgres on 127.0.0.1:5442 (creates clasicos and clasicos_test)
cp .env.example .env                    # then fill DATA_KEY, HASH_KEY, BACKUP_KEY, OWNER_PASSWORD, BUSINESS_NAME/ADDRESS
uv sync
uv run alembic upgrade head
uv run python -m app.seed               # GODOWN, STORE-1, DAMAGED, the owner, kurti and gadget categories, INV/CN series
# then, signed in as the owner: enter the GSTIN on the selling locations and add the GST rate rules (see below)
uv run uvicorn app.main:app --reload    # API docs at http://127.0.0.1:8000/api/v1/docs
uv run python -m app.jobs worker        # scheduled jobs (separate process)
```

The owner signs in with `OWNER_USERNAME` and `OWNER_PASSWORD`, and must change the password at first sign-in.

Run a single job with `uv run python -m app.jobs balance_check`. The jobs are `cost_check`, `session_cleanup`, `ensure_series`, `backup` and `backup_verify`.

## Try it in Docker with demo data (Postman)

```sh
docker compose up -d --build api                         # API on http://localhost:8000, using the clasicos_demo database
docker compose exec -T api python -m app.demo_data       # load dummy data (runs once; skips if already loaded)
docker compose --profile worker up -d worker             # optional: scheduled jobs
```

- Base URL: `http://localhost:8000/api/v1`. Swagger: `http://localhost:8000/api/v1/docs`. OpenAPI: `http://localhost:8000/api/v1/openapi.json`.
- Postman: import `postman/Clasicos-Central.postman_collection.json`, then run **Auth > Login as owner** first. The login saves the token, and the list and create requests save the IDs that later requests use. Run the **Staff view** folder last, because it switches to a staff token and then logs out. The whole collection also runs headless: `npx newman run postman/Clasicos-Central.postman_collection.json`.
- Demo logins: `owner` / `demo-owner-2026`; staff `asha` and `vinod` / `demo-staff-2026`.
- The demo data covers:
  - **Catalogue:** the 29-variant Shopify export with generated SKUs and opening cost at 45% of price, a gadget and a silk kurti (to show the ₹2,500 GST rate rule).
  - **Records:** 2 suppliers and purchases, 3 made-up customers (phones 9000000001 to 9000000003), and 6 invoices: one COD order to Karnataka with IGST, one cancelled, and one with a credit note.
  - **Stock and money:** a damaged piece, a pending write-off, an open count, and expenses.
- The demo GSTIN (`32AABCD1234E1Z5`) and the GST rate rules are placeholders. Replace them before any real use.
- `app.demo_data` refuses to run unless the database name ends in `_demo`.
- To start over:
  ```sh
  docker compose stop api
  docker compose exec -T db psql -U clasicos -d postgres -c "DROP DATABASE clasicos_demo" -c "CREATE DATABASE clasicos_demo OWNER clasicos"
  docker compose up -d api && docker compose exec -T api python -m app.demo_data
  ```

## Tests

```sh
uv run pytest        # uses clasicos_test; the backup test needs the docker compose db service
```

There is one test group for each item in spec §12.1, and each group lives in one of these files:

- `test_ledger_fifo.py`: the ledger under a random sequence of operations, FIFO costing, the append-only trigger, and landed cost.
- `test_invoices.py`: insufficient stock, numbering (50 parallel creates; a failure leaves no gap), the last-piece race, tax and discounts.
- `test_lifecycle.py`: cancellation, credit notes and COD.
- `test_counts_writeoffs.py`: counts, write-offs and damaged stock.
- `test_alerts.py`: alerts.
- `test_roles.py`: every route swept for owner, staff and no login, and a recursive scan of staff responses for cost fields.
- `test_idempotency_customers_auth.py`: idempotency, encrypted customer data, card and Aadhaar refusal, and login.
- `test_gst_rates_gstin.py`: threshold rates, rate versions, and the GSTIN kept on the location and stored on each invoice.
- `test_import.py`: the Shopify import, including a run on the real export in `tests/fixtures/shopify_products_export.csv`.
- `test_backups.py`: an encrypted dump, then a restore into a scratch database with row counts compared.

## Conventions

- Money is integer paise in fields ending `_paise`.
- Quantities are decimal strings with 3 decimal places (`"2.500"`).
- Dates and times are in IST.
- Errors use the envelope in §9.2.
- Every `POST` that creates an invoice, purchase, expense, count submit or credit note needs an `Idempotency-Key` header. A repeat returns the original body with status 200 and the header `Idempotent-Replayed: true`.
- Staff responses are filtered on the server, in `app/core/serialize.py`. All stock writes go through `app/modules/stock/ledger.py`.

## Shopify import

The import is a one-time step, owner only. By default it runs as a dry run, which writes nothing until you commit. With `dry_run=false` it commits straight away, unless rows fail.

```sh
curl -X POST $API/imports/shopify-products -H "Authorization: Bearer $TOKEN" \
  -F file=@products_export.csv -F images=@photos.zip \
  -F default_category=kurti -F generate_skus=true
# Read the report:            GET  $API/imports/{job_id}
# Then write it to the system: POST $API/imports/{job_id}/commit   (body {"accept_failed_rows": true} to skip failed rows)
```

The form fields are:

- `file`: the CSV exported from Shopify. Required.
- `images`: a zip of product photos, matched by the file name in `Image Src` or named after the handle or a SKU. Optional.
- `default_category`: the category for every product. Use `type_map` instead to map Shopify Types to categories, for example `{"Casual": "kurti"}`. All products in the current store have Type "Casual".
- `generate_skus`: our Shopify export has no SKUs. With `true`, the importer builds each SKU from the product code in the title and the option values in Shopify's order, for example `CLS0186-PINK-M` or `CLS0193-M-LAVENDER`. If another product already has the code, it gets a suffix, such as `CLS0192-B-S`, and the dry run warns about it. Without this field, rows with no SKU fail, as the spec says.
- `dry_run`: defaults to `true`.

Generated SKUs are flagged on the variant (`attributes._shopify.sku_generated`) and listed under `generated_skus` in the import report. Each product keeps its code (`attributes.shopify.sku_code`), so importing the same file again creates nothing: every row is reported as skipped. A later file with new sizes of an imported product gets matching SKUs.

The importer reads these columns into the system:

| Shopify column | Goes to |
|---|---|
| `Variant Inventory Qty` | opening stock at GODOWN |
| `Cost per item` | opening batch cost. When it is empty, the cost is 0 and an "enter the cost" alert is raised. Enter costs later with `POST /stock/opening-costs`. |
| Fabric and Neckline product fields (metafields) | the kurti fields `fabric` and `neck` |
| Sleeve length type product field | the `sleeve_length` axis, when that is not a Shopify option |
| Vendor, Tags, Published, Status, Product Category, other metafields | kept as text in `attributes.shopify` |

The `Option… Linked To` columns, and any other columns, are ignored.

## GST rates and the GSTIN

### Rates: a versioned rule table

GST rates live in `gst_rate_rules`, not in code or config. A rule covers either a category or an HSN prefix: 2, 4, 6 or 8 digits, so `62` covers all of chapter 62 and `6204` is narrower. A rule gives one of two things:

- **a flat rate**, in `rate_below`;
- **a threshold rate**: `rate_below` when the value of one piece is at or below `threshold_paise`, otherwise `rate_above`.

For example, apparel at 5% up to ₹2,500 a piece and 18% above:

```sh
curl -X POST $API/gst-rates -H "Authorization: Bearer $TOKEN" -H 'content-type: application/json' -d '{
  "category_id": "<kurti id>", "threshold_paise": 250000, "rate_below": "5", "rate_above": "18",
  "threshold_basis": "<CA to confirm>", "threshold_after_discount": <CA to confirm>,
  "effective_from": "2026-12-20", "notes": "Confirmed by CA on …"}'
```

- **Versions.** Rules are never edited, and a database trigger refuses updates. To change a rate, add a new rule with a later `effective_from`.
  - A rule can start in the past only if no invoice has been issued since that date.
  - A rule that no invoice has used can be deleted, for example one entered by mistake.
  - `GET /gst-rates?as_of=YYYY-MM-DD` shows the rules in force on a date.
- **Which rule applies.** Only rules in force on the invoice date count. The longest matching HSN prefix wins. If no HSN rule matches, the category's rule applies. If there is no rule at all, the product's own `gst_rate` is used.
- **Old invoices never change.** Each invoice line stores the rate it was charged (`gst_rate`), the rule it came from (`gst_rate_rule_id`) and the per-piece value that was compared with the threshold (`rate_test_value_paise`). Credit notes use the rate on the original line.
- **Preview.** `GET /gst-rates/resolve?variant_id=…&unit_price_paise=…&discount_per_unit_paise=…` shows the rate a line would get, for checking rules with the CA.

**The CA must answer two questions.** The answers are stored on each threshold rule, and a threshold rule cannot be saved without them:

| Field | Question | Values |
|---|---|---|
| `threshold_basis` | Is ₹2,500 compared with the price including GST, or with the value before GST? | `price_incl_gst` or `taxable_value` |
| `threshold_after_discount` | Is the test on the price after line and invoice discounts? | `true` or `false` |

The test is always on one piece: the line value divided by the quantity. "At or below" means a piece at exactly ₹2,500 gets the lower rate.

With `taxable_value`, our prices include GST, so the value before GST depends on which rate applies. The build works it out at the lower rate. The effect is that a price between about ₹2,625 and ₹2,950 including GST is charged at 18%, even though at 18% its value before GST would be under ₹2,500. **Ask the CA to confirm this as well.**

### The GSTIN: data on the location

- **Where it lives.** The GSTIN is the `gstin` field of the store or godown location. The owner enters it with `PATCH /locations/{id}`. It is not in code or `.env`, and the seed leaves it empty.
- **Checks.** The GSTIN must match the location's state code. Only store and godown locations can have one.
- **Audit.** Every change writes an audit event with the old and new values: `location.gstin_changed`, or `location.updated` for other fields.
- **No invoices without it.** Invoicing at a location with no GSTIN is refused.
- **On every invoice.** The GSTIN is stored on each invoice when it is issued (`invoices.seller_gstin`). The invoice and credit note PDFs and the CA export print that stored number, so a later change never alters an issued invoice.
- **Registration certificate.** Upload it with `POST /locations/{id}/gst-certificate`: a PDF or image, stored encrypted in attachments. The upload is audited with the file's hash. Changing the GSTIN removes the link to the old certificate, so the number and the document always match. Upload the new certificate after changing the number.

## Decisions and additions to the spec

Section 14 decisions were taken as proposed. Where the spec left a choice open, this build does the following:

| Topic | What the build does |
|---|---|
| Multi-batch sales | A sale line can take stock from several batches. The new table `invoice_line_batches` records each part, so cancellations and returns restore exactly the batches used. `invoice_lines.batch_id` holds the first batch. |
| Line prices | `invoice_lines.unit_price_paise` is the GST-inclusive unit price **before** discounts. The discounts are stored separately, in `line_discount_paise` and `invoice_discount_share_paise`. `line_total_paise` is the amount charged. |
| After-sale discount | A credit note line with `discount_paise` and no `qty`, of kind `discount`. It moves no stock. |
| Fabric | Categories have `qty_unit` (`piece` or `metre`). Only `metre` allows fractional quantities. |
| Seen alerts | A seen low-stock or out-of-stock alert stays seen, and is not raised again until stock recovers; then it clears. A seen system alert is finished, so the next finding opens a new one. |
| Cancel after a return | Refused. Issue a credit note for the rest instead. |
| Staff invoice list | Shows the staff member's own invoices by default. `?scope=all` shows all, without cost fields. |
| Seeded categories | No HSN or GST default, because the CA confirms rates (§14.2). Rates come from the GST rate rules above. A product's own `gst_rate` is used only when no rule matches. |
| Store before its GSTIN | A store location can exist without a GSTIN; it cannot invoice until the GSTIN is entered. The spec's "store needs a GSTIN" constraint was replaced by this rule (migration 0002). |
| Extra endpoints | `POST /stock/adjustments` (a correction as a new movement), `POST /stock/opening-costs` (enter the cost of imported opening stock), `POST /users/{id}/revoke-sessions`, `GET /attachments/{id}`, `GET /counts`, `GET /categories/{id}`. |
| Purchase reversal | Recorded as `adjustment` movements with reason "Purchase reversal: …". Refused if any of the batch has been sold. |
| Missing SKUs | Generated from the product code when the owner asks (`generate_skus`). See the Shopify import section above. |
| Supporting tables | `login_failures` (lockout without revealing usernames), `idempotency_keys`, `backup_runs`. |

Before go-live, still open:

- Shopify export headers (§14.10): checked against the real export, which matches the importer. Before importing for real:
  - Decide the option order in Shopify (Size before Color, or the other way round), because it sets the SKUs.
  - Fill in `Cost per item`, or enter costs after the import.
  - Add a sleeve length for products that have none (CLS0191).
- Get the CA's answers for the rate rules (`threshold_basis`, `threshold_after_discount`, and how values between ₹2,625 and ₹2,950 are charged) and add the rules.
- Enter the GSTIN on STORE-1 and GODOWN, and upload the registration certificate.
- Write the breach response plan (§10.7).
- Set up the off-site copy of `BACKUP_DIR`.

The migration `0001` is frozen SQL (`migrations/versions/0001_initial.sql`). `0002` adds the GST rate rules, `invoices.seller_gstin` and the certificate link. Put future schema changes in new Alembic revisions.
