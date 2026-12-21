"""Invoices (spec 4.13, 6, 7.1 to 7.3)."""
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import Connection, func, insert, select, update

from app.auth.deps import CurrentUser, current_user, owner_only
from app.core import idempotency, validators as v
from app.core.audit import audit
from app.core.errors import AppError, conflict, forbidden, not_found, validation
from app.core.fy import today_ist
from app.core.money import extend, line_tax, spread
from app.core.pagination import Page, paginate
from app.core.serialize import respond, rows
from app.db import tx
from app.modules import gst_rates
from app.modules.alerts import raise_alert
from app.modules.sales import pdf
from app.modules.sales.numbering import next_number
from app.modules.stock import ledger
from app.tables import (
    categories, credit_notes, customers, invoice_line_batches, invoice_lines, invoices, locations, products, variants,
)

router = APIRouter(tags=["invoices"])


class InvoiceLineIn(BaseModel):
    variant_id: UUID
    qty: str | int
    unit_price_paise: int | None = Field(default=None, ge=0, description="GST-inclusive; defaults to the variant price")
    line_discount_paise: int = Field(default=0, ge=0)
    gift_reason: str | None = Field(default=None, max_length=300)


class InvoiceIn(BaseModel):
    location_id: UUID
    customer_id: UUID | None = None
    place_of_supply_state: str | None = None
    channel: Literal["store", "online_other"] = "store"
    channel_order_ref: str | None = Field(default=None, max_length=100)
    payment_type: Literal["cash", "upi", "card", "cod"]
    payment_status: Literal["paid", "cod_pending"] | None = None
    discount_paise: int = Field(default=0, ge=0)
    coupon_code: str | None = Field(default=None, max_length=60)
    lines: list[InvoiceLineIn] = Field(min_length=1, max_length=200)
    dispatched_at: datetime | None = None


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class DispatchIn(BaseModel):
    dispatched_at: datetime | None = None


class PaymentIn(BaseModel):
    payment_status: Literal["cod_remitted"]
    payment_received_at: datetime | None = None


def create_invoice(conn: Connection, user, body: InvoiceIn, key: str) -> dict:
    # 2. location must be a store or godown that has a GSTIN
    loc = conn.execute(select(locations).where(locations.c.id == body.location_id)).first()
    if loc is None:
        raise validation("Location not found.", "location_id")
    if loc.type not in ("store", "godown") or not loc.active:
        raise validation("Invoices can only be made at an active store or godown.", "location_id")
    if not loc.gstin:
        raise conflict(f"Location {loc.code} has no GSTIN, so it cannot issue invoices.")

    cust = None
    if body.customer_id:
        cust = conn.execute(select(customers.c.id, customers.c.state_code)
                            .where(customers.c.id == body.customer_id)).first()
        if cust is None:
            raise validation("Customer not found.", "customer_id")

    # Place of supply (6.4): delivery sales use the delivery state; walk-ins use the store's state.
    delivery = body.channel != "store" or body.payment_type == "cod"
    pos = v.state_code(body.place_of_supply_state, "place_of_supply_state")
    if delivery and not pos:
        pos = cust.state_code if cust and cust.state_code else None
        if not pos:
            raise validation("Place of supply (delivery state) is required for a delivery sale.",
                             "place_of_supply_state")
    pos = pos or loc.state_code
    intra = pos == loc.state_code

    expected_status = "cod_pending" if body.payment_type == "cod" else "paid"
    if body.payment_status and body.payment_status != expected_status:
        raise validation(f"Payment type {body.payment_type} must start as {expected_status}.", "payment_status")

    # 3. products need HSN and GST rate; parse lines
    vids = list({ln.variant_id for ln in body.lines})
    info = {r.id: r for r in conn.execute(
        select(variants.c.id, variants.c.sku, variants.c.status, variants.c.selling_price_paise,
               products.c.name, products.c.hsn_code, products.c.gst_rate, products.c.category_id,
               categories.c.qty_unit,
               categories.c.code.label("category_code"))
        .join(products, products.c.id == variants.c.product_id)
        .join(categories, categories.c.id == products.c.category_id)
        .where(variants.c.id.in_(vids)))}
    missing_tax, parsed = [], []
    for i, ln in enumerate(body.lines):
        r = info.get(ln.variant_id)
        if r is None:
            raise validation("Variant not found.", f"lines[{i}].variant_id")
        if r.status != "active":
            raise validation(f"{r.sku} is archived and cannot be sold.", f"lines[{i}].variant_id")
        if not r.hsn_code:
            missing_tax.append({"variant_id": str(r.id), "sku": r.sku, "product": r.name, "missing": "hsn_code"})
        qty = v.quantity(ln.qty, f"lines[{i}].qty", whole=r.qty_unit != "metre")
        unit = r.selling_price_paise if ln.unit_price_paise is None else ln.unit_price_paise
        if unit == 0 and not (ln.gift_reason and ln.gift_reason.strip()):
            raise validation("A zero price is allowed only for a gift, with a reason.", f"lines[{i}].gift_reason")
        gross = extend(unit, qty)
        if ln.line_discount_paise > gross:
            raise validation("Line discount is more than the line value.", f"lines[{i}].line_discount_paise")
        parsed.append((ln, r, qty, unit, gross))
    # 6.2 invoice discount spread by line value, remainder on the largest line
    weights = [g - ln.line_discount_paise for ln, _, _, _, g in parsed]
    if body.discount_paise > sum(weights):
        raise validation("Invoice discount is more than the invoice value.", "discount_paise")
    shares = spread(body.discount_paise, weights) if body.discount_paise else [0] * len(parsed)

    # GST rate per line from the rate rules in effect today (threshold tested per piece).
    inv_date = today_ist()
    rates = []
    for (ln, r, qty, unit, gross), share in zip(parsed, shares):
        after = Decimal(gross - ln.line_discount_paise - share) / qty
        res = gst_rates.resolve(conn, r.category_id, r.hsn_code, r.gst_rate, inv_date, Decimal(unit), after)
        if res.rate is None and r.hsn_code:
            missing_tax.append({"variant_id": str(r.id), "sku": r.sku, "product": r.name, "missing": "gst_rate"})
        rates.append(res)
    if missing_tax:
        raise conflict("Some products have no HSN code or GST rate and cannot be invoiced.", missing_tax)

    # 4. stock for every line, all or nothing (locks balance rows in a fixed order)
    needs: dict[tuple, Decimal] = defaultdict(Decimal)
    for ln, _, qty, _, _ in parsed:
        needs[(ln.variant_id, body.location_id)] += qty
    ledger.require_available(conn, needs)

    # 7. tax and totals
    computed = []
    for (ln, r, qty, unit, gross), share, res in zip(parsed, shares, rates):
        t = line_tax(gross - ln.line_discount_paise - share, res.rate, intra)
        computed.append(t)
    totals = {k: sum(t[k] for t in computed) for k in ("taxable_paise", "cgst_paise", "sgst_paise", "igst_paise",
                                                         "line_total_paise")}
    subtotal = sum(p[4] for p in parsed)
    discount = sum(ln.line_discount_paise for ln, *_ in parsed) + body.discount_paise

    # 5. number, taken last so the series row is locked only briefly
    number, fy = next_number(conn, "INV", inv_date)

    # 8. invoice and lines; 6. FIFO consumption per line
    inv_id = conn.execute(insert(invoices).values(
        invoice_number=number, financial_year=fy, invoice_date=inv_date, location_id=body.location_id,
        customer_id=body.customer_id, channel=body.channel, channel_order_ref=body.channel_order_ref,
        place_of_supply_state=pos, seller_gstin=loc.gstin, coupon_code=body.coupon_code, payment_type=body.payment_type,
        payment_status=expected_status, payment_received_at=func.now() if expected_status == "paid" else None,
        subtotal_paise=subtotal, discount_paise=discount, taxable_paise=totals["taxable_paise"],
        cgst_paise=totals["cgst_paise"], sgst_paise=totals["sgst_paise"], igst_paise=totals["igst_paise"],
        total_paise=totals["line_total_paise"], idempotency_key=key, dispatched_at=body.dispatched_at,
        created_by=user.id,
    ).returning(invoices.c.id)).scalar_one()
    total_qty = Decimal(0)
    for no, ((ln, r, qty, unit, gross), share, t, res) in enumerate(zip(parsed, shares, computed, rates), 1):
        parts = ledger.consume_fifo(conn, user.id, ln.variant_id, body.location_id, qty, "sale_out", "invoice", inv_id)
        cost = sum(extend(p.unit_cost_paise, p.qty) for p in parts)
        line_id = conn.execute(insert(invoice_lines).values(
            invoice_id=inv_id, line_no=no, variant_id=ln.variant_id, product_name_snapshot=r.name,
            sku_snapshot=r.sku, hsn_code=r.hsn_code, gst_rate=res.rate, gst_rate_rule_id=res.rule_id,
            rate_test_value_paise=res.test_value_paise, qty=qty, unit_price_paise=unit,
            line_discount_paise=ln.line_discount_paise, invoice_discount_share_paise=share,
            gift_reason=ln.gift_reason, cost_paise=cost, batch_id=parts[0].batch_id, created_by=user.id, **t,
        ).returning(invoice_lines.c.id)).scalar_one()
        for p in parts:
            conn.execute(insert(invoice_line_batches).values(
                invoice_line_id=line_id, batch_id=p.batch_id, qty=p.qty, unit_cost_paise=p.unit_cost_paise,
                created_by=user.id))
        total_qty += qty

    # 9. new order alert for the owner
    raise_alert(conn, "new_order", f"invoice:{inv_id}",
                f"New {body.channel} order {number}: {len(parsed)} line(s), {total_qty} item(s).",
                {"invoice_id": inv_id, "invoice_number": number, "channel": body.channel, "location": loc.code,
                 "items": [{"sku": r.sku, "qty": q} for _, r, q, _, _ in parsed], "quantity": total_qty,
                 "value_paise": totals["line_total_paise"]})
    return invoice_detail(conn, inv_id)


def invoice_detail(conn: Connection, invoice_id) -> dict:
    inv = conn.execute(select(invoices, locations.c.code.label("location_code"),
                              locations.c.state_code.label("location_state"),
                              customers.c.name.label("customer_name"))
                       .join(locations, locations.c.id == invoices.c.location_id)
                       .outerjoin(customers, customers.c.id == invoices.c.customer_id)
                       .where(invoices.c.id == invoice_id)).first()
    if inv is None:
        raise not_found("Invoice")
    out = dict(inv._mapping)
    lines = rows(conn.execute(select(invoice_lines).where(invoice_lines.c.invoice_id == invoice_id)
                              .order_by(invoice_lines.c.line_no)))
    for ln in lines:
        ln["margin_paise"] = ln["taxable_paise"] - ln["cost_paise"]
    out["lines"] = lines
    out["cost_paise"] = sum(ln["cost_paise"] for ln in lines)
    out["margin_paise"] = out["taxable_paise"] - out["cost_paise"]
    cns = rows(conn.execute(select(credit_notes.c.id, credit_notes.c.credit_note_number, credit_notes.c.credit_note_date,
                                   credit_notes.c.total_paise, credit_notes.c.reason_code)
                            .where(credit_notes.c.invoice_id == invoice_id).order_by(credit_notes.c.created_at)))
    out["credit_notes"] = cns
    out["credited_paise"] = sum(c["total_paise"] for c in cns)
    out["amount_due_paise"] = 0 if out["status"] == "cancelled" or out["payment_status"] != "cod_pending" else \
        out["total_paise"] - out["credited_paise"]
    return out


@router.post("/invoices", status_code=201)
def create_invoice_ep(body: InvoiceIn, user: CurrentUser = Depends(current_user),
                      key: str = Depends(idempotency.required_key)):
    return idempotency.run(user, key, "POST /invoices", body.model_dump(mode="json"),
                           lambda conn: create_invoice(conn, user, body, key))


@router.get("/invoices")
def list_invoices(from_: date | None = Query(None, alias="from"), to: date | None = None,
                  location_id: UUID | None = None, status: Literal["issued", "cancelled"] | None = None,
                  payment_status: Literal["paid", "cod_pending", "cod_remitted", "marketplace_settled"] | None = None,
                  customer_id: UUID | None = None, created_by: UUID | None = None,
                  scope: Literal["mine", "all"] | None = None, page: Page = Depends(),
                  user: CurrentUser = Depends(current_user)):
    q = select(invoices, locations.c.code.label("location_code")).join(locations, locations.c.id == invoices.c.location_id)
    # Staff see only their own invoices unless they ask for all (they may view all, without cost).
    if (scope or ("all" if user.is_owner else "mine")) == "mine":
        q = q.where(invoices.c.created_by == user.id)
    if created_by:
        q = q.where(invoices.c.created_by == created_by)
    if from_:
        q = q.where(invoices.c.invoice_date >= from_)
    if to:
        q = q.where(invoices.c.invoice_date <= to)
    if location_id:
        q = q.where(invoices.c.location_id == location_id)
    if status:
        q = q.where(invoices.c.status == status)
    if payment_status:
        q = q.where(invoices.c.payment_status == payment_status)
    if customer_id:
        q = q.where(invoices.c.customer_id == customer_id)
    with tx() as conn:
        items, nxt = paginate(conn, q, page, {"created_at": invoices.c.created_at, "invoice_date": invoices.c.invoice_date,
                                              "total_paise": invoices.c.total_paise}, "-created_at", invoices.c.id)
    return respond({"items": rows(items), "next_cursor": nxt}, user)


@router.get("/invoices/{invoice_id}")
def get_invoice(invoice_id: UUID, user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        return respond(invoice_detail(conn, invoice_id), user)


@router.get("/invoices/{invoice_id}/pdf")
def invoice_pdf(invoice_id: UUID, user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        inv = invoice_detail(conn, invoice_id)
    meta = [("Invoice number", inv["invoice_number"]), ("Invoice date", inv["invoice_date"].strftime("%d-%m-%Y")),
            ("Place of supply", pdf.state_label(inv["place_of_supply_state"])),
            ("Customer", inv["customer_name"] or "Walk-in customer"),
            ("Payment", f"{inv['payment_type']} ({inv['payment_status']})")]
    if inv["coupon_code"]:
        meta.append(("Coupon", inv["coupon_code"]))
    lines = [{"name": ln["product_name_snapshot"], "sku": ln["sku_snapshot"], "hsn_code": ln["hsn_code"],
              "qty": ln["qty"], "unit_price_paise": ln["unit_price_paise"],
              "discount_paise": ln["line_discount_paise"] + ln["invoice_discount_share_paise"],
              "taxable_paise": ln["taxable_paise"], "gst_rate": ln["gst_rate"], "cgst_paise": ln["cgst_paise"],
              "sgst_paise": ln["sgst_paise"], "igst_paise": ln["igst_paise"], "total_paise": ln["line_total_paise"]}
             for ln in inv["lines"]]
    body = pdf.render("Tax Invoice", inv["invoice_number"], meta, lines,
                      inv["place_of_supply_state"] == inv["location_state"],
                      {**inv, "total_paise": inv["total_paise"]}, inv["seller_gstin"],
                      "CANCELLED" if inv["status"] == "cancelled" else None)
    return Response(body, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{inv["invoice_number"]}.pdf"'})


def _lock_invoice(conn: Connection, invoice_id):
    inv = conn.execute(select(invoices).where(invoices.c.id == invoice_id).with_for_update()).first()
    if inv is None:
        raise not_found("Invoice")
    return inv


@router.post("/invoices/{invoice_id}/cancel")
def cancel_invoice(invoice_id: UUID, body: CancelIn, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        inv = _lock_invoice(conn, invoice_id)
        if inv.status == "cancelled":
            raise conflict("This invoice is already cancelled.")
        if conn.execute(select(func.count()).where(credit_notes.c.invoice_id == invoice_id)).scalar():
            raise conflict("This invoice has credit notes; issue a credit note for the rest instead of cancelling.")
        parts = conn.execute(select(invoice_line_batches, invoice_lines.c.variant_id)
                             .join(invoice_lines, invoice_lines.c.id == invoice_line_batches.c.invoice_line_id)
                             .where(invoice_lines.c.invoice_id == invoice_id)).fetchall()
        ledger.lock_balances(conn, [(p.variant_id, inv.location_id) for p in parts])
        for p in parts:
            left = p.qty - p.qty_returned
            if left > 0:
                ledger.restore_to_batch(conn, user.id, p.batch_id, left, "cancel_reversal", "invoice", invoice_id)
        conn.execute(update(invoices).where(invoices.c.id == invoice_id).values(
            status="cancelled", cancelled_at=func.now(), cancel_reason=body.reason, updated_at=func.now()))
        audit(conn, user.id, "invoice.cancelled", "invoice", invoice_id,
              {"invoice_number": inv.invoice_number, "reason": body.reason})
        out = invoice_detail(conn, invoice_id)
    return respond(out, user)


@router.post("/invoices/{invoice_id}/dispatch")
def dispatch_invoice(invoice_id: UUID, body: DispatchIn, user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        inv = _lock_invoice(conn, invoice_id)
        if inv.status == "cancelled":
            raise conflict("This invoice is cancelled.")
        if inv.dispatched_at is not None:
            raise conflict("This invoice is already dispatched.")
        conn.execute(update(invoices).where(invoices.c.id == invoice_id).values(
            dispatched_at=body.dispatched_at or func.now(), updated_at=func.now()))
        audit(conn, user.id, "invoice.dispatched", "invoice", invoice_id)
        out = invoice_detail(conn, invoice_id)
    return respond(out, user)


@router.post("/invoices/{invoice_id}/payment")
def record_payment(invoice_id: UUID, body: PaymentIn, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        inv = _lock_invoice(conn, invoice_id)
        if inv.status == "cancelled":
            raise conflict("A cancelled invoice cannot be paid.")
        if inv.payment_status != "cod_pending":
            raise conflict(f"Payment status {inv.payment_status} cannot change to {body.payment_status}.")
        conn.execute(update(invoices).where(invoices.c.id == invoice_id).values(
            payment_status=body.payment_status, payment_received_at=body.payment_received_at or func.now(),
            updated_at=func.now()))
        audit(conn, user.id, "invoice.payment_recorded", "invoice", invoice_id, {"status": body.payment_status})
        out = invoice_detail(conn, invoice_id)
    return respond(out, user)
