"""Phase 2: per-user draft key for device drafts; index for the alerts 'since' poll.

Revision ID: 0003
Revises: 0002
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN draft_key_encrypted BYTEA")
    op.execute("CREATE INDEX ix_alerts_updated_at ON alerts (updated_at)")


def downgrade() -> None:
    op.execute("DROP INDEX ix_alerts_updated_at")
    op.execute("ALTER TABLE users DROP COLUMN draft_key_encrypted")
