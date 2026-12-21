"""Gap-free document numbers (spec 4.12, 6.7).

The number is taken inside the caller's transaction with an UPDATE ... RETURNING, which
locks the series row until commit. If the transaction rolls back, the increment rolls
back with it, so no number is ever skipped or repeated.
"""
from datetime import date

from sqlalchemy import Connection, func, update
from sqlalchemy.dialects.postgresql import insert

from app.core.errors import AppError
from app.core.fy import financial_year, format_number, series_prefix
from app.tables import number_series


def next_number(conn: Connection, series_code: str, d: date) -> tuple[str, str]:
    fy = financial_year(d)
    r = conn.execute(
        update(number_series)
        .where(number_series.c.series_code == series_code, number_series.c.financial_year == fy)
        .values(next_value=number_series.c.next_value + 1, updated_at=func.now())
        .returning(number_series.c.prefix, number_series.c.next_value)
    ).first()
    if r is None:
        raise AppError("number_series_missing", f"Number series {series_code} for {fy} is not set up.")
    return format_number(r.prefix, r.next_value - 1), fy


def ensure_series(conn: Connection, fy: str, codes=("INV", "CN")) -> None:
    for code in codes:
        conn.execute(insert(number_series).values(series_code=code, financial_year=fy,
                                                  prefix=series_prefix(code, fy), next_value=1)
                     .on_conflict_do_nothing())
