# Phase 1b increment 2: import framework, design note

Clasicos Central. Approved by the owner, 27 December 2026 (all points P1 to P13).

The build plan scopes this increment to spec sections 4.2, 6.1, 8.2 and 5.14, but the spec (`phase-1b-api-spec.md`) is not
available. This note sets out what the plan already settles, and proposes an answer to each open point. Nothing here is
built until the owner answers every point in section 3. Each answer can be "yes", or "no, do X".

Sources used: `phase-1b-build-plan.md` (the plan), `Unified business platform high-level design.md` (the design),
`ca_questions.md`, and the existing code.

## 1. Before this increment starts

- Increment 1 is merged into `develop`. Migration 0007 follows 0006, and 0006 exists only on the Increment 1 branch.
- Branch: `feature/1b-02-import-framework`, cut from `develop` after that merge.

## 2. Already settled by the plan (no decision needed)

- Migration `0007_import_jobs_1b.py` adds to `import_jobs`: `channel`, `period_start`, `period_end`, `rows_duplicate`,
  `rows_held`, `summary`, `chunks_committed`. It adds `cancelled` to the status list.
- New `app/modules/finance/importing.py`: CSV reading, a parser registry by type, dry run, commit in chunks of 1,000 rows
  (one transaction each), an error report, cancel, and removal of personal-data columns (how: P5).
- Dates: DD/MM/YYYY or YYYY-MM-DD. A date-time with an offset is read as an IST business date (decision 39).
- Files up to 50 MB, kept encrypted with `storage.save` (decision 13). New settings: `import_max_bytes`,
  `import_retention_years = 6`.
- Endpoints, all owner only (staff get 403): `POST /imports`, `GET /imports`, `GET /imports/{id}`,
  `GET /imports/{id}/errors`, `POST /imports/{id}/commit`, `POST /imports/{id}/cancel`. `GET /imports/{id}` and
  `POST /imports/{id}/commit` choose the handler by job type.
- The Shopify products import keeps its current path (`POST /imports/shopify-products`). The web app's catalogue import
  screen uses it and must keep working unchanged.
- Tests in `tests/test_1b_imports.py`: idempotency (spec 11.1 item 3) with a dummy parser, chunk rollback, cancel,
  personal data (item 14).
- No real parser is built in this increment. Shopify orders come in Increment 3.

## 3. Points for the owner to decide

### P1. Which import types are allowed

The plan says the type list is widened, but not to what. Today it holds only `shopify_products`.

**Proposal:** add the five 1b types now, so later increments do not each change the list:
`shopify_orders` (increment 3), `razorpay` (7), `meta_ads` (8), `daily_totals` (12), `sales_history` (13).
The dummy test parser is not added to the list. Tests swap it in for one of these types while they run, so no test
type exists in the real database.

Your answer: Approved by the owner, 27 December 2026: add all five 1b types now; the test parser is swapped in only during tests.

### P2. A chunk fails partway through a commit

Example: a file of 5,000 rows commits in five chunks. Chunk 3 fails (say, the database refuses a row).

**Proposal:**
- Chunks 1 and 2 stay committed. Chunk 3 rolls back completely. The job is marked `failed`, with
  `chunks_committed = 2` and the reason in the error report.
- The owner then picks one of two actions:
  - **commit again**, which carries on from chunk 3 (chunks 1 and 2 are not written twice); or
  - **cancel**, which removes what chunks 1 and 2 wrote (see P4).
- No new status is added beyond `cancelled`.

Your answer: Approved by the owner, 27 December 2026: continue or undo, as proposed.

### P3. Importing the same data twice (spec 11.1 item 3)

**Proposal:** three separate guards.
1. **Retried request:** `POST /imports` and `POST /imports/{id}/commit` need an `Idempotency-Key`, as invoices do
   already. A retry after a dropped connection returns the first answer and does nothing new.
2. **Same file again:** a file that matches a completed, not cancelled, import of the same type, by its SHA-256 hash, is
   refused at upload. The message names the earlier import. A cancelled import does not block a new upload.
3. **Same rows in a different file:** each parser gives every row a unique key, such as order name plus line. A row whose
   key already exists is counted as a duplicate (`rows_duplicate`), not as an error, and is not written again.

For guard 2, the alternative is to accept the file with a warning, since guard 3 already stops double rows.

Your answer: Approved by the owner, 27 December 2026: a file already imported is refused (not accepted with a warning).

### P4. What cancelling an import does

Decision A makes the ledger append-only, but it is written for invoice cancellations. Rows from imports are not
covered by the trigger, and the plan says "cancel through a compensating job".

**Proposal:**
- Cancel **removes** the rows the import wrote, found by its `import_job_id`, in chunks. It does not write reversing rows.
  Reversing rows would leave the original row keys in place, so re-importing a corrected file would treat every row as a
  duplicate (P3, guard 3).
- The job keeps its record: status `cancelled`, plus a reason, who cancelled it, when, and how many rows were removed,
  with totals. The cancel is also written to the audit log.
- "Compensating job" is read as: the cancel is its own recorded, chunked operation on the job. If the spec meant a
  separate `import_jobs` row, say so.
- A later increment can block cancelling once another record depends on the rows, for example a settlement match. No such
  link exists yet.

Your answer: Approved by the owner, 27 December 2026: undo removes the import's rows, as proposed.

### P5. Personal data in stored files (spec 11.1 item 14)

Decision 13 keeps import files for 6 years. The plan and the design say names, phones, emails and addresses are not
kept for imported orders. The design's data minimisation rule (DPDP Act) applies.

**Proposal:**
- The personal-data columns are removed **before the file is stored**. The stored file is a cleaned copy. The SHA-256 of
  the original file is kept, for P3 guard 2.
- Those columns never reach the database, the error report or the logs.
- Each parser declares a **keep list**: the exact columns it uses. Every other column is dropped. This is safer than a
  drop list, because a new personal column added by a channel is dropped without anyone having to notice it. Matching on
  words such as "name" cannot work: in a Shopify export, `Name` is the order number (CLS1900) and `Lineitem name` is the
  product, and both are needed, while `Billing Name` is a person.
- City and state are on the keep lists where a parser has them, because the location reports need them.
- The plan's "personal-data drop list" becomes this keep list. If the spec requires a drop list, say so.
- The exact Shopify columns are fixed in Increment 3, against the real export (decision 29).

The alternative is to store the original file unchanged as evidence, and drop the columns only from what is saved in
the database.

Your answer: Approved by the owner, 27 December 2026: personal data is removed before the file is stored.

### P6. Deleting files after 6 years

**Proposal:** this increment adds the `import_retention_years` setting and records a delete-after date on each import
file. The job that deletes expired files is built later, with the archive work. The design calls retention low priority,
and the archive is in Phase 6. Nothing reaches 6 years before 2032.

Your answer: Approved by the owner, 27 December 2026: setting and delete-after date only; the delete job comes later.

### P7. The `import_mappings` table

The plan creates this table but does not say what it holds, and neither does the design. One possible use is a saved
column mapping: the file's column name to the spec name, for when a channel renames a column. That is a guess.

**Proposal:** leave `import_mappings` out of this increment. Add it in the increment whose parser first needs it, once its
purpose is known. Increment 3's `shopify_line_map` is a different table and is not affected.

Your answer: Approved by the owner, 27 December 2026: leave `import_mappings` out until its purpose is known.

### P8. File size limit for the existing products import

**Proposal:** the 50 MB limit applies to the new imports only. The Shopify products import stays at 20 MB, because its path
does not change.

Your answer: Approved by the owner, 27 December 2026: the products import stays at 20 MB; new imports allow 50 MB.

### P9. Unusual CSV files

**Proposal:**
- UTF-8 is accepted with or without a byte-order mark. Excel's "CSV UTF-8" adds one. Any other encoding is refused with
  a clear message. The encoding is never guessed.
- A date in any format other than the two allowed is a row error. A date written with slashes is always read as
  DD/MM/YYYY, never MM/DD/YYYY.
- A date-time with no offset is a row error, unless the parser declares that column as IST.
- Comma-separated files only. Blank lines are skipped. A row with the wrong number of columns is a row error.
- Column names are matched after trimming spaces, case ignored.

Your answer: Approved by the owner, 27 December 2026: never guess; slash dates are DD/MM/YYYY; anything unreadable is a row error.

### P10. Large files: run during the request, or in the background

A 50 MB orders file could hold well over 100,000 rows.

**Proposal:** run during the request, as the products import does now: the dry run reads every row, and the commit writes
in chunks. The app has no background job queue today; its worker only runs scheduled jobs. If real files prove too slow,
a background run is added as its own change.

Your answer: Approved by the owner, 27 December 2026: run during the request; move to the background later only if real files are too slow.

### P11. How an import is started

**Proposal:**
- `POST /imports` takes a form upload: `type`, `file`, and optional `options` (JSON, read by the parser).
- `channel` comes from the type, for example `shopify_orders` is `shopify`. `period_start` and `period_end` are the
  earliest and latest business dates found in the file.
- Every upload is a dry run first. There is no commit-on-upload shortcut, unlike the products import's `dry_run=false`.
  Commit is always a separate, deliberate step.
- Commit takes `accept_failed_rows`, as the products import does. Without it, a job with failed rows is not committed.
- Cancel takes a required `reason`.
- `GET /imports` lists all types, including products imports, newest first. It can filter by type and status, and is
  paged the usual way.
- `GET /imports/{id}/errors` returns the row errors (row number, column, message), paged.

Your answer: Approved by the owner, 27 December 2026: always a preview first, then a separate confirm.

### P12. Error codes

The plan says to add the 1b error codes to `errors.STATUS`, but the list is in the spec.

**Proposal:** add no new codes in this increment. Use the existing `validation_failed` (422) and `conflict` (409) with
clear messages: a repeated file and a job that cannot be committed or cancelled are both `conflict`. Specific codes are
added when the spec's list is available.

Your answer: Approved by the owner, 27 December 2026: no new error codes; existing codes with clear messages.

### P13. Held rows

**Proposal:** `rows_held` is added as a count and stays 0 in this increment. The held-rows table and the screen to map
them come in Increment 3, as the plan says.

Your answer: Approved by the owner, 27 December 2026: `rows_held` is a count only; held rows and their screen come in Increment 3.

## 4. How the framework fits together (for the reviewer)

- A parser is registered by type and supplies four things:
  - its required columns and its keep list (P5);
  - `parse(row)`, which returns a record, a row error, or a held row, with the row's unique key;
  - `write(conn, records, job)`, which writes a chunk to its own tables (the sales ledger for orders, settlements for
    Razorpay);
  - `undo(conn, job)`, used by cancel.
- The framework knows nothing about the target tables, so Razorpay and Meta can use it unchanged.
- Commit reads the stored file again and checks it against the database again, as the products import does. A change
  since the dry run is therefore caught.
- The job row is locked while it commits or cancels, so two clicks cannot run it twice.

## 5. Not in this increment

- Any real parser (Shopify orders is Increment 3).
- Held rows and `shopify_line_map` (Increment 3).
- The retention delete job (P6), background running (P10), `import_mappings` (P7).
- Web screens. The plan has them in their own plan after the API is approved.
