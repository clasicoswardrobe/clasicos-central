"""Purchases: supplier payment (paid or unpaid, mode, dates), the supplier's bill as an attachment,
and drafts kept on the server so an unfinished purchase can be picked up on any device.

Revision ID: 0004
Revises: 0003
"""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SQL = """
-- Bills recorded before this change are taken as paid; their payment mode is unknown.
ALTER TABLE purchases
    ADD COLUMN payment_status TEXT DEFAULT 'paid' NOT NULL,
    ADD COLUMN payment_mode TEXT,
    ADD COLUMN paid_on DATE,
    ADD COLUMN due_date DATE,
    ADD COLUMN bill_attachment_id UUID,
    ADD CONSTRAINT ck_purchases_payment_status_enum CHECK (payment_status IN ('paid', 'unpaid')),
    ADD CONSTRAINT ck_purchases_payment_mode_enum
        CHECK (payment_mode IS NULL OR payment_mode IN ('cash', 'upi', 'bank_transfer', 'card', 'cheque')),
    ADD CONSTRAINT fk_purchases_bill_attachment_id_attachments
        FOREIGN KEY (bill_attachment_id) REFERENCES attachments (id);
CREATE INDEX ix_purchases_payment_status ON purchases (payment_status);

CREATE TABLE purchase_drafts (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by UUID,
    supplier_id UUID,
    location_id UUID,
    bill_number TEXT,
    bill_date DATE,
    total_paise BIGINT DEFAULT 0 NOT NULL,
    lines_count INTEGER DEFAULT 0 NOT NULL,
    data JSONB NOT NULL,
    CONSTRAINT pk_purchase_drafts PRIMARY KEY (id),
    CONSTRAINT fk_purchase_drafts_created_by_users FOREIGN KEY (created_by) REFERENCES users (id),
    CONSTRAINT fk_purchase_drafts_supplier_id_suppliers FOREIGN KEY (supplier_id) REFERENCES suppliers (id),
    CONSTRAINT fk_purchase_drafts_location_id_locations FOREIGN KEY (location_id) REFERENCES locations (id)
);
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE purchase_drafts")
    op.execute("DROP INDEX ix_purchases_payment_status")
    op.execute("""ALTER TABLE purchases
        DROP CONSTRAINT fk_purchases_bill_attachment_id_attachments,
        DROP CONSTRAINT ck_purchases_payment_mode_enum,
        DROP CONSTRAINT ck_purchases_payment_status_enum,
        DROP COLUMN bill_attachment_id, DROP COLUMN due_date, DROP COLUMN paid_on,
        DROP COLUMN payment_mode, DROP COLUMN payment_status""")
