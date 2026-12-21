"""Customers (spec 4.15). Phone, email and address are encrypted before they reach the
database; phone lookup uses a keyed hash. Every read is written to the audit events."""
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import Connection, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.auth.deps import CurrentUser, current_user
from app.config import get_settings
from app.core import validators as v
from app.core.audit import audit
from app.core.crypto import decrypt_str, encrypt_str, phone_hash
from app.core.errors import AppError, forbidden, not_found, validation
from app.core.pagination import Page, paginate
from app.core.serialize import respond
from app.db import tx
from app.tables import credit_notes, customers, invoices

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


def mask_phone(e164: str | None) -> str | None:
    """'+919876543210' -> '+91 ••••• •3210': last 4 digits only (Phase 2, 4.2)."""
    if not e164:
        return None
    return f"{e164[:3]} ••••• •{e164[-4:]}" if e164.startswith("+91") and len(e164) == 13 else f"•••• {e164[-4:]}"


def customer_out(r, full: bool = True) -> dict:
    """``full`` is False on lists and for staff who did not create the customer: phone masked,
    email and address left out."""
    d = dict(r._mapping)
    phone = decrypt_str(d["phone_encrypted"])
    out = {
        "id": d["id"], "name": d["name"], "phone_masked": mask_phone(phone),
        "state_code": d["state_code"], "marketing_consent": d["marketing_consent"],
        "marketing_consent_at": d["marketing_consent_at"], "created_at": d["created_at"],
        "created_by": d["created_by"], "contact_masked": not full,
    }
    if full:
        out.update(phone=phone, email=decrypt_str(d["email_encrypted"]), address=decrypt_str(d["address_encrypted"]))
    return out


def can_see_contact(user, r) -> bool:
    return user.is_owner or r.created_by == user.id


def get_customer_row(conn: Connection, customer_id):
    r = conn.execute(select(customers).where(customers.c.id == customer_id)).first()
    if r is None:
        raise not_found("Customer")
    return r


def _phone_taken(conn, ph: bytes) -> AppError:
    existing = conn.execute(select(customers.c.id).where(customers.c.phone_hash == ph)).scalar()
    return AppError("conflict", "A customer with this phone already exists.", {"existing_id": str(existing)})


Segment = Literal["all", "active", "new", "opted_in", "vip"]
ACTIVE_DAYS = 90  # bought something in this many days
NEW_DAYS = 30  # added in this many days
# The money a customer has spent is business revenue: the owner sees it, staff do not.
CUSTOMER_MONEY = ("total_spent_paise", "avg_spent_paise")


def _stats():
    """Per customer: issued invoices, what they paid net of credit notes, and the last purchase."""
    returned = (select(credit_notes.c.invoice_id, func.sum(credit_notes.c.total_paise).label("ret"))
                .group_by(credit_notes.c.invoice_id).subquery())
    return (select(invoices.c.customer_id.label("cid"),
                   func.count().label("orders_count"),
                   func.sum(invoices.c.total_paise - func.coalesce(returned.c.ret, 0)).label("spent"),
                   func.max(invoices.c.created_at).label("last_purchase_at"))
            .select_from(invoices.outerjoin(returned, returned.c.invoice_id == invoices.c.id))
            .where(invoices.c.status == "issued", invoices.c.customer_id.is_not(None))
            .group_by(invoices.c.customer_id).subquery())


def _segment_filter(query, segment: Segment, stats, now: datetime):
    if segment == "active":
        return query.where(stats.c.last_purchase_at >= now - timedelta(days=ACTIVE_DAYS))
    if segment == "new":
        return query.where(customers.c.created_at >= now - timedelta(days=NEW_DAYS))
    if segment == "vip":
        return query.where(stats.c.spent >= get_settings().vip_spend_paise)
    if segment == "opted_in":
        return query.where(customers.c.marketing_consent == "yes")
    return query


def tier(spent_paise) -> str:
    """VIP once net spend reaches VIP_SPEND_PAISE. Staff see the tier but never the amount."""
    return "vip" if (spent_paise or 0) >= get_settings().vip_spend_paise else "regular"


def spent_by(conn: Connection, customer_id) -> int:
    stats = _stats()
    return conn.execute(select(func.coalesce(stats.c.spent, 0)).where(stats.c.cid == customer_id)).scalar() or 0


@router.get("/customers/summary")
def customers_summary(user: CurrentUser = Depends(current_user)):
    """Counts for the directory header. ``avg_spent_paise`` (per customer who has bought) is owner-only."""
    now = datetime.now(timezone.utc)
    stats = _stats()
    with tx() as conn:
        r = conn.execute(select(
            func.count().label("total"),
            func.count().filter(customers.c.created_at >= now - timedelta(days=NEW_DAYS)).label("new"),
            func.count().filter(stats.c.last_purchase_at >= now - timedelta(days=ACTIVE_DAYS)).label("active"),
            func.count().filter(customers.c.marketing_consent == "yes").label("opted_in"),
            func.count().filter(stats.c.spent >= get_settings().vip_spend_paise).label("vip"),
            func.avg(stats.c.spent).label("avg_spent"),
        ).select_from(customers.outerjoin(stats, stats.c.cid == customers.c.id))).one()
    return respond({"total": r.total, "new": r.new, "active": r.active, "opted_in": r.opted_in,
                    "vip": r.vip, "vip_spend_paise": get_settings().vip_spend_paise, "active_days": ACTIVE_DAYS, "new_days": NEW_DAYS,
                    "avg_spent_paise": int(r.avg_spent) if r.avg_spent is not None else None},
                   user, extra_hidden=CUSTOMER_MONEY)


@router.get("/customers")
def list_customers(q: str | None = None, segment: Segment = "all",
                   state_code: str | None = Query(None, pattern=r"^[0-9]{2}$"),
                   page: Page = Depends(), user: CurrentUser = Depends(current_user)):
    """Customers with their order count, last purchase and (owner only) total spent.
    ``segment``: all, active (bought in the last 90 days), new (added in the last 30) or opted_in."""
    stats = _stats()
    query = (select(customers, func.coalesce(stats.c.orders_count, 0).label("orders_count"),
                    func.coalesce(stats.c.spent, 0).label("total_spent_paise"), stats.c.last_purchase_at)
             .select_from(customers.outerjoin(stats, stats.c.cid == customers.c.id)))
    query = _segment_filter(query, segment, stats, datetime.now(timezone.utc))
    if state_code:
        query = query.where(customers.c.state_code == state_code)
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
    out = [{**customer_out(r, full=False), "orders_count": r.orders_count, "tier": tier(r.total_spent_paise),
            "total_spent_paise": int(r.total_spent_paise), "last_purchase_at": r.last_purchase_at} for r in items]
    return respond({"items": out, "next_cursor": nxt, **page.totals()}, user, extra_hidden=CUSTOMER_MONEY)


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
        full = can_see_contact(user, r)
        audit(conn, user.id, "customer.viewed", "customer", customer_id, {"contact_shown": full})
        t = tier(spent_by(conn, customer_id))
    return respond({**customer_out(r, full), "tier": t}, user)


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
