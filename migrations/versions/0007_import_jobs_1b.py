"""Phase 1b: import jobs for the 1b imports (spec 4.2; design note docs/phase-1b-increment-2-design.md).

* type: the five 1b import types are allowed now (P1). Each works only once its parser is built.
* status: adds 'cancelled' (P4).
* channel, period_start, period_end, rows_duplicate, rows_held, summary, chunks_committed (build plan).
* source_sha256: hash of the file as uploaded, before personal-data columns are removed; a file already imported
  is refused by it (P3, P5).
* delete_after: the date the stored file may be deleted, from import_retention_years (P6).
* cancel_reason, cancelled_at, cancelled_by: who undid the import, when and why (P4).

import_mappings is left out until its purpose is known (P7).

Revision ID: 0007
Revises: 0006
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

SQL = """
ALTER TABLE import_jobs DROP CONSTRAINT ck_import_jobs_type_enum;
ALTER TABLE import_jobs ADD CONSTRAINT ck_import_jobs_type_enum
    CHECK (type IN ('shopify_products', 'shopify_orders', 'razorpay', 'meta_ads', 'daily_totals', 'sales_history'));
ALTER TABLE import_jobs DROP CONSTRAINT ck_import_jobs_status_enum;
ALTER TABLE import_jobs ADD CONSTRAINT ck_import_jobs_status_enum
    CHECK (status IN ('dry_run', 'running', 'completed', 'failed', 'cancelled'));

ALTER TABLE import_jobs
    ADD COLUMN channel TEXT,
    ADD COLUMN period_start DATE,
    ADD COLUMN period_end DATE,
    ADD COLUMN rows_duplicate INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN rows_held INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN summary JSONB DEFAULT '{}'::jsonb NOT NULL,
    ADD COLUMN chunks_committed INTEGER DEFAULT 0 NOT NULL,
    ADD COLUMN source_sha256 VARCHAR(64),
    ADD COLUMN delete_after DATE,
    ADD COLUMN cancel_reason TEXT,
    ADD COLUMN cancelled_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN cancelled_by UUID;
ALTER TABLE import_jobs ADD CONSTRAINT ck_import_jobs_channel_enum
    CHECK (channel IN ('store', 'shopify', 'meesho', 'amazon', 'myntra', 'online_other'));
ALTER TABLE import_jobs ADD CONSTRAINT fk_import_jobs_cancelled_by_users
    FOREIGN KEY (cancelled_by) REFERENCES users (id);
CREATE INDEX ix_import_jobs_type_source_sha256 ON import_jobs (type, source_sha256);
CREATE INDEX ix_import_jobs_created_at ON import_jobs (created_at);
CREATE INDEX ix_sales_ledger_import_job_id ON sales_ledger (import_job_id);
"""

DOWN = """
DROP INDEX ix_sales_ledger_import_job_id;
DROP INDEX ix_import_jobs_created_at;
DROP INDEX ix_import_jobs_type_source_sha256;
ALTER TABLE import_jobs DROP CONSTRAINT fk_import_jobs_cancelled_by_users;
ALTER TABLE import_jobs DROP CONSTRAINT ck_import_jobs_channel_enum;
ALTER TABLE import_jobs
    DROP COLUMN channel,
    DROP COLUMN period_start,
    DROP COLUMN period_end,
    DROP COLUMN rows_duplicate,
    DROP COLUMN rows_held,
    DROP COLUMN summary,
    DROP COLUMN chunks_committed,
    DROP COLUMN source_sha256,
    DROP COLUMN delete_after,
    DROP COLUMN cancel_reason,
    DROP COLUMN cancelled_at,
    DROP COLUMN cancelled_by;
ALTER TABLE import_jobs DROP CONSTRAINT ck_import_jobs_status_enum;
ALTER TABLE import_jobs ADD CONSTRAINT ck_import_jobs_status_enum
    CHECK (status IN ('dry_run', 'running', 'completed', 'failed'));
ALTER TABLE import_jobs DROP CONSTRAINT ck_import_jobs_type_enum;
ALTER TABLE import_jobs ADD CONSTRAINT ck_import_jobs_type_enum CHECK (type IN ('shopify_products'));
"""


def upgrade() -> None:
    # Raw driver call with no parameters, as in 0002.
    op.get_bind().connection.driver_connection.execute(SQL)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWN)
