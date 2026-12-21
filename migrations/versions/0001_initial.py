"""Initial Phase 1a schema (frozen SQL generated from app/tables.py by scripts/dump_schema.py).

Revision ID: 0001
"""
from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    sql = (Path(__file__).with_name("0001_initial.sql")).read_text()
    # Raw driver call with no parameters, so "%" in plpgsql is not read as a placeholder.
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError("Initial schema cannot be downgraded.")
