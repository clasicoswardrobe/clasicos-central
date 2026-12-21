"""Database engine and transaction helper.

Every request handler opens its own explicit transaction with ``with tx() as conn``.
The transaction commits when the block exits normally and rolls back on any exception,
so a failed request never leaves partial writes (and never consumes a series number).
"""
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import Connection, Engine, create_engine, event

from app.config import get_settings

_engine: Engine | None = None


def make_engine(url: str) -> Engine:
    s = get_settings()
    eng = create_engine(
        url,
        pool_size=s.db_pool_size,
        max_overflow=s.db_max_overflow,
        pool_pre_ping=True,
        future=True,
    )

    @event.listens_for(eng, "connect")
    def _set_tz(dbapi_conn, _rec):  # all timestamps come back with the IST offset
        with dbapi_conn.cursor() as cur:
            cur.execute("SET TIME ZONE 'Asia/Kolkata'")
        dbapi_conn.commit()

    return eng


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = make_engine(get_settings().database_url)
    return _engine


def set_engine(engine: Engine) -> None:
    global _engine
    _engine = engine


@contextmanager
def tx() -> Iterator[Connection]:
    with get_engine().begin() as conn:
        yield conn
