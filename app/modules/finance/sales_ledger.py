"""Sales ledger writes from Phase 1a documents (spec 4.1, 5.1, 5.2; decisions A, B, C, D).

Each writer runs inside the caller's transaction, so the invoice, credit note or cancellation and its ledger
rows commit or roll back together. Rows from invoices are append-only (database trigger).

Row rules:
* sale line: qty, taxable value and FIFO cost of the invoice line, on the invoice date;
* cancellation (A): the same line negated, on the IST cancel date;
* resellable return: negative qty, taxable value and cost (the cost comes back);
* damaged return (D): negative qty and taxable value, cost 0, returns_cost = the batch cost (a loss);
* after-sale discount (B): qty 0, negative taxable value, cost 0, not a return, no reason code;
* delivery state: the place of supply, for delivery sales only (channel not store, or COD); walk-ins get NULL.

source_ref: ``INV-2026-27-0001/1``, ``CN-2026-27-0003/<credit_note_line id>``, ``CANCEL/INV-2026-27-0001/1``.
The same rules are frozen in migration 0006 for the backfill; ``check`` compares the two.
"""

from sqlalchemy import Connection, text

from app.modules.alerts import clear_alert, raise_alert

COLUMNS = (
    "source, source_ref, invoice_line_id, channel, location_id, sale_date, variant_id, product_id, category_id, "
    "sku_snapshot, qty, sale_taxable_paise, cogs_paise, returns_cost_paise, cogs_basis, delivery_state_code, "
    "return_flag, return_reason_code, resellable"
)
_DELIVERY_STATE = "CASE WHEN i.channel <> 'store' OR i.payment_type = 'cod' THEN i.place_of_supply_state END"

SALE_ROWS = f"""
SELECT 'invoice' AS source, i.invoice_number || '/' || il.line_no AS source_ref, il.id AS invoice_line_id,
       i.channel, i.location_id, i.invoice_date AS sale_date, il.variant_id, v.product_id, p.category_id,
       il.sku_snapshot, il.qty, il.taxable_paise AS sale_taxable_paise, il.cost_paise AS cogs_paise,
       0::bigint AS returns_cost_paise, 'fifo_batch' AS cogs_basis, {_DELIVERY_STATE} AS delivery_state_code,
       false AS return_flag, NULL::text AS return_reason_code, NULL::boolean AS resellable,
       i.id AS doc_id
FROM invoice_lines il
JOIN invoices i ON i.id = il.invoice_id
JOIN variants v ON v.id = il.variant_id
JOIN products p ON p.id = v.product_id
"""

CANCEL_ROWS = f"""
SELECT 'invoice' AS source, 'CANCEL/' || i.invoice_number || '/' || il.line_no AS source_ref,
       il.id AS invoice_line_id, i.channel, i.location_id,
       (i.cancelled_at AT TIME ZONE 'Asia/Kolkata')::date AS sale_date, il.variant_id, v.product_id,
       p.category_id, il.sku_snapshot, -il.qty AS qty, -il.taxable_paise AS sale_taxable_paise,
       -il.cost_paise AS cogs_paise, 0::bigint AS returns_cost_paise, 'fifo_batch' AS cogs_basis,
       {_DELIVERY_STATE} AS delivery_state_code, false AS return_flag, NULL::text AS return_reason_code,
       NULL::boolean AS resellable, i.id AS doc_id
FROM invoice_lines il
JOIN invoices i ON i.id = il.invoice_id
JOIN variants v ON v.id = il.variant_id
JOIN products p ON p.id = v.product_id
WHERE i.status = 'cancelled'
"""

CREDIT_NOTE_ROWS = f"""
SELECT 'invoice' AS source, cn.credit_note_number || '/' || cnl.id AS source_ref, il.id AS invoice_line_id,
       i.channel, i.location_id, cn.credit_note_date AS sale_date, cnl.variant_id, v.product_id, p.category_id,
       il.sku_snapshot,
       CASE WHEN cnl.kind = 'return' THEN -cnl.qty ELSE 0 END AS qty,
       -cnl.taxable_paise AS sale_taxable_paise,
       CASE WHEN cnl.kind = 'return' AND cnl.resellable THEN -cnl.cost_paise ELSE 0 END AS cogs_paise,
       CASE WHEN cnl.kind = 'return' AND NOT cnl.resellable THEN cnl.cost_paise ELSE 0 END AS returns_cost_paise,
       'fifo_batch' AS cogs_basis, {_DELIVERY_STATE} AS delivery_state_code,
       cnl.kind = 'return' AS return_flag,
       CASE WHEN cnl.kind = 'return' THEN cnl.reason_code END AS return_reason_code,
       CASE WHEN cnl.kind = 'return' THEN cnl.resellable END AS resellable,
       cn.id AS doc_id
FROM credit_note_lines cnl
JOIN credit_notes cn ON cn.id = cnl.credit_note_id
JOIN invoice_lines il ON il.id = cnl.invoice_line_id
JOIN invoices i ON i.id = il.invoice_id
JOIN variants v ON v.id = cnl.variant_id
JOIN products p ON p.id = v.product_id
"""


def _write(conn: Connection, select_sql: str, doc_id, user_id) -> int:
    sql = text(
        f"INSERT INTO sales_ledger (created_by, {COLUMNS}) "
        f"SELECT CAST(:user_id AS uuid), {COLUMNS} FROM ({select_sql}) e WHERE e.doc_id = :doc_id"
    )
    return conn.execute(sql, {"doc_id": doc_id, "user_id": str(user_id) if user_id else None}).rowcount


def write_invoice_rows(conn: Connection, invoice_id, user_id) -> int:
    """One sale row per invoice line. Call after the lines are inserted."""
    return _write(conn, SALE_ROWS, invoice_id, user_id)


def write_cancel_rows(conn: Connection, invoice_id, user_id) -> int:
    """One reversing row per line of a cancelled invoice. Call after the status is set to cancelled."""
    return _write(conn, CANCEL_ROWS, invoice_id, user_id)


def write_credit_note_rows(conn: Connection, cn_id, user_id) -> int:
    """One row per credit-note line (return or discount). Call after the lines are inserted."""
    return _write(conn, CREDIT_NOTE_ROWS, cn_id, user_id)


_COMPARED = (
    "invoice_line_id",
    "channel",
    "location_id",
    "sale_date",
    "variant_id",
    "qty",
    "sale_taxable_paise",
    "cogs_paise",
    "returns_cost_paise",
    "cogs_basis",
    "return_flag",
    "resellable",
)

CHECK_ROWS_SQL = f"""
WITH expected AS ({SALE_ROWS} UNION ALL {CANCEL_ROWS} UNION ALL {CREDIT_NOTE_ROWS}),
actual AS (SELECT * FROM sales_ledger WHERE source = 'invoice')
SELECT COALESCE(e.source_ref, a.source_ref) AS source_ref,
       CASE WHEN a.id IS NULL THEN 'missing' WHEN e.source_ref IS NULL THEN 'unexpected' ELSE 'differs' END AS problem
FROM expected e
FULL JOIN actual a ON a.source_ref = e.source_ref
WHERE a.id IS NULL OR e.source_ref IS NULL
   OR {" OR ".join(f"e.{c} IS DISTINCT FROM a.{c}" for c in _COMPARED)}
ORDER BY 1
"""

# Header totals: each invoice's sale rows add up to its taxable value, and each credit note's rows to minus its own.
CHECK_TOTALS_SQL = """
SELECT 'invoice' AS document, i.invoice_number AS number, i.taxable_paise AS expected_paise,
       COALESCE(SUM(l.sale_taxable_paise), 0) AS ledger_paise
FROM invoices i
LEFT JOIN sales_ledger l ON l.source = 'invoice' AND l.source_ref LIKE i.invoice_number || '/%'
GROUP BY i.id, i.invoice_number, i.taxable_paise
HAVING COALESCE(SUM(l.sale_taxable_paise), 0) <> i.taxable_paise
UNION ALL
SELECT 'credit_note', cn.credit_note_number, -cn.taxable_paise, COALESCE(SUM(l.sale_taxable_paise), 0)
FROM credit_notes cn
LEFT JOIN sales_ledger l ON l.source = 'invoice' AND l.source_ref LIKE cn.credit_note_number || '/%'
GROUP BY cn.id, cn.credit_note_number, cn.taxable_paise
HAVING COALESCE(SUM(l.sale_taxable_paise), 0) <> -cn.taxable_paise
ORDER BY 1, 2
"""

ALERT_KEY = "ledger_mismatch"


def check(conn: Connection) -> dict:
    """Nightly ledger check: every invoice line, cancellation and credit-note line has its row with the right
    amounts, and document totals agree. A finding raises a system_check alert; a clean run clears it."""
    rows = [dict(r._mapping) for r in conn.execute(text(CHECK_ROWS_SQL))]
    totals = [dict(r._mapping) for r in conn.execute(text(CHECK_TOTALS_SQL))]
    if rows or totals:
        raise_alert(
            conn,
            "system_check",
            ALERT_KEY,
            f"Sales ledger check: {len(rows)} row problem(s), {len(totals)} document total(s) that do not match.",
            {"rows": rows[:200], "totals": totals[:200], "row_count": len(rows), "total_count": len(totals)},
        )
    else:
        clear_alert(conn, "system_check", ALERT_KEY)
    return {"row_problems": len(rows), "total_problems": len(totals)}
