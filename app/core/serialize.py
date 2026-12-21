"""JSON conversion and role-based field filtering (section 9.5).

Filtering happens here, on the server, never in the client: every response goes
through ``respond`` which strips cost/value/profit fields for staff.
"""
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable
from uuid import UUID

from fastapi.responses import JSONResponse
from sqlalchemy.engine import Row, RowMapping

# Never sent to staff, wherever they appear in a response.
STAFF_HIDDEN = frozenset({
    "cost_paise", "unit_cost_paise", "landed_unit_cost_paise", "stock_value_paise",
    "value_paise", "margin_paise", "total_cost_paise", "estimated_cost_paise",
})
# Purchase money is cost information too; hidden from staff on purchase responses.
PURCHASE_MONEY = frozenset({
    "unit_price_paise", "line_total_paise", "transport_paise", "other_charges_paise",
    "gst_paise", "total_paise",
})


def jsonable(obj: Any) -> Any:
    if isinstance(obj, (Row,)):
        obj = obj._mapping
    if isinstance(obj, (dict, RowMapping)):
        return {str(k): jsonable(v) for k, v in obj.items() if not isinstance(v, (bytes, memoryview))}
    if isinstance(obj, (list, tuple, set)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, date):
        return obj.isoformat()
    return obj


def scrub(obj: Any, hidden: frozenset[str]) -> Any:
    if isinstance(obj, dict):
        return {k: scrub(v, hidden) for k, v in obj.items() if k not in hidden}
    if isinstance(obj, list):
        return [scrub(v, hidden) for v in obj]
    return obj


def for_user(data: Any, user, extra_hidden: Iterable[str] = ()) -> Any:
    data = jsonable(data)
    if user is not None and user.role != "owner":
        data = scrub(data, STAFF_HIDDEN | frozenset(extra_hidden))
    return data


def respond(data: Any, user, status: int = 200, extra_hidden: Iterable[str] = (), headers=None) -> JSONResponse:
    return JSONResponse(for_user(data, user, extra_hidden), status_code=status, headers=headers)


def row(r) -> dict | None:
    return None if r is None else dict(r._mapping)


def rows(rs) -> list[dict]:
    return [dict(r._mapping) for r in rs]
