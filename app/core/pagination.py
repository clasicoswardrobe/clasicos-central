import base64
import json
from datetime import date, datetime
from uuid import UUID

from fastapi import Query
from sqlalchemy import Column, Connection, Date, DateTime, Integer, BigInteger, Select, func, select, tuple_
from sqlalchemy.dialects.postgresql import UUID as PGUUID

from app.core.errors import validation
from app.core.serialize import jsonable


class Page:
    def __init__(self, limit: int = Query(50, ge=1, le=200), cursor: str | None = Query(None),
                 sort: str | None = Query(None)):
        self.limit = limit
        self.cursor = cursor
        self.sort = sort
        self.total: int | None = None

    def totals(self) -> dict:
        """``total_estimate`` for the list response (Phase 2, 4.8), so the UI can say "about 1,240"."""
        if self.total is None:
            return {}
        return {"total_estimate": min(self.total, ESTIMATE_CAP), "total_is_capped": self.total > ESTIMATE_CAP}


ESTIMATE_CAP = 10000


def estimate(conn: Connection, query: Select) -> int:
    """Exact count of the filtered query, stopping at one past the cap so a large table stays cheap."""
    sub = query.order_by(None).limit(ESTIMATE_CAP + 1).subquery()
    return conn.execute(select(func.count()).select_from(sub)).scalar_one()


def _decode(cursor: str):
    try:
        return json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
    except Exception:
        raise validation("Cursor is not valid.", "cursor")


def _encode(v) -> str:
    return base64.urlsafe_b64encode(json.dumps(jsonable(v)).encode()).decode()


def _coerce(col: Column, v):
    if v is None:
        return None
    t = col.type
    if isinstance(t, DateTime):
        return datetime.fromisoformat(v)
    if isinstance(t, Date):
        return date.fromisoformat(v)
    if isinstance(t, (Integer, BigInteger)):
        return int(v)
    if isinstance(t, PGUUID):
        return UUID(v)
    return v


def paginate(conn: Connection, query: Select, page: Page, allowed: dict[str, Column], default: str,
             id_col: Column) -> tuple[list, str | None]:
    """Keyset pagination. ``allowed`` maps sort names to columns that are in the select."""
    if page.cursor is None:  # count once, on the first page
        page.total = estimate(conn, query)
    sort = page.sort or default
    desc = sort.startswith("-")
    name = sort.lstrip("-")
    if name not in allowed:
        raise validation(f"Sort must be one of: {', '.join(sorted(allowed))} (prefix - for descending).", "sort")
    col = allowed[name]
    if page.cursor:
        cv, cid = _decode(page.cursor)
        key = (_coerce(col, cv), UUID(cid) if isinstance(cid, str) and len(cid) == 36 else cid)
        cmp = tuple_(col, id_col) < key if desc else tuple_(col, id_col) > key
        query = query.where(cmp)
    query = query.order_by(col.desc() if desc else col.asc(), id_col.desc() if desc else id_col.asc())
    result = conn.execute(query.limit(page.limit + 1)).fetchall()
    more = len(result) > page.limit
    result = result[: page.limit]
    nxt = None
    if more and result:
        last = result[-1]._mapping
        nxt = _encode([last[col], last[id_col]])
    return result, nxt
