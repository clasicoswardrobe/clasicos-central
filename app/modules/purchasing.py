"""Suppliers and purchases (spec 4.7, 4.8). Each purchase line creates a batch and a
purchase_in movement at its landed unit cost."""
from datetime import date, timedelta
from typing import Literal
from decimal import Decimal
from uuid import UUID

import json

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import Connection, delete, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.auth.deps import CurrentUser, current_user, owner_only
from app.core import idempotency, validators as v
from app.core.audit import audit
from app.core.crypto import decrypt_str, encrypt_str
from app.core.errors import AppError, conflict, not_found, validation
from app.core.fy import today_ist
from app.core.money import extend, round_half_up, spread
from app.core.pagination import Page, paginate
from app.core.serialize import PURCHASE_MONEY, respond, rows
from app.db import tx
from app.modules import storage
from app.modules.locations import get_location
from app.modules.reports import _csv
from app.modules.stock import ledger
from app.tables import (
    attachments, batches, categories, locations, products, purchase_drafts, purchase_lines, purchases, suppliers, variants,
)

router = APIRouter(tags=["purchasing"])


# ---------------------------------------------------------------- suppliers

class SupplierIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    gstin: str | None = None
    state_code: str | None = None
    phone: str | None = None
    contact_name: str | None = Field(default=None, max_length=200)
    email: str | None = None
    city: str | None = Field(default=None, max_length=100)


class SupplierPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    gstin: str | None = None
    state_code: str | None = None
    phone: str | None = None
    contact_name: str | None = Field(default=None, max_length=200)
    email: str | None = None
    city: str | None = Field(default=None, max_length=100)
    active: bool | None = None


class SupplierBulkIn(BaseModel):
    ids: list[UUID] = Field(min_length=1, max_length=500)
    active: bool


# What the supplier was paid and is owed: the owner's figures only.
SUPPLIER_MONEY = {"total_purchases_paise", "payable_paise", "payable_total_paise", "month_purchases_paise",
                  "top_category"}


def _clean(text: str | None) -> str | None:
    return (text or "").strip() or None


def _supplier_out(r) -> dict:
    d = dict(r._mapping)
    d["phone"] = decrypt_str(d.pop("phone_encrypted", None))
    d["email"] = decrypt_str(d.pop("email_encrypted", None))
    return d


def _supplier_values(values: dict) -> dict:
    if "gstin" in values:
        values["gstin"] = v.gstin(values["gstin"])
    if "state_code" in values:
        values["state_code"] = v.state_code(values["state_code"])
    if "phone" in values:
        values["phone_encrypted"] = encrypt_str(v.phone(values.pop("phone")))
    if "email" in values:
        values["email_encrypted"] = encrypt_str(v.email(values.pop("email")))
    for k in ("contact_name", "city"):
        if k in values:
            values[k] = _clean(values[k])
    return values


def _supplier_stats(conn: Connection) -> tuple[dict, dict]:
    """Per supplier: bills, spend, last bill, what is owed and when; and the categories bought, by spend.
    Reversed bills are left out."""
    today = today_ist()
    live = purchases.c.status == "active"
    unpaid = live & (purchases.c.payment_status == "unpaid")
    stats = {r.supplier_id: r for r in conn.execute(
        select(purchases.c.supplier_id,
               func.count().filter(live).label("bills"),
               func.coalesce(func.sum(purchases.c.total_paise).filter(live), 0).label("total"),
               func.max(purchases.c.bill_date).filter(live).label("last"),
               func.coalesce(func.sum(purchases.c.total_paise).filter(unpaid), 0).label("payable"),
               func.count().filter(unpaid).label("unpaid"),
               func.count().filter(unpaid & (purchases.c.due_date < today)).label("overdue"),
               func.min(purchases.c.due_date).filter(unpaid).label("next_due"))
        .group_by(purchases.c.supplier_id))}
    cats: dict = {}
    for r in conn.execute(
            select(purchases.c.supplier_id, categories.c.id, categories.c.name,
                   func.sum(purchase_lines.c.line_total_paise).label("paise"))
            .select_from(purchase_lines.join(purchases, purchases.c.id == purchase_lines.c.purchase_id)
                         .join(variants, variants.c.id == purchase_lines.c.variant_id)
                         .join(products, products.c.id == variants.c.product_id)
                         .join(categories, categories.c.id == products.c.category_id))
            .where(live).group_by(purchases.c.supplier_id, categories.c.id, categories.c.name)):
        cats.setdefault(r.supplier_id, []).append({"id": r.id, "name": r.name, "paise": int(r.paise)})
    for v_ in cats.values():
        v_.sort(key=lambda c: (-c["paise"], c["name"]))
    return stats, cats


def _payable_state(st) -> str:
    if st is None or not st.unpaid:
        return "settled"
    return "overdue" if st.overdue else "due"


def _supplier_rows(conn: Connection) -> list[dict]:
    stats, cats = _supplier_stats(conn)
    out = []
    for r in conn.execute(select(suppliers).order_by(suppliers.c.name)).fetchall():
        d = _supplier_out(r)
        st = stats.get(r.id)
        bought = cats.get(r.id, [])
        d.update({
            "bills_count": st.bills if st else 0,
            "total_purchases_paise": int(st.total) if st else 0,
            "last_purchase_date": st.last if st else None,
            "payable_paise": int(st.payable) if st else 0,
            "unpaid_bills": st.unpaid if st else 0,
            "overdue_bills": st.overdue if st else 0,
            "next_due_date": st.next_due if st else None,
            "payable_state": _payable_state(st),
            "categories": [{"id": c["id"], "name": c["name"]} for c in bought],
        })
        out.append(d)
    return out


def _matches(d: dict, q: str | None, state_code: str | None, category_id: UUID | None,
             payable: str | None, status: str | None, ids: list[UUID] | None) -> bool:
    if ids and d["id"] not in ids:
        return False
    if status and d["active"] != (status == "active"):
        return False
    if state_code and d["state_code"] != state_code:
        return False
    if category_id and not any(c["id"] == category_id for c in d["categories"]):
        return False
    if payable == "pending" and d["payable_state"] == "settled":
        return False
    if payable and payable != "pending" and d["payable_state"] != payable:
        return False
    if q:
        needle = q.strip().lower()
        digits = "".join(ch for ch in needle if ch.isdigit())
        hay = " ".join(filter(None, [d["name"], d["gstin"], d["contact_name"], d["email"], d["city"],
                                     *(c["name"] for c in d["categories"])])).lower()
        if needle not in hay and not (len(digits) >= 4 and digits in (d["phone"] or "")):
            return False
    return True


PayableFilter = Literal["pending", "due", "overdue", "settled"]


@router.get("/suppliers")
def list_suppliers(search: str | None = Query(None, alias="q", description="Name, GSTIN, contact, email, city, category or phone digits"),
                   state_code: str | None = None, category_id: UUID | None = None,
                   payable: PayableFilter | None = Query(None, description="pending = anything owed; due = owed, nothing overdue"),
                   status: Literal["active", "inactive"] | None = None, ids: list[UUID] | None = Query(None, max_length=500),
                   user: CurrentUser = Depends(current_user)):
    """Suppliers, A to Z, with their purchase figures: bills, spend, last bill, what is owed (and whether any
    of it is overdue) and the categories bought from them, biggest first. Money is owner-only."""
    with tx() as conn:
        r = [d for d in _supplier_rows(conn) if _matches(d, search, state_code, category_id, payable, status, ids)]
    return respond({"items": r, "next_cursor": None, "total_estimate": len(r), "total_is_capped": False}, user,
                   extra_hidden=SUPPLIER_MONEY)


@router.get("/suppliers/summary")
def suppliers_summary(user: CurrentUser = Depends(current_user)):
    """Cards and tab counts: suppliers (active, inactive, with money owed), what is owed in all, this month's
    purchases and the category bought most (share of all purchases). Money is owner-only."""
    today = today_ist()
    month_start = today.replace(day=1)
    with tx() as conn:
        rows_ = _supplier_rows(conn)
        month = conn.execute(select(func.count().label("bills"), func.coalesce(func.sum(purchases.c.total_paise), 0).label("paise"))
                             .where(purchases.c.status == "active", purchases.c.bill_date >= month_start,
                                    purchases.c.bill_date <= today)).one()
        by_cat = conn.execute(
            select(categories.c.name, func.sum(purchase_lines.c.line_total_paise).label("paise"))
            .select_from(purchase_lines.join(purchases, purchases.c.id == purchase_lines.c.purchase_id)
                         .join(variants, variants.c.id == purchase_lines.c.variant_id)
                         .join(products, products.c.id == variants.c.product_id)
                         .join(categories, categories.c.id == products.c.category_id))
            .where(purchases.c.status == "active").group_by(categories.c.name)
            .order_by(func.sum(purchase_lines.c.line_total_paise).desc(), categories.c.name)).fetchall()
    goods = sum(int(c.paise) for c in by_cat)
    top = by_cat[0] if by_cat else None
    seen: dict = {}
    for d in rows_:
        for c in d["categories"]:
            seen[c["id"]] = c["name"]
    return respond({
        "total": len(rows_),
        "active": sum(1 for d in rows_ if d["active"]),
        "inactive": sum(1 for d in rows_ if not d["active"]),
        "pending": sum(1 for d in rows_ if d["payable_state"] != "settled"),
        "unpaid_bills": sum(d["unpaid_bills"] for d in rows_),
        "overdue_bills": sum(d["overdue_bills"] for d in rows_),
        "payable_total_paise": sum(d["payable_paise"] for d in rows_),
        "month_bills": month.bills,
        "month_purchases_paise": int(month.paise),
        "top_category": ({"name": top.name, "paise": int(top.paise),
                          "share": round(int(top.paise) / goods, 4) if goods else 0} if top else None),
        "categories": sorted(({"id": k, "name": n} for k, n in seen.items()), key=lambda c: c["name"]),
        "states": sorted({d["state_code"] for d in rows_ if d["state_code"]}),
    }, user, extra_hidden=SUPPLIER_MONEY)


@router.post("/suppliers", status_code=201)
def create_supplier(body: SupplierIn, user: CurrentUser = Depends(owner_only)):
    values = _supplier_values(body.model_dump())
    if not values.get("state_code") and values.get("gstin"):
        values["state_code"] = values["gstin"][:2]
    with tx() as conn:
        r = conn.execute(insert(suppliers).values(**values, created_by=user.id).returning(suppliers)).first()
    return respond(_supplier_out(r), user, 201)


@router.post("/suppliers/bulk")
def bulk_suppliers(body: SupplierBulkIn, user: CurrentUser = Depends(owner_only)):
    """Make several suppliers active or inactive at once, all or none."""
    ids = list(dict.fromkeys(body.ids))
    with tx() as conn:
        found = conn.execute(select(suppliers.c.id).where(suppliers.c.id.in_(ids)).with_for_update()).scalars().all()
        if len(found) != len(ids):
            raise not_found("Supplier")
        conn.execute(update(suppliers).where(suppliers.c.id.in_(ids)).values(active=body.active, updated_at=func.now()))
        for sid in ids:
            audit(conn, user.id, "supplier.updated", "supplier", sid, {"active": body.active})
    return respond({"updated": len(ids)}, user)


@router.get("/exports/suppliers")
def export_suppliers(search: str | None = Query(None, alias="q"), state_code: str | None = None,
                     category_id: UUID | None = None, payable: PayableFilter | None = None,
                     status: Literal["active", "inactive"] | None = None, ids: list[UUID] | None = Query(None, max_length=500),
                     user: CurrentUser = Depends(owner_only)):
    """The supplier list as CSV, with the list's filters or the selected ``ids``."""
    with tx() as conn:
        r = [d for d in _supplier_rows(conn) if _matches(d, search, state_code, category_id, payable, status, ids)]
    data = [[d["name"], d["contact_name"] or "", d["phone"] or "", d["email"] or "", d["gstin"] or "",
             d["state_code"] or "", d["city"] or "", "; ".join(c["name"] for c in d["categories"]),
             "Active" if d["active"] else "Inactive", d["bills_count"], _rupees(d["total_purchases_paise"]),
             d["last_purchase_date"].isoformat() if d["last_purchase_date"] else "", _rupees(d["payable_paise"]),
             d["unpaid_bills"], d["overdue_bills"], d["next_due_date"].isoformat() if d["next_due_date"] else ""]
            for d in r]
    return _csv(["Supplier", "Contact", "Phone", "Email", "GSTIN", "State code", "City", "Categories", "Status",
                 "Bills", "Total purchases (Rs)", "Last purchase", "Payable (Rs)", "Unpaid bills", "Overdue bills",
                 "Next due"], data, f"suppliers-{today_ist().isoformat()}.csv")


@router.patch("/suppliers/{supplier_id}")
def patch_supplier(supplier_id: UUID, body: SupplierPatch, user: CurrentUser = Depends(owner_only)):
    values = _supplier_values(body.model_dump(exclude_unset=True))
    with tx() as conn:
        r = conn.execute(update(suppliers).where(suppliers.c.id == supplier_id)
                         .values(**values, updated_at=func.now()).returning(suppliers)).first()
        if r is None:
            raise not_found("Supplier")
    return respond(_supplier_out(r), user)


# ---------------------------------------------------------------- purchases

class PurchaseLineIn(BaseModel):
    variant_id: UUID
    qty: str | int
    unit_price_paise: int = Field(ge=0)
    gst_rate: Decimal = Decimal("0")


PaymentMode = Literal["cash", "upi", "bank_transfer", "card", "cheque"]


class PurchaseIn(BaseModel):
    supplier_id: UUID
    location_id: UUID
    bill_number: str = Field(min_length=1, max_length=100)
    bill_date: date
    transport_paise: int = Field(default=0, ge=0)
    other_charges_paise: int = Field(default=0, ge=0)
    gst_paise: int | None = Field(default=None, ge=0)
    lines: list[PurchaseLineIn] = Field(min_length=1, max_length=500)
    notes: str | None = None
    # Supplier payment. Paid: how and when (defaults to the bill date). Unpaid: when it falls due.
    payment_status: Literal["paid", "unpaid"] = "paid"
    payment_mode: PaymentMode | None = None
    paid_on: date | None = None
    due_date: date | None = None
    # The server draft this purchase was finished from; it is deleted when the purchase is saved.
    draft_id: UUID | None = None


class PaymentIn(BaseModel):
    purchase_ids: list[UUID] = Field(min_length=1, max_length=200)
    payment_mode: PaymentMode
    paid_on: date | None = None


class DraftIn(BaseModel):
    supplier_id: UUID | None = None
    location_id: UUID | None = None
    bill_number: str | None = Field(default=None, max_length=100)
    bill_date: date | None = None
    total_paise: int = Field(default=0, ge=0)
    lines_count: int = Field(default=0, ge=0, le=500)
    data: dict


DRAFT_MAX_BYTES = 256 * 1024


class ReverseIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


def landed_costs(lines: list[tuple[int, Decimal]], charges: int) -> list[tuple[int, int, int]]:
    """For each (unit_price, qty): (line_value, charge_share, landed_unit_cost).
    Transport and other charges are shared by line value; landed cost excludes GST."""
    values = [extend(p, q) for p, q in lines]
    shares = spread(charges, values) if sum(values) > 0 else spread(charges, [1] * len(values))
    return [(val, sh, round_half_up(Decimal(val + sh) / q)) for (p, q), val, sh in zip(lines, values, shares)]


def purchase_detail(conn: Connection, purchase_id) -> dict:
    p = conn.execute(select(purchases, attachments.c.file_name.label("bill_file_name"))
                     .outerjoin(attachments, attachments.c.id == purchases.c.bill_attachment_id)
                     .where(purchases.c.id == purchase_id)).first()
    if p is None:
        raise not_found("Purchase")
    out = dict(p._mapping)
    out["lines"] = rows(conn.execute(
        select(purchase_lines, variants.c.sku, batches.c.id.label("batch_id"), batches.c.qty_remaining)
        .join(variants, variants.c.id == purchase_lines.c.variant_id)
        .outerjoin(batches, batches.c.purchase_line_id == purchase_lines.c.id)
        .where(purchase_lines.c.purchase_id == purchase_id).order_by(purchase_lines.c.created_at, purchase_lines.c.id)))
    return out


def _payment_values(body: PurchaseIn) -> dict:
    if body.payment_status == "paid":
        if body.due_date is not None:
            raise validation("A paid bill has no due date.", "due_date")
        paid_on = body.paid_on or body.bill_date
        if paid_on > today_ist():
            raise validation("The payment date can't be in the future.", "paid_on")
        return {"payment_status": "paid", "payment_mode": body.payment_mode, "paid_on": paid_on, "due_date": None}
    if body.payment_mode is not None or body.paid_on is not None:
        raise validation("An unpaid bill has no payment mode or date; record them when you pay.", "payment_mode")
    if body.due_date is not None and body.due_date < body.bill_date:
        raise validation("The due date can't be before the bill date.", "due_date")
    return {"payment_status": "unpaid", "payment_mode": None, "paid_on": None, "due_date": body.due_date}


@router.post("/purchases", status_code=201)
def create_purchase(body: PurchaseIn, user: CurrentUser = Depends(owner_only),
                    key: str = Depends(idempotency.required_key)):
    def work(conn: Connection):
        sup = conn.execute(select(suppliers).where(suppliers.c.id == body.supplier_id)).first()
        if sup is None:
            raise not_found("Supplier")
        loc = get_location(conn, body.location_id)
        if loc["type"] == "damaged":
            raise validation("Purchases cannot be received into the damaged location.", "location_id")
        parsed = []
        for i, ln in enumerate(body.lines):
            var = conn.execute(select(variants.c.id).where(variants.c.id == ln.variant_id)).first()
            if var is None:
                raise validation("Variant not found.", f"lines[{i}].variant_id")
            qty = v.quantity(ln.qty, f"lines[{i}].qty", whole=ledger.is_whole_unit(conn, ln.variant_id))
            rate = v.gst_rate(ln.gst_rate, f"lines[{i}].gst_rate") or Decimal("0")
            parsed.append((ln, qty, rate))
        costs = landed_costs([(ln.unit_price_paise, q) for ln, q, _ in parsed],
                             body.transport_paise + body.other_charges_paise)
        gst = body.gst_paise if body.gst_paise is not None else sum(
            round_half_up(Decimal(val) * r / 100) for (_, _, r), (val, _, _) in zip(parsed, costs))
        goods = sum(c[0] for c in costs)
        pay = _payment_values(body)
        try:
            with conn.begin_nested():
                pid = conn.execute(insert(purchases).values(
                    supplier_id=body.supplier_id, location_id=body.location_id, bill_number=body.bill_number,
                    bill_date=body.bill_date, transport_paise=body.transport_paise,
                    other_charges_paise=body.other_charges_paise, gst_paise=gst,
                    total_paise=goods + body.transport_paise + body.other_charges_paise + gst,
                    notes=body.notes, idempotency_key=key, created_by=user.id, **pay,
                ).returning(purchases.c.id)).scalar_one()
        except IntegrityError:
            raise conflict("A purchase with this bill number from this supplier is already recorded.")
        ledger.lock_balances(conn, [(ln.variant_id, body.location_id) for ln, _, _ in parsed])
        for (ln, qty, rate), (val, _share, landed) in zip(parsed, costs):
            plid = conn.execute(insert(purchase_lines).values(
                purchase_id=pid, variant_id=ln.variant_id, qty=qty, unit_price_paise=ln.unit_price_paise,
                gst_rate=rate, line_total_paise=val, landed_unit_cost_paise=landed, created_by=user.id,
            ).returning(purchase_lines.c.id)).scalar_one()
            ledger.receive(conn, user.id, ln.variant_id, body.location_id, qty, landed, "purchase_in", "purchase",
                           "purchase", pid, purchase_line_id=plid)
        if body.draft_id:
            conn.execute(delete(purchase_drafts).where(purchase_drafts.c.id == body.draft_id))
        return purchase_detail(conn, pid)
    return idempotency.run(user, key, "POST /purchases", body.model_dump(mode="json"), work)


@router.get("/purchases")
def list_purchases(from_: date | None = Query(None, alias="from"), to: date | None = None,
                   supplier_id: UUID | None = None, location_id: UUID | None = None,
                   status: Literal["active", "reversed"] | None = None,
                   payment: Literal["paid", "unpaid", "overdue"] | None = None,
                   search: str | None = Query(None, alias="q", description="Bill number or supplier name"),
                   page: Page = Depends(), user: CurrentUser = Depends(current_user)):
    """Bills with their line count, items received, the categories bought, the location, the supplier
    payment and the attached bill. ``payment=overdue``: unpaid and past the due date."""
    q = _list_query(search, from_, to, supplier_id, location_id, status, payment)
    with tx() as conn:
        items, nxt = paginate(conn, q, page, {"bill_date": purchases.c.bill_date, "created_at": purchases.c.created_at},
                              "-created_at", purchases.c.id)
    out = [{**dict(r._mapping), "categories": sorted(c for c in (r.categories or []) if c)} for r in items]
    return respond({"items": out, "next_cursor": nxt, **page.totals()}, user, extra_hidden=PURCHASE_MONEY)


def _list_query(search, from_, to, supplier_id, location_id, status, payment, ids=None):
    ls = _line_stats()
    q = (select(purchases, suppliers.c.name.label("supplier_name"), suppliers.c.gstin.label("supplier_gstin"),
                locations.c.code.label("location_code"), attachments.c.file_name.label("bill_file_name"),
                func.coalesce(ls.c.lines_count, 0).label("lines_count"),
                func.coalesce(ls.c.items_qty, 0).label("items_qty"), ls.c.categories)
         .select_from(purchases.join(suppliers).join(locations, locations.c.id == purchases.c.location_id)
                      .outerjoin(attachments, attachments.c.id == purchases.c.bill_attachment_id)
                      .outerjoin(ls, ls.c.pid == purchases.c.id)))
    if search:
        q = q.where(or_(purchases.c.bill_number.ilike(f"%{search}%"), suppliers.c.name.ilike(f"%{search}%")))
    q = _purchase_filters(q, from_, to, supplier_id, location_id)
    if status:
        q = q.where(purchases.c.status == status)
    if payment == "paid":
        q = q.where(purchases.c.payment_status == "paid")
    elif payment in ("unpaid", "overdue"):
        q = q.where(purchases.c.payment_status == "unpaid", purchases.c.status == "active")
        if payment == "overdue":
            q = q.where(purchases.c.due_date < today_ist())
    if ids:
        q = q.where(purchases.c.id.in_(ids))
    return q


def _line_stats():
    return (select(purchase_lines.c.purchase_id.label("pid"), func.count().label("lines_count"),
                   func.sum(purchase_lines.c.qty).label("items_qty"),
                   func.array_agg(func.distinct(categories.c.name)).label("categories"))
            .select_from(purchase_lines.join(variants, variants.c.id == purchase_lines.c.variant_id)
                         .join(products, products.c.id == variants.c.product_id)
                         .join(categories, categories.c.id == products.c.category_id))
            .group_by(purchase_lines.c.purchase_id).subquery())


def _purchase_filters(q, from_, to, supplier_id, location_id):
    if from_:
        q = q.where(purchases.c.bill_date >= from_)
    if to:
        q = q.where(purchases.c.bill_date <= to)
    if supplier_id:
        q = q.where(purchases.c.supplier_id == supplier_id)
    if location_id:
        q = q.where(purchases.c.location_id == location_id)
    return q


@router.get("/purchases/summary")
def purchases_summary(from_: date | None = Query(None, alias="from"), to: date | None = None,
                      supplier_id: UUID | None = None, location_id: UUID | None = None,
                      user: CurrentUser = Depends(current_user)):
    """Totals for the period (reversed bills left out), the same-length period before it, and the top
    supplier by spend. Money is owner-only; staff get the counts."""
    ls = _line_stats()

    def period(f, t):
        base = (select(func.count().filter(purchases.c.status == "active").label("bills"),
                       func.count().filter(purchases.c.status == "reversed").label("reversed"),
                       func.coalesce(func.sum(purchases.c.total_paise).filter(purchases.c.status == "active"), 0).label("total"),
                       func.coalesce(func.sum(ls.c.items_qty).filter(purchases.c.status == "active"), 0).label("items"),
                       func.count(func.distinct(purchases.c.supplier_id)).filter(purchases.c.status == "active").label("suppliers"))
                .select_from(purchases.outerjoin(ls, ls.c.pid == purchases.c.id)))
        return _purchase_filters(base, f, t, supplier_id, location_id)

    with tx() as conn:
        now = conn.execute(period(from_, to)).one()
        prev_total = None
        if from_ and to:
            days = (to - from_).days + 1
            prev_total = conn.execute(period(from_ - timedelta(days=days), from_ - timedelta(days=1))).one().total
        top_q = _purchase_filters(
            select(suppliers.c.id, suppliers.c.name, func.count().label("bills"), func.sum(purchases.c.total_paise).label("total"))
            .select_from(purchases.join(suppliers)).where(purchases.c.status == "active"),
            from_, to, supplier_id, location_id).group_by(suppliers.c.id, suppliers.c.name)
        top = conn.execute(top_q.order_by(func.sum(purchases.c.total_paise).desc(), suppliers.c.name).limit(1)).first()
        # What is owed now, whatever the dates picked (supplier and location still apply).
        owed = conn.execute(_purchase_filters(
            select(func.count().label("n"), func.coalesce(func.sum(purchases.c.total_paise), 0).label("paise"),
                   func.count().filter(purchases.c.due_date < today_ist()).label("overdue"))
            .where(purchases.c.status == "active", purchases.c.payment_status == "unpaid"),
            None, None, supplier_id, location_id)).one()
    return respond({
        "bills": now.bills, "reversed": now.reversed, "items_qty": now.items, "suppliers": now.suppliers,
        "total_paise": int(now.total), "previous_total_paise": int(prev_total) if prev_total is not None else None,
        "top_supplier": ({"id": top.id, "name": top.name, "bills": top.bills, "total_paise": int(top.total)} if top else None),
        "unpaid_count": owed.n, "unpaid_paise": int(owed.paise), "overdue_count": owed.overdue,
    }, user, extra_hidden=PURCHASE_MONEY | {"previous_total_paise", "unpaid_paise"})


@router.get("/purchases/reorder-lines")
def reorder_lines(variant_ids: list[UUID] = Query(..., max_length=200), location_id: UUID | None = None,
                  user: CurrentUser = Depends(owner_only)):
    """Pre-fill a purchase from stock: for each variant, a suggested quantity (enough to reach twice the
    minimum, at least 1), and the price, GST rate and supplier of its last purchase."""
    from app.tables import stock_balances
    with tx() as conn:
        found = conn.execute(select(variants.c.id, variants.c.sku, variants.c.minimum_level, products.c.name.label("product_name"))
                             .join(products, products.c.id == variants.c.product_id).where(variants.c.id.in_(variant_ids))).fetchall()
        out = []
        for r in found:
            on_hand = Decimal(0)
            if location_id:
                on_hand = conn.execute(select(stock_balances.c.qty_on_hand).where(
                    stock_balances.c.variant_id == r.id, stock_balances.c.location_id == location_id)).scalar() or Decimal(0)
            last = conn.execute(
                select(purchase_lines.c.unit_price_paise, purchase_lines.c.gst_rate, purchases.c.supplier_id)
                .join(purchases, purchases.c.id == purchase_lines.c.purchase_id)
                .where(purchase_lines.c.variant_id == r.id, purchases.c.status == "active")
                .order_by(purchases.c.bill_date.desc(), purchases.c.created_at.desc()).limit(1)).first()
            want = (r.minimum_level * 2 - on_hand) if r.minimum_level is not None else Decimal(1)
            qty = max(want, Decimal(1))
            out.append({"variant_id": r.id, "sku": r.sku, "product_name": r.product_name, "qty_on_hand": str(on_hand),
                        "minimum_level": r.minimum_level, "suggested_qty": str(qty),
                        "last_unit_price_paise": last.unit_price_paise if last else None,
                        "last_gst_rate": last.gst_rate if last else None,
                        "last_supplier_id": last.supplier_id if last else None})
    order = {v: i for i, v in enumerate(variant_ids)}
    out.sort(key=lambda x: order.get(x["variant_id"], 0))
    return respond({"items": out}, user)


@router.post("/purchases/payments")
def record_payments(body: PaymentIn, user: CurrentUser = Depends(owner_only)):
    """Mark one or more unpaid bills as paid, all or none."""
    paid_on = body.paid_on or today_ist()
    if paid_on > today_ist():
        raise validation("The payment date can't be in the future.", "paid_on")
    ids = list(dict.fromkeys(body.purchase_ids))
    with tx() as conn:
        found = conn.execute(select(purchases).where(purchases.c.id.in_(ids)).with_for_update()).fetchall()
        if len(found) != len(ids):
            raise not_found("Purchase")
        bad = [r.bill_number for r in found if r.status != "active" or r.payment_status != "unpaid"]
        if bad:
            raise AppError("conflict", "Only unpaid, active bills can be marked paid.", {"bill_numbers": sorted(bad)})
        early = [r.bill_number for r in found if paid_on < r.bill_date]
        if early:
            raise validation(f"The payment date is before the bill date of {', '.join(sorted(early))}.", "paid_on")
        conn.execute(update(purchases).where(purchases.c.id.in_(ids)).values(
            payment_status="paid", payment_mode=body.payment_mode, paid_on=paid_on, updated_at=func.now()))
        for r in found:
            audit(conn, user.id, "purchase.paid", "purchase", r.id,
                  {"payment_mode": body.payment_mode, "paid_on": paid_on.isoformat()})
    return respond({"paid": len(ids), "paid_on": paid_on}, user)


@router.post("/purchases/{purchase_id}/bill", status_code=201)
def upload_purchase_bill(purchase_id: UUID, file: UploadFile = File(...), user: CurrentUser = Depends(owner_only)):
    """Attach the supplier's bill (PDF or photo). A new upload replaces the link; the old file is kept."""
    data = file.file.read(storage.get_settings().attachment_max_bytes + 1)
    with tx() as conn:
        if conn.execute(select(purchases.c.id).where(purchases.c.id == purchase_id).with_for_update()).first() is None:
            raise not_found("Purchase")
        att = storage.save(conn, user.id, data, file.filename, file.content_type, "purchase_bill",
                           allowed=storage.BILL_TYPES)
        conn.execute(update(purchases).where(purchases.c.id == purchase_id)
                     .values(bill_attachment_id=att["id"], updated_at=func.now()))
        audit(conn, user.id, "purchase.bill_attached", "purchase", purchase_id, {"attachment_id": str(att["id"])})
    return respond({k: att[k] for k in ("id", "file_name", "content_type", "size_bytes", "created_at")}, user, 201)


EXPORT_HEADER = ["Bill date", "Bill number", "Supplier", "Supplier GSTIN", "Received at", "Lines", "Items",
                 "Categories", "Goods (Rs)", "Transport (Rs)", "Other charges (Rs)", "GST (Rs)", "Total (Rs)",
                 "Status", "Payment", "Payment mode", "Paid on", "Due date", "Bill attached"]


def _rupees(paise: int) -> str:
    return f"{Decimal(paise) / 100:.2f}"


@router.get("/exports/purchases")
def export_purchases(from_: date | None = Query(None, alias="from"), to: date | None = None,
                     supplier_id: UUID | None = None, location_id: UUID | None = None,
                     status: Literal["active", "reversed"] | None = None,
                     payment: Literal["paid", "unpaid", "overdue"] | None = None,
                     search: str | None = Query(None, alias="q"),
                     ids: list[UUID] | None = Query(None, description="Only these purchases (selected rows)"),
                     user: CurrentUser = Depends(owner_only)):
    """CSV of the purchases matching the list filters, or of the selected ``ids``. Owner only."""
    q = _list_query(search, from_, to, supplier_id, location_id, status, payment, ids)
    with tx() as conn:
        found = conn.execute(q.order_by(purchases.c.bill_date, purchases.c.bill_number)).fetchall()
        audit(conn, user.id, "purchase.exported", "purchase", None, {"count": len(found), "selected": bool(ids)})
    data = []
    for r in found:
        goods = r.total_paise - r.transport_paise - r.other_charges_paise - r.gst_paise
        data.append([r.bill_date.isoformat(), r.bill_number, r.supplier_name, r.supplier_gstin or "", r.location_code,
                     r.lines_count, str(r.items_qty), "; ".join(sorted(c for c in (r.categories or []) if c)),
                     _rupees(goods), _rupees(r.transport_paise), _rupees(r.other_charges_paise), _rupees(r.gst_paise),
                     _rupees(r.total_paise), "Reversed" if r.status == "reversed" else "Recorded",
                     r.payment_status.capitalize(), (r.payment_mode or "").replace("_", " "),
                     r.paid_on.isoformat() if r.paid_on else "", r.due_date.isoformat() if r.due_date else "",
                     "Yes" if r.bill_attachment_id else "No"])
    stamp = f"{from_ or 'start'}-to-{to or 'today'}" if not ids else f"selected-{today_ist().isoformat()}"
    return _csv(EXPORT_HEADER, data, f"purchases-{stamp}.csv")


# Drafts: an unfinished purchase kept on the server, so it can be finished on any device (owner only).
def _draft_values(body: DraftIn) -> dict:
    if len(json.dumps(body.data)) > DRAFT_MAX_BYTES:
        raise validation("This draft is too large to save.", "data")
    return body.model_dump()


def _draft_out(conn, did) -> dict:
    r = conn.execute(select(purchase_drafts, suppliers.c.name.label("supplier_name"), locations.c.code.label("location_code"))
                     .outerjoin(suppliers, suppliers.c.id == purchase_drafts.c.supplier_id)
                     .outerjoin(locations, locations.c.id == purchase_drafts.c.location_id)
                     .where(purchase_drafts.c.id == did)).first()
    if r is None:
        raise not_found("Draft")
    return dict(r._mapping)


@router.get("/purchase-drafts")
def list_drafts(user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        found = conn.execute(
            select(purchase_drafts.c.id, purchase_drafts.c.bill_number, purchase_drafts.c.bill_date,
                   purchase_drafts.c.total_paise, purchase_drafts.c.lines_count, purchase_drafts.c.updated_at,
                   purchase_drafts.c.created_at, suppliers.c.name.label("supplier_name"), locations.c.code.label("location_code"))
            .outerjoin(suppliers, suppliers.c.id == purchase_drafts.c.supplier_id)
            .outerjoin(locations, locations.c.id == purchase_drafts.c.location_id)
            .order_by(purchase_drafts.c.updated_at.desc()).limit(200)).fetchall()
    return respond({"items": rows(found)}, user)


@router.post("/purchase-drafts", status_code=201)
def create_draft(body: DraftIn, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        did = conn.execute(insert(purchase_drafts).values(**_draft_values(body), created_by=user.id)
                           .returning(purchase_drafts.c.id)).scalar_one()
        return respond(_draft_out(conn, did), user, 201)


@router.get("/purchase-drafts/{draft_id}")
def get_draft(draft_id: UUID, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        return respond(_draft_out(conn, draft_id), user)


@router.put("/purchase-drafts/{draft_id}")
def update_draft(draft_id: UUID, body: DraftIn, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        n = conn.execute(update(purchase_drafts).where(purchase_drafts.c.id == draft_id)
                         .values(**_draft_values(body), updated_at=func.now())).rowcount
        if not n:
            raise not_found("Draft")
        return respond(_draft_out(conn, draft_id), user)


@router.delete("/purchase-drafts/{draft_id}", status_code=204)
def delete_draft(draft_id: UUID, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        conn.execute(delete(purchase_drafts).where(purchase_drafts.c.id == draft_id))
    return Response(status_code=204)


@router.get("/purchases/{purchase_id}")
def get_purchase(purchase_id: UUID, user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        return respond(purchase_detail(conn, purchase_id), user, extra_hidden=PURCHASE_MONEY)


@router.post("/purchases/{purchase_id}/reverse")
def reverse_purchase(purchase_id: UUID, body: ReverseIn, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        p = conn.execute(select(purchases).where(purchases.c.id == purchase_id).with_for_update()).first()
        if p is None:
            raise not_found("Purchase")
        if p.status == "reversed":
            raise conflict("This purchase is already reversed.")
        bs = conn.execute(select(batches).join(purchase_lines, purchase_lines.c.id == batches.c.purchase_line_id)
                          .where(purchase_lines.c.purchase_id == purchase_id)).fetchall()
        ledger.lock_balances(conn, [(b.variant_id, b.location_id) for b in bs])
        reason = f"Purchase reversal: {body.reason}"
        for b in bs:
            ledger.consume_batch(conn, user.id, b.id, b.qty_received, "adjustment", "purchase", purchase_id, reason)
        conn.execute(update(purchases).where(purchases.c.id == purchase_id).values(
            status="reversed", reversed_at=func.now(), reverse_reason=body.reason, updated_at=func.now()))
        audit(conn, user.id, "purchase.reversed", "purchase", purchase_id, {"reason": body.reason})
        out = purchase_detail(conn, purchase_id)
    return respond(out, user)
