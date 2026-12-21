"""Seed data: locations, the owner, kurti and gadget categories, number series.
Safe to run more than once. Usage: uv run python -m app.seed"""
from datetime import date

from sqlalchemy import Connection, select
from sqlalchemy.dialects.postgresql import insert

from app.config import get_settings
from app.core import validators as v
from app.core.fy import financial_year, today_ist
from app.core.security import MIN_PASSWORD_LEN, hash_password
from app.db import tx
from app.modules.sales.numbering import ensure_series
from app.tables import categories, locations, users

CATEGORIES = [
    {
        "code": "kurti", "name": "Kurtis", "qty_unit": "piece",
        "field_definitions": [
            {"key": "fabric", "label": "Fabric", "type": "text", "required": False},
            {"key": "pattern", "label": "Pattern", "type": "text", "required": False},
            {"key": "neck", "label": "Neck style", "type": "text", "required": False},
            {"key": "length", "label": "Length", "type": "enum", "required": False,
             "options": ["short", "knee", "calf", "ankle"]},
            {"key": "care", "label": "Care instructions", "type": "text", "required": False},
        ],
        "variant_axes": ["size", "colour", "sleeve_length"],
    },
    {
        "code": "gadget", "name": "Gadgets", "qty_unit": "piece",
        "field_definitions": [
            {"key": "brand", "label": "Brand", "type": "text", "required": False},
            {"key": "model", "label": "Model", "type": "text", "required": False},
            {"key": "warranty_months", "label": "Warranty (months)", "type": "number", "required": False},
        ],
        "variant_axes": ["colour"],
    },
]


def seed(conn: Connection, with_owner: bool = True) -> None:
    s = get_settings()
    # The GSTIN is business data: the owner enters it on the location (PATCH /locations/{id}),
    # which is audited. Until then, invoicing at the location is refused.
    state = v.state_code(s.business_state_code, required=True)
    for code, name, typ in (("GODOWN", "Godown", "godown"), ("STORE-1", "Store 1", "store"),
                            ("DAMAGED", "Damaged stock", "damaged")):
        conn.execute(insert(locations).values(code=code, name=name, type=typ, state_code=state)
                     .on_conflict_do_nothing(index_elements=["code"]))
    if with_owner:
        exists = conn.execute(select(users.c.id).where(users.c.role == "owner")).first()
        if not exists:
            if len(s.owner_password) < MIN_PASSWORD_LEN:
                raise SystemExit(f"OWNER_PASSWORD must be at least {MIN_PASSWORD_LEN} characters.")
            conn.execute(insert(users).values(username=s.owner_username.lower(), full_name=s.owner_full_name,
                                              role="owner", password_hash=hash_password(s.owner_password),
                                              must_change_password=True))
    for c in CATEGORIES:
        conn.execute(insert(categories).values(**c).on_conflict_do_nothing(index_elements=["code"]))
    today = today_ist()
    fy = financial_year(today)
    ensure_series(conn, fy)
    ensure_series(conn, financial_year(date(int(fy[:4]) + 1, 4, 1)))


if __name__ == "__main__":
    with tx() as conn:
        seed(conn)
    print("Seed complete.")
