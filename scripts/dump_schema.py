"""Print CREATE statements for app/tables.py (used once to freeze migration 0001)."""
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.tables import POST_DDL, metadata

dialect = postgresql.dialect()
out = []
for table in metadata.sorted_tables:
    out.append(str(CreateTable(table).compile(dialect=dialect)).strip() + ";")
    for idx in sorted(table.indexes, key=lambda i: i.name):
        out.append(str(CreateIndex(idx).compile(dialect=dialect)).strip() + ";")
out.extend(s.strip() for s in POST_DDL)
print("\n\n".join(out))
