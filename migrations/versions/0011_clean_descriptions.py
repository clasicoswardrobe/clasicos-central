"""Product descriptions become formatted text (HTML) (docs/rich-descriptions-design.md, H-5).

Every saved description is cleaned the way new ones are (app/core/html.py): plain text becomes paragraphs, with its
line breaks kept, and anything outside the allowed tags is removed. The page then only ever shows cleaned HTML.

There is no way back to the old text in the downgrade; it leaves the cleaned descriptions as they are.

Revision ID: 0011
Revises: 0010
"""

from alembic import op

from app.core import html

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind().connection.driver_connection
    rows = conn.execute("SELECT id, description FROM products WHERE description IS NOT NULL").fetchall()
    for pid, text in rows:
        cleaned = html.clean(text)
        if cleaned != text:
            conn.execute("UPDATE products SET description = %s WHERE id = %s", (cleaned, pid))


def downgrade() -> None:
    pass
