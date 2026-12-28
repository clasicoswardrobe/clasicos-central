"""GST filings: the returns already filed each month, what was paid, and their documents (design note
docs/gst-filings-design.md, G-1 to G-8).

* gst_filings: one row per month (G-1, G-2). Nothing is deleted (G-5).
* gst_filing_documents: the files of a filing, each labelled; a replaced file is kept, pointing at its replacement.
* expense_categories.system_code: a fixed tag, so the late fee reaches the right category even after a rename (G-4).
  The owner's existing "GST late fee and interest" category gets the tag.

Revision ID: 0010
Revises: 0009
"""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

SQL = """
ALTER TABLE expense_categories ADD COLUMN system_code TEXT;
ALTER TABLE expense_categories ADD CONSTRAINT uq_expense_categories_system_code UNIQUE (system_code);

UPDATE expense_categories SET system_code = 'gst_late_fee'
 WHERE id = (SELECT id FROM expense_categories
              WHERE type = 'expense' AND lower(btrim(name)) = 'gst late fee and interest'
              ORDER BY created_at LIMIT 1);

CREATE TABLE gst_filings (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by UUID,
    period DATE NOT NULL,
    gstr1_filed_on DATE,
    gstr1_arn TEXT,
    gstr3b_filed_on DATE,
    gstr3b_arn TEXT,
    tax_paid_paise BIGINT DEFAULT 0 NOT NULL,
    cgst_paise BIGINT,
    sgst_paise BIGINT,
    igst_paise BIGINT,
    paid_on DATE,
    challan_number TEXT,
    late_fee_paise BIGINT DEFAULT 0 NOT NULL,
    late_fee_expense_id UUID,
    notes TEXT,
    idempotency_key TEXT,
    CONSTRAINT pk_gst_filings PRIMARY KEY (id),
    CONSTRAINT uq_gst_filings_period UNIQUE (period),
    CONSTRAINT uq_gst_filings_idempotency_key UNIQUE (idempotency_key),
    CONSTRAINT ck_gst_filings_period_first_day CHECK (EXTRACT(DAY FROM period) = 1),
    CONSTRAINT ck_gst_filings_amounts_nonneg CHECK (
        tax_paid_paise >= 0 AND late_fee_paise >= 0
        AND coalesce(cgst_paise, 0) >= 0 AND coalesce(sgst_paise, 0) >= 0 AND coalesce(igst_paise, 0) >= 0),
    CONSTRAINT fk_gst_filings_created_by_users FOREIGN KEY (created_by) REFERENCES users (id),
    CONSTRAINT fk_gst_filings_late_fee_expense_id_expenses
        FOREIGN KEY (late_fee_expense_id) REFERENCES expenses (id)
);

CREATE TABLE gst_filing_documents (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by UUID,
    filing_id UUID NOT NULL,
    kind TEXT NOT NULL,
    attachment_id UUID NOT NULL,
    replaced_by_id UUID,
    replaced_reason TEXT,
    replaced_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_gst_filing_documents PRIMARY KEY (id),
    CONSTRAINT ck_gst_filing_documents_kind_enum CHECK (kind IN ('gstr1', 'gstr3b', 'challan', 'other')),
    CONSTRAINT ck_gst_filing_documents_replaced_reason CHECK (replaced_by_id IS NULL OR replaced_reason IS NOT NULL),
    CONSTRAINT fk_gst_filing_documents_created_by_users FOREIGN KEY (created_by) REFERENCES users (id),
    CONSTRAINT fk_gst_filing_documents_filing_id_gst_filings FOREIGN KEY (filing_id) REFERENCES gst_filings (id),
    CONSTRAINT fk_gst_filing_documents_attachment_id_attachments
        FOREIGN KEY (attachment_id) REFERENCES attachments (id),
    CONSTRAINT fk_gst_filing_documents_replaced_by_id_gst_filing_documents
        FOREIGN KEY (replaced_by_id) REFERENCES gst_filing_documents (id)
);
CREATE INDEX ix_gst_filing_documents_filing_id ON gst_filing_documents (filing_id);

-- Nothing is deleted (G-5).
CREATE TRIGGER gst_filings_no_delete BEFORE DELETE ON gst_filings
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER gst_filing_documents_no_delete BEFORE DELETE ON gst_filing_documents
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
"""

DOWN = """
DROP TABLE gst_filing_documents;
DROP TABLE gst_filings;
ALTER TABLE expense_categories DROP COLUMN system_code;
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(SQL)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWN)
