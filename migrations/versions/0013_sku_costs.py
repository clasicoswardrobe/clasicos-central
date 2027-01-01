"""Phase 1b increment 4: cost per SKU (design note docs/phase-1b-increment-4-design.md).

* sku_cost_choices: how the cost of an imported sale is worked out, for a product or for one SKU, from a start date
  (C-9, C-10). Choices are never deleted: a wrong one is replaced or removed with a reason
  (``replacement_id`` is the choice that took its place, NULL when it was removed).
* sku_cost_changes: the old and new figure each time the owner changes a saved cost (C-14). Append-only. It keeps the
  ledger row's reference, not a foreign key, so the history stays when an import is undone.
* sales_ledger.cost_choice_id: the choice a row's cost came from.

Revision ID: 0013
Revises: 0012
"""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

SQL = """
CREATE TABLE sku_cost_choices (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by UUID,
    product_id UUID NOT NULL,
    variant_id UUID,
    start_date DATE NOT NULL,
    method TEXT NOT NULL,
    unit_cost_paise BIGINT,
    replaced_at TIMESTAMP WITH TIME ZONE,
    replaced_by UUID,
    replaced_reason TEXT,
    replacement_id UUID,
    CONSTRAINT pk_sku_cost_choices PRIMARY KEY (id),
    CONSTRAINT ck_sku_cost_choices_method_enum
        CHECK (method IN ('latest_batch', 'average_batch', 'entered', 'follow_product')),
    CONSTRAINT ck_sku_cost_choices_entered_has_cost CHECK ((method = 'entered') = (unit_cost_paise IS NOT NULL)),
    CONSTRAINT ck_sku_cost_choices_cost_pos CHECK (unit_cost_paise > 0),
    CONSTRAINT ck_sku_cost_choices_follow_is_for_a_sku CHECK (method <> 'follow_product' OR variant_id IS NOT NULL),
    CONSTRAINT ck_sku_cost_choices_replaced_has_reason CHECK ((replaced_at IS NULL) = (replaced_reason IS NULL)),
    CONSTRAINT ck_sku_cost_choices_replacement_is_replaced CHECK (replacement_id IS NULL OR replaced_at IS NOT NULL),
    CONSTRAINT fk_sku_cost_choices_replacement_id_sku_cost_choices
        FOREIGN KEY (replacement_id) REFERENCES sku_cost_choices (id),
    CONSTRAINT fk_sku_cost_choices_created_by_users FOREIGN KEY (created_by) REFERENCES users (id),
    CONSTRAINT fk_sku_cost_choices_replaced_by_users FOREIGN KEY (replaced_by) REFERENCES users (id),
    CONSTRAINT fk_sku_cost_choices_product_id_products FOREIGN KEY (product_id) REFERENCES products (id),
    CONSTRAINT fk_sku_cost_choices_variant_id_variants FOREIGN KEY (variant_id) REFERENCES variants (id)
);
CREATE INDEX ix_sku_cost_choices_product_id ON sku_cost_choices (product_id);
CREATE UNIQUE INDEX uq_sku_cost_choices_in_force ON sku_cost_choices (product_id, variant_id, start_date)
    NULLS NOT DISTINCT WHERE replaced_at IS NULL;

CREATE TABLE sku_cost_changes (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by UUID,
    ledger_row_id UUID NOT NULL,
    source_ref TEXT NOT NULL,
    sale_date DATE NOT NULL,
    product_id UUID NOT NULL,
    variant_id UUID NOT NULL,
    old_cogs_paise BIGINT NOT NULL,
    old_returns_cost_paise BIGINT NOT NULL,
    new_cogs_paise BIGINT NOT NULL,
    new_returns_cost_paise BIGINT NOT NULL,
    new_cogs_basis TEXT NOT NULL,
    old_choice_id UUID,
    new_choice_id UUID,
    reason TEXT NOT NULL,
    CONSTRAINT pk_sku_cost_changes PRIMARY KEY (id),
    CONSTRAINT fk_sku_cost_changes_created_by_users FOREIGN KEY (created_by) REFERENCES users (id),
    CONSTRAINT fk_sku_cost_changes_product_id_products FOREIGN KEY (product_id) REFERENCES products (id),
    CONSTRAINT fk_sku_cost_changes_variant_id_variants FOREIGN KEY (variant_id) REFERENCES variants (id),
    CONSTRAINT fk_sku_cost_changes_old_choice_id_sku_cost_choices
        FOREIGN KEY (old_choice_id) REFERENCES sku_cost_choices (id),
    CONSTRAINT fk_sku_cost_changes_new_choice_id_sku_cost_choices
        FOREIGN KEY (new_choice_id) REFERENCES sku_cost_choices (id)
);
CREATE INDEX ix_sku_cost_changes_product_id ON sku_cost_changes (product_id);
CREATE INDEX ix_sku_cost_changes_ledger_row_id ON sku_cost_changes (ledger_row_id);
CREATE TRIGGER sku_cost_changes_append_only BEFORE UPDATE OR DELETE ON sku_cost_changes
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

ALTER TABLE sales_ledger ADD COLUMN cost_choice_id UUID;
ALTER TABLE sales_ledger ADD CONSTRAINT fk_sales_ledger_cost_choice_id_sku_cost_choices
    FOREIGN KEY (cost_choice_id) REFERENCES sku_cost_choices (id);
"""

# Costs filled from choices go back to "without cost": with the choices gone, nothing says where they came from.
DOWN = """
UPDATE sales_ledger SET cogs_paise = 0, returns_cost_paise = 0, cogs_basis = 'unknown' WHERE cogs_basis = 'sku_cost';
ALTER TABLE sales_ledger DROP CONSTRAINT fk_sales_ledger_cost_choice_id_sku_cost_choices;
ALTER TABLE sales_ledger DROP COLUMN cost_choice_id;
DROP TABLE sku_cost_changes;
DROP TABLE sku_cost_choices;
"""


def upgrade() -> None:
    # Raw driver call with no parameters, as in 0002.
    op.get_bind().connection.driver_connection.execute(SQL)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWN)
