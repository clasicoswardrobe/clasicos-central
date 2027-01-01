"""Texts written once for every product page: shipping, returns and the disclaimer
(docs/product-page-design.md, R-1).

Revision ID: 0012
Revises: 0011
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

SQL = """
CREATE TABLE shop_settings (
    key TEXT NOT NULL,
    value TEXT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_by UUID,
    CONSTRAINT pk_shop_settings PRIMARY KEY (key),
    CONSTRAINT ck_shop_settings_key_enum CHECK (key IN ('shipping', 'returns', 'disclaimer')),
    CONSTRAINT fk_shop_settings_updated_by_users FOREIGN KEY (updated_by) REFERENCES users (id)
);
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(SQL)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute("DROP TABLE shop_settings")
