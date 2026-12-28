"""Phase 1b screens, batch 1: the channel's item name on each sales ledger row (design note
docs/phase-1b-screens-batch-1-design.md, W-7).

* sales_ledger.item_name: the item's name as Shopify wrote it, on every Shopify sale row, so the sales ledger can show
  it and a later "change match" tool can find every row that came from a name. Filled for rows already written from
  held items, which kept the name; rows matched straight away at import before this change have no name to fill.

Revision ID: 0009
Revises: 0008
"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

SQL = """
ALTER TABLE sales_ledger ADD COLUMN item_name TEXT;

UPDATE sales_ledger s
   SET item_name = regexp_replace(btrim(h.line_name), '\\s+', ' ', 'g')
  FROM held_rows h
 WHERE h.ledger_row_id = s.id AND h.line_name IS NOT NULL;

-- returns carry the name of the sale they reverse
UPDATE sales_ledger r
   SET item_name = s.item_name
  FROM sales_ledger s
 WHERE r.reverses_id = s.id AND s.item_name IS NOT NULL;
"""

DOWN = """
ALTER TABLE sales_ledger DROP COLUMN item_name;
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(SQL)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWN)
