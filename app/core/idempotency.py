"""Idempotency-Key handling (section 9.3).

The key row is inserted inside the same transaction as the work. A concurrent request
with the same key blocks on the unique index until the first commits, then reads the
stored response. If the first transaction fails, its key row disappears with it, so a
retry runs normally.
"""
import hashlib
import json
from typing import Any, Callable

from fastapi import Header
from sqlalchemy import Connection, delete, select, text, update
from sqlalchemy.dialects.postgresql import insert

from app.config import get_settings
from app.core.errors import AppError, conflict, validation
from app.core.serialize import jsonable, respond
from app.db import tx
from app.tables import idempotency_keys


def required_key(idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> str:
    if not idempotency_key or not idempotency_key.strip():
        raise validation("Idempotency-Key header is required for this request.", "Idempotency-Key")
    if len(idempotency_key) > 200:
        raise validation("Idempotency-Key is too long.", "Idempotency-Key")
    return idempotency_key.strip()


def optional_key(idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> str | None:
    return idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None


def _hash(payload: Any) -> str:
    return hashlib.sha256(json.dumps(jsonable(payload), sort_keys=True).encode()).hexdigest()


def begin(conn: Connection, user_id, key: str, endpoint: str, payload: Any) -> dict | None:
    """Claim the key. Returns the stored row if this is a repeat, else None."""
    hours = get_settings().idempotency_hours
    conn.execute(delete(idempotency_keys).where(
        idempotency_keys.c.user_id == user_id, idempotency_keys.c.key == key,
        idempotency_keys.c.created_at < text(f"now() - interval '{int(hours)} hours'"),
    ))
    req_hash = _hash(payload)
    claimed = conn.execute(
        insert(idempotency_keys)
        .values(user_id=user_id, key=key, endpoint=endpoint, request_hash=req_hash)
        .on_conflict_do_nothing()
        .returning(idempotency_keys.c.key)
    ).first()
    if claimed:
        return None
    prev = conn.execute(select(idempotency_keys).where(
        idempotency_keys.c.user_id == user_id, idempotency_keys.c.key == key)).first()
    if prev is None:  # the other attempt rolled back between our insert and select; retry once
        return begin(conn, user_id, key, endpoint, payload)
    if prev.endpoint != endpoint or prev.request_hash != req_hash:
        raise conflict("This Idempotency-Key was already used for a different request.")
    return dict(prev._mapping)


def finish(conn: Connection, user_id, key: str, status: int, body: Any) -> None:
    conn.execute(update(idempotency_keys).where(
        idempotency_keys.c.user_id == user_id, idempotency_keys.c.key == key,
    ).values(status_code=status, response_body=body))


def run(user, key: str | None, endpoint: str, payload: Any, fn: Callable[[Connection], Any],
        status: int = 201, extra_hidden=()):
    """Run ``fn(conn)`` once per key and return a JSONResponse (original body on repeats)."""
    with tx() as conn:
        if key:
            prev = begin(conn, user.id, key, endpoint, payload)
            if prev is not None:
                if prev["status_code"] is None:
                    raise AppError("conflict", "The original request is still being processed.")
                return respond(prev["response_body"], user, 200, extra_hidden,
                               headers={"Idempotent-Replayed": "true"})
        body = jsonable(fn(conn))
        if key:
            finish(conn, user.id, key, status, body)
    return respond(body, user, status, extra_hidden)
