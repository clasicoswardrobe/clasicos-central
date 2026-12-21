"""Suppliers and purchases (spec 4.7, 4.8). Each purchase line creates a batch and a
purchase_in movement at its landed unit cost."""
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import Connection, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.auth.deps import CurrentUser, current_user, owner_only
from app.core import idempotency, validators as v
from app.core.audit import audit
from app.core.crypto import decrypt_str, encrypt_str
from app.core.errors import conflict, not_found, validation
from app.core.money import extend, round_half_up, spread
from app.core.pagination import Page, paginate
from app.core.serialize import PURCHASE_MONEY, respond, rows
from app.db import tx
from app.modules.locations import get_location
from app.modules.stock import ledger
from app.tables import batches, purchase_lines, purchases, suppliers, variants

router = APIRouter(tags=["purchasing"])


# ---------------------------------------------------------------- suppliers

class SupplierIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    gstin: str | None = None
    state_code: str | None = None
    phone: str | None = None


class SupplierPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    gstin: str | None = None
    state_code: str | None = None
    phone: str | None = None
    active: bool | None = None


def _supplier_out(r) -> dict:
    d = dict(r._mapping)
    d["phone"] = decrypt_str(d.pop("phone_encrypted", None))
    return d


@router.get("/suppliers")
def list_suppliers(user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        r = conn.execute(select(suppliers).order_by(suppliers.c.name)).fetchall()
    return respond({"items": [_supplier_out(x) for x in r], "next_cursor": None}, user)


@router.post("/suppliers", status_code=201)
def create_supplier(body: SupplierIn, user: CurrentUser = Depends(owner_only)):
    gstin = v.gstin(body.gstin)
    state = v.state_code(body.state_code) or (gstin[:2] if gstin else None)
    with tx() as conn:
        r = conn.execute(insert(suppliers).values(
            name=body.name, gstin=gstin, state_code=state, phone_encrypted=encrypt_str(v.phone(body.phone)),
            created_by=user.id).returning(suppliers)).first()
    return respond(_supplier_out(r), user, 201)


@router.patch("/suppliers/{supplier_id}")
def patch_supplier(supplier_id: UUID, body: SupplierPatch, user: CurrentUser = Depends(owner_only)):
    values = body.model_dump(exclude_unset=True)
    if "gstin" in values:
        values["gstin"] = v.gstin(values["gstin"])
    if "state_code" in values:
        values["state_code"] = v.state_code(values["state_code"])
    if "phone" in values:
        values["phone_encrypted"] = encrypt_str(v.phone(values.pop("phone")))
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


class ReverseIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


def landed_costs(lines: list[tuple[int, Decimal]], charges: int) -> list[tuple[int, int, int]]:
    """For each (unit_price, qty): (line_value, charge_share, landed_unit_cost).
    Transport and other charges are shared by line value; landed cost excludes GST."""
    values = [extend(p, q) for p, q in lines]
    shares = spread(charges, values) if sum(values) > 0 else spread(charges, [1] * len(values))
    return [(val, sh, round_half_up(Decimal(val + sh) / q)) for (p, q), val, sh in zip(lines, values, shares)]


def purchase_detail(conn: Connection, purchase_id) -> dict:
    p = conn.execute(select(purchases).where(purchases.c.id == purchase_id)).first()
    if p is None:
        raise not_found("Purchase")
    out = dict(p._mapping)
    out["lines"] = rows(conn.execute(
        select(purchase_lines, variants.c.sku, batches.c.id.label("batch_id"), batches.c.qty_remaining)
        .join(variants, variants.c.id == purchase_lines.c.variant_id)
        .outerjoin(batches, batches.c.purchase_line_id == purchase_lines.c.id)
        .where(purchase_lines.c.purchase_id == purchase_id).order_by(purchase_lines.c.created_at, purchase_lines.c.id)))
    return out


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
        try:
            with conn.begin_nested():
                pid = conn.execute(insert(purchases).values(
                    supplier_id=body.supplier_id, location_id=body.location_id, bill_number=body.bill_number,
                    bill_date=body.bill_date, transport_paise=body.transport_paise,
                    other_charges_paise=body.other_charges_paise, gst_paise=gst,
                    total_paise=goods + body.transport_paise + body.other_charges_paise + gst,
                    notes=body.notes, idempotency_key=key, created_by=user.id,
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
        return purchase_detail(conn, pid)
    return idempotency.run(user, key, "POST /purchases", body.model_dump(mode="json"), work)


@router.get("/purchases")
def list_purchases(from_: date | None = Query(None, alias="from"), to: date | None = None,
                   supplier_id: UUID | None = None, location_id: UUID | None = None, page: Page = Depends(),
                   user: CurrentUser = Depends(current_user)):
    q = select(purchases, suppliers.c.name.label("supplier_name")).join(suppliers)
    if from_:
        q = q.where(purchases.c.bill_date >= from_)
    if to:
        q = q.where(purchases.c.bill_date <= to)
    if supplier_id:
        q = q.where(purchases.c.supplier_id == supplier_id)
    if location_id:
        q = q.where(purchases.c.location_id == location_id)
    with tx() as conn:
        items, nxt = paginate(conn, q, page, {"bill_date": purchases.c.bill_date, "created_at": purchases.c.created_at},
                              "-created_at", purchases.c.id)
    return respond({"items": rows(items), "next_cursor": nxt}, user, extra_hidden=PURCHASE_MONEY)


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
