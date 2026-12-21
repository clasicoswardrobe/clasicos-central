"""Customers (spec 4.15). Phone, email and address are encrypted before they reach the
database; phone lookup uses a keyed hash. Every read is written to the audit events."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import Connection, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.auth.deps import CurrentUser, current_user
from app.core import validators as v
from app.core.audit import audit
from app.core.crypto import decrypt_str, encrypt_str, phone_hash
from app.core.errors import AppError, forbidden, not_found, validation
from app.core.pagination import Page, paginate
from app.core.serialize import respond
from app.db import tx
from app.tables import customers

router = APIRouter(tags=["customers"])

Consent = Literal["yes", "no", "not_asked"]


class CustomerIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    phone: str
    email: str | None = None
    address: str | None = Field(default=None, max_length=1000)
    state_code: str | None = None
    marketing_consent: Consent = "not_asked"


class CustomerPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = None
    email: str | None = None
    address: str | None = Field(default=None, max_length=1000)
    state_code: str | None = None
    marketing_consent: Consent | None = None


def customer_out(r) -> dict:
    d = dict(r._mapping)
    return {
        "id": d["id"], "name": d["name"], "phone": decrypt_str(d["phone_encrypted"]),
        "email": decrypt_str(d["email_encrypted"]), "address": decrypt_str(d["address_encrypted"]),
        "state_code": d["state_code"], "marketing_consent": d["marketing_consent"],
        "marketing_consent_at": d["marketing_consent_at"], "created_at": d["created_at"],
        "created_by": d["created_by"],
    }


def get_customer_row(conn: Connection, customer_id):
    r = conn.execute(select(customers).where(customers.c.id == customer_id)).first()
    if r is None:
        raise not_found("Customer")
    return r


def _phone_taken(conn, ph: bytes) -> AppError:
    existing = conn.execute(select(customers.c.id).where(customers.c.phone_hash == ph)).scalar()
    return AppError("conflict", "A customer with this phone already exists.", {"existing_id": str(existing)})


@router.get("/customers")
def list_customers(q: str | None = None, page: Page = Depends(), user: CurrentUser = Depends(current_user)):
    query = select(customers)
    if q:
        conds = [customers.c.name.ilike(f"%{q}%")]
        try:
            conds.append(customers.c.phone_hash == phone_hash(v.phone(q)))
        except AppError:
            pass
        query = query.where(or_(*conds))
    with tx() as conn:
        items, nxt = paginate(conn, query, page, {"name": customers.c.name, "created_at": customers.c.created_at},
                              "name", customers.c.id)
        audit(conn, user.id, "customer.list", "customer", None, {"q_given": bool(q), "count": len(items)})
    return respond({"items": [customer_out(r) for r in items], "next_cursor": nxt}, user)


@router.post("/customers", status_code=201)
def create_customer(body: CustomerIn, user: CurrentUser = Depends(current_user)):
    ph = v.phone(body.phone, required=True)
    values = dict(
        name=body.name.strip(), phone_encrypted=encrypt_str(ph), phone_hash=phone_hash(ph),
        email_encrypted=encrypt_str(v.email(body.email)), address_encrypted=encrypt_str(body.address or None),
        state_code=v.state_code(body.state_code), marketing_consent=body.marketing_consent,
        marketing_consent_at=func.now() if body.marketing_consent != "not_asked" else None, created_by=user.id,
    )
    with tx() as conn:
        try:
            with conn.begin_nested():
                r = conn.execute(insert(customers).values(**values).returning(customers)).first()
        except IntegrityError:
            raise _phone_taken(conn, phone_hash(ph))
        audit(conn, user.id, "customer.created", "customer", r.id)
    return respond(customer_out(r), user, 201)


@router.get("/customers/{customer_id}")
def get_customer(customer_id: UUID, user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        r = get_customer_row(conn, customer_id)
        audit(conn, user.id, "customer.viewed", "customer", customer_id)
    return respond(customer_out(r), user)


@router.patch("/customers/{customer_id}")
def patch_customer(customer_id: UUID, body: CustomerPatch, user: CurrentUser = Depends(current_user)):
    data = body.model_dump(exclude_unset=True)
    with tx() as conn:
        cur = get_customer_row(conn, customer_id)
        if not user.is_owner and cur.created_by != user.id:
            raise forbidden("Staff can only edit customers they created.")
        values: dict = {}
        if "name" in data and data["name"]:
            values["name"] = data["name"].strip()
        if "phone" in data:
            ph = v.phone(data["phone"], required=True)
            values["phone_encrypted"] = encrypt_str(ph)
            values["phone_hash"] = phone_hash(ph)
        if "email" in data:
            values["email_encrypted"] = encrypt_str(v.email(data["email"]))
        if "address" in data:
            values["address_encrypted"] = encrypt_str(data["address"] or None)
        if "state_code" in data:
            values["state_code"] = v.state_code(data["state_code"])
        if data.get("marketing_consent") and data["marketing_consent"] != cur.marketing_consent:
            values["marketing_consent"] = data["marketing_consent"]
            values["marketing_consent_at"] = func.now()
        if values:
            try:
                with conn.begin_nested():
                    r = conn.execute(update(customers).where(customers.c.id == customer_id)
                                     .values(**values, updated_at=func.now()).returning(customers)).first()
            except IntegrityError:
                raise _phone_taken(conn, values["phone_hash"])
            audit(conn, user.id, "customer.updated", "customer", customer_id,
                  {"fields": sorted(k.replace("_encrypted", "") for k in values if k != "phone_hash")})
        else:
            r = cur
    return respond(customer_out(r), user)
