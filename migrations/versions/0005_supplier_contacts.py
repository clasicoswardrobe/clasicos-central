"""Suppliers: a contact person, an email (encrypted, like the phone) and a city.

Revision ID: 0005
Revises: 0004
"""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""ALTER TABLE suppliers
        ADD COLUMN contact_name TEXT,
        ADD COLUMN email_encrypted BYTEA,
        ADD COLUMN city TEXT""")


def downgrade() -> None:
    op.execute("ALTER TABLE suppliers DROP COLUMN city, DROP COLUMN email_encrypted, DROP COLUMN contact_name")
