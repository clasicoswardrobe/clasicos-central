"""Phase 1b: Shopify orders import (design note docs/phase-1b-increment-3-design.md).

* shopify_line_map: one Shopify item name to one variant, set once by the owner (decision 38, D-1).
* held_rows: import rows waiting for the owner (an item name with no variant yet). ``data`` holds only the parsed
  figures needed to write the row later; no personal data.
* sales_ledger.order_date: the order date, kept beside the sale date (the shipping date, D-4).
* sales_ledger.reverses_id and source 'return': a return entered by the owner against an imported row (D-6).

Revision ID: 0008
Revises: 0007
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

SQL = """
CREATE TABLE shopify_line_map (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by UUID,
    line_name TEXT NOT NULL,
    name_key TEXT NOT NULL,
    variant_id UUID NOT NULL,
    CONSTRAINT pk_shopify_line_map PRIMARY KEY (id),
    CONSTRAINT uq_shopify_line_map_name_key UNIQUE (name_key),
    CONSTRAINT fk_shopify_line_map_created_by_users FOREIGN KEY (created_by) REFERENCES users (id),
    CONSTRAINT fk_shopify_line_map_variant_id_variants FOREIGN KEY (variant_id) REFERENCES variants (id)
);

ALTER TABLE sales_ledger ADD COLUMN order_date DATE;
ALTER TABLE sales_ledger ADD COLUMN reverses_id UUID;
ALTER TABLE sales_ledger ADD CONSTRAINT fk_sales_ledger_reverses_id_sales_ledger
    FOREIGN KEY (reverses_id) REFERENCES sales_ledger (id);
CREATE INDEX ix_sales_ledger_reverses_id ON sales_ledger (reverses_id);
ALTER TABLE sales_ledger DROP CONSTRAINT ck_sales_ledger_source_enum;
ALTER TABLE sales_ledger ADD CONSTRAINT ck_sales_ledger_source_enum
    CHECK (source IN ('invoice', 'import', 'history', 'return'));
ALTER TABLE sales_ledger ADD CONSTRAINT ck_sales_ledger_return_links_a_row
    CHECK ((source = 'return') = (reverses_id IS NOT NULL));

CREATE TABLE held_rows (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by UUID,
    import_job_id UUID NOT NULL,
    type TEXT NOT NULL,
    row_key TEXT NOT NULL,
    reason TEXT NOT NULL,
    line_name TEXT,
    sku TEXT,
    business_date DATE,
    data JSONB DEFAULT '{}'::jsonb NOT NULL,
    status TEXT DEFAULT 'held' NOT NULL,
    released_at TIMESTAMP WITH TIME ZONE,
    released_by UUID,
    ledger_row_id UUID,
    CONSTRAINT pk_held_rows PRIMARY KEY (id),
    CONSTRAINT uq_held_rows_type_row_key UNIQUE (type, row_key),
    CONSTRAINT ck_held_rows_type_enum CHECK (type IN ('shopify_orders')),
    CONSTRAINT ck_held_rows_reason_enum CHECK (reason IN ('unmapped', 'unknown_sku', 'shipping_charged')),
    CONSTRAINT ck_held_rows_status_enum CHECK (status IN ('held', 'released')),
    CONSTRAINT fk_held_rows_created_by_users FOREIGN KEY (created_by) REFERENCES users (id),
    CONSTRAINT fk_held_rows_released_by_users FOREIGN KEY (released_by) REFERENCES users (id),
    CONSTRAINT fk_held_rows_import_job_id_import_jobs FOREIGN KEY (import_job_id) REFERENCES import_jobs (id),
    CONSTRAINT fk_held_rows_ledger_row_id_sales_ledger FOREIGN KEY (ledger_row_id) REFERENCES sales_ledger (id)
);
CREATE INDEX ix_held_rows_import_job_id ON held_rows (import_job_id);
CREATE INDEX ix_held_rows_status_line_name ON held_rows (status, line_name);
"""

DOWN = """
DROP TABLE held_rows;
DELETE FROM sales_ledger WHERE source = 'return';
ALTER TABLE sales_ledger DROP CONSTRAINT ck_sales_ledger_return_links_a_row;
ALTER TABLE sales_ledger DROP CONSTRAINT ck_sales_ledger_source_enum;
ALTER TABLE sales_ledger ADD CONSTRAINT ck_sales_ledger_source_enum
    CHECK (source IN ('invoice', 'import', 'history'));
DROP INDEX ix_sales_ledger_reverses_id;
ALTER TABLE sales_ledger DROP CONSTRAINT fk_sales_ledger_reverses_id_sales_ledger;
ALTER TABLE sales_ledger DROP COLUMN reverses_id;
ALTER TABLE sales_ledger DROP COLUMN order_date;
DROP TABLE shopify_line_map;
"""


def upgrade() -> None:
    # Raw driver call with no parameters, as in 0002.
    op.get_bind().connection.driver_connection.execute(SQL)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWN)
