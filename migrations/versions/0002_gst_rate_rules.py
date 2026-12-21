"""Versioned GST rate rules; GSTIN snapshot on invoices; GST certificate on locations.

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SQL = """
CREATE TABLE gst_rate_rules (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by UUID,
    category_id UUID,
    hsn_prefix VARCHAR(8),
    threshold_paise BIGINT,
    rate_below NUMERIC(5, 2) NOT NULL,
    rate_above NUMERIC(5, 2),
    threshold_basis TEXT,
    threshold_after_discount BOOLEAN,
    effective_from DATE NOT NULL,
    notes TEXT,
    CONSTRAINT pk_gst_rate_rules PRIMARY KEY (id),
    CONSTRAINT ck_gst_rate_rules_one_target CHECK ((category_id IS NULL) <> (hsn_prefix IS NULL)),
    CONSTRAINT ck_gst_rate_rules_hsn_prefix_digits CHECK (hsn_prefix IS NULL OR hsn_prefix ~ '^([0-9]{2}){1,4}$'),
    CONSTRAINT ck_gst_rate_rules_threshold_complete CHECK (
        (threshold_paise IS NULL AND rate_above IS NULL AND threshold_basis IS NULL
         AND threshold_after_discount IS NULL)
        OR (threshold_paise > 0 AND rate_above IS NOT NULL AND threshold_basis IS NOT NULL
            AND threshold_after_discount IS NOT NULL)),
    CONSTRAINT ck_gst_rate_rules_threshold_basis_enum CHECK (
        threshold_basis IS NULL OR threshold_basis IN ('price_incl_gst', 'taxable_value')),
    CONSTRAINT fk_gst_rate_rules_created_by_users FOREIGN KEY (created_by) REFERENCES users (id),
    CONSTRAINT fk_gst_rate_rules_category_id_categories FOREIGN KEY (category_id) REFERENCES categories (id)
);
CREATE UNIQUE INDEX uq_gst_rate_rules_category_from ON gst_rate_rules (category_id, effective_from)
    WHERE category_id IS NOT NULL;
CREATE UNIQUE INDEX uq_gst_rate_rules_hsn_from ON gst_rate_rules (hsn_prefix, effective_from)
    WHERE hsn_prefix IS NOT NULL;
CREATE TRIGGER gst_rate_rules_no_update BEFORE UPDATE ON gst_rate_rules
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

ALTER TABLE invoice_lines
    ADD COLUMN gst_rate_rule_id UUID REFERENCES gst_rate_rules (id),
    ADD COLUMN rate_test_value_paise BIGINT;

ALTER TABLE invoices ADD COLUMN seller_gstin VARCHAR(15);
UPDATE invoices i SET seller_gstin = l.gstin FROM locations l WHERE l.id = i.location_id;
ALTER TABLE invoices ALTER COLUMN seller_gstin SET NOT NULL;

ALTER TABLE locations DROP CONSTRAINT ck_locations_store_needs_gstin;
ALTER TABLE locations ADD COLUMN gst_certificate_attachment_id UUID REFERENCES attachments (id);
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Restore from backup to go below 0002.")
