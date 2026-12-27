"""Phase 1b: the sales ledger (spec 4.1), with a backfill from existing invoices, credit notes and cancellations.

Rows written from Phase 1a documents (source 'invoice') are append-only: a trigger refuses UPDATE and DELETE
on them. Import rows may later get their cost filled in, so the trigger does not cover them.

source_ref formats (owner decision, increment 1):
  sale line         INV-2026-27-0001/1                    (invoice number / line number)
  return, discount  CN-2026-27-0003/<credit_note_line id>
  cancellation      CANCEL/INV-2026-27-0001/1

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

SQL = """
CREATE TABLE sales_ledger (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by UUID,
    source TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    invoice_line_id UUID,
    channel TEXT NOT NULL,
    location_id UUID,
    sale_date DATE NOT NULL,
    variant_id UUID,
    product_id UUID,
    category_id UUID,
    sku_snapshot TEXT,
    qty NUMERIC(14, 3) NOT NULL,
    sale_taxable_paise BIGINT NOT NULL,
    cogs_paise BIGINT DEFAULT 0 NOT NULL,
    returns_cost_paise BIGINT DEFAULT 0 NOT NULL,
    cogs_basis TEXT NOT NULL,
    delivery_state_code VARCHAR(2),
    delivery_city TEXT,
    return_flag BOOLEAN DEFAULT false NOT NULL,
    return_reason_code TEXT,
    resellable BOOLEAN,
    import_job_id UUID,
    external_invoice_no TEXT,
    review_flags TEXT[] DEFAULT '{}' NOT NULL,
    CONSTRAINT pk_sales_ledger PRIMARY KEY (id),
    CONSTRAINT uq_sales_ledger_source_source_ref UNIQUE (source, source_ref),
    CONSTRAINT ck_sales_ledger_source_enum CHECK (source IN ('invoice', 'import', 'history')),
    CONSTRAINT ck_sales_ledger_channel_enum
        CHECK (channel IN ('store', 'shopify', 'meesho', 'amazon', 'myntra', 'online_other')),
    CONSTRAINT ck_sales_ledger_cogs_basis_enum CHECK (cogs_basis IN ('fifo_batch', 'sku_cost', 'unknown')),
    CONSTRAINT ck_sales_ledger_invoice_line_required CHECK (source <> 'invoice' OR invoice_line_id IS NOT NULL),
    CONSTRAINT fk_sales_ledger_created_by_users FOREIGN KEY (created_by) REFERENCES users (id),
    CONSTRAINT fk_sales_ledger_invoice_line_id_invoice_lines
        FOREIGN KEY (invoice_line_id) REFERENCES invoice_lines (id),
    CONSTRAINT fk_sales_ledger_location_id_locations FOREIGN KEY (location_id) REFERENCES locations (id),
    CONSTRAINT fk_sales_ledger_variant_id_variants FOREIGN KEY (variant_id) REFERENCES variants (id),
    CONSTRAINT fk_sales_ledger_product_id_products FOREIGN KEY (product_id) REFERENCES products (id),
    CONSTRAINT fk_sales_ledger_category_id_categories FOREIGN KEY (category_id) REFERENCES categories (id),
    CONSTRAINT fk_sales_ledger_import_job_id_import_jobs FOREIGN KEY (import_job_id) REFERENCES import_jobs (id)
);
CREATE INDEX ix_sales_ledger_channel_sale_date ON sales_ledger (channel, sale_date);
CREATE INDEX ix_sales_ledger_variant_id_sale_date ON sales_ledger (variant_id, sale_date);
CREATE INDEX ix_sales_ledger_location_id_sale_date ON sales_ledger (location_id, sale_date);
CREATE INDEX ix_sales_ledger_invoice_line_id ON sales_ledger (invoice_line_id);

CREATE TRIGGER sales_ledger_invoice_rows_append_only BEFORE UPDATE OR DELETE ON sales_ledger
    FOR EACH ROW WHEN (OLD.source = 'invoice') EXECUTE FUNCTION forbid_change();

-- Backfill (decision C). The same rules as app/modules/finance/sales_ledger.py:
-- sale rows on the invoice date; delivery state only for delivery sales (channel not store, or COD).
INSERT INTO sales_ledger (
    created_by, source, source_ref, invoice_line_id, channel, location_id, sale_date, variant_id, product_id,
    category_id, sku_snapshot, qty, sale_taxable_paise, cogs_paise, returns_cost_paise, cogs_basis,
    delivery_state_code, return_flag, return_reason_code, resellable)
SELECT i.created_by, 'invoice', i.invoice_number || '/' || il.line_no, il.id, i.channel, i.location_id,
       i.invoice_date, il.variant_id, v.product_id, p.category_id, il.sku_snapshot, il.qty, il.taxable_paise,
       il.cost_paise, 0, 'fifo_batch',
       CASE WHEN i.channel <> 'store' OR i.payment_type = 'cod' THEN i.place_of_supply_state END,
       false, NULL, NULL
FROM invoice_lines il
JOIN invoices i ON i.id = il.invoice_id
JOIN variants v ON v.id = il.variant_id
JOIN products p ON p.id = v.product_id;

-- Cancellations (decision A): reversing rows on the IST cancel date, by the user who cancelled (audit log).
INSERT INTO sales_ledger (
    created_by, source, source_ref, invoice_line_id, channel, location_id, sale_date, variant_id, product_id,
    category_id, sku_snapshot, qty, sale_taxable_paise, cogs_paise, returns_cost_paise, cogs_basis,
    delivery_state_code, return_flag, return_reason_code, resellable)
SELECT (SELECT a.user_id FROM audit_events a
        WHERE a.action = 'invoice.cancelled' AND a.entity = 'invoice' AND a.entity_id = i.id::text
        ORDER BY a.at DESC LIMIT 1),
       'invoice', 'CANCEL/' || i.invoice_number || '/' || il.line_no, il.id, i.channel, i.location_id,
       (i.cancelled_at AT TIME ZONE 'Asia/Kolkata')::date, il.variant_id, v.product_id, p.category_id,
       il.sku_snapshot, -il.qty, -il.taxable_paise, -il.cost_paise, 0, 'fifo_batch',
       CASE WHEN i.channel <> 'store' OR i.payment_type = 'cod' THEN i.place_of_supply_state END,
       false, NULL, NULL
FROM invoice_lines il
JOIN invoices i ON i.id = il.invoice_id
JOIN variants v ON v.id = il.variant_id
JOIN products p ON p.id = v.product_id
WHERE i.status = 'cancelled';

-- Credit notes on the credit-note date. Resellable return: cost added back. Damaged return (decision D):
-- cost not added back, returns_cost is the batch cost. Discount line (decision B): qty 0, cost 0, not a return.
INSERT INTO sales_ledger (
    created_by, source, source_ref, invoice_line_id, channel, location_id, sale_date, variant_id, product_id,
    category_id, sku_snapshot, qty, sale_taxable_paise, cogs_paise, returns_cost_paise, cogs_basis,
    delivery_state_code, return_flag, return_reason_code, resellable)
SELECT cn.created_by, 'invoice', cn.credit_note_number || '/' || cnl.id, il.id, i.channel, i.location_id,
       cn.credit_note_date, cnl.variant_id, v.product_id, p.category_id, il.sku_snapshot,
       CASE WHEN cnl.kind = 'return' THEN -cnl.qty ELSE 0 END, -cnl.taxable_paise,
       CASE WHEN cnl.kind = 'return' AND cnl.resellable THEN -cnl.cost_paise ELSE 0 END,
       CASE WHEN cnl.kind = 'return' AND NOT cnl.resellable THEN cnl.cost_paise ELSE 0 END,
       'fifo_batch',
       CASE WHEN i.channel <> 'store' OR i.payment_type = 'cod' THEN i.place_of_supply_state END,
       cnl.kind = 'return',
       CASE WHEN cnl.kind = 'return' THEN cnl.reason_code END,
       CASE WHEN cnl.kind = 'return' THEN cnl.resellable END
FROM credit_note_lines cnl
JOIN credit_notes cn ON cn.id = cnl.credit_note_id
JOIN invoice_lines il ON il.id = cnl.invoice_line_id
JOIN invoices i ON i.id = il.invoice_id
JOIN variants v ON v.id = cnl.variant_id
JOIN products p ON p.id = v.product_id;
"""


def upgrade() -> None:
    # Raw driver call with no parameters, as in 0002.
    op.get_bind().connection.driver_connection.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE sales_ledger")
