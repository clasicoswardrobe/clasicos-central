"""Credit notes: returns and after-sale discounts (spec 4.14, 7.5, 7.7).

Amounts for a return are prorated from the original line on the cumulative returned
quantity, so the credit notes for a fully returned line add up to exactly the line's
taxable value and tax, and GST reverses correctly.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import Connection, func, insert, or_, select, update

from app.auth.deps import CurrentUser, current_user, owner_only
from app.core import idempotency
from app.core import validators as v
from app.core.audit import audit
from app.core.errors import conflict, not_found, validation
from app.core.fy import today_ist
from app.core.money import extend, line_tax, prorate
from app.core.pagination import Page, paginate
from app.core.serialize import respond, rows
from app.db import tx
from app.modules.finance import sales_ledger
from app.modules.locations import damaged_location
from app.modules.sales import pdf
from app.modules.sales.numbering import next_number
from app.modules.stock import ledger
from app.tables import (
    categories,
    credit_note_lines,
    credit_notes,
    invoice_line_batches,
    invoice_lines,
    invoices,
    locations,
    products,
    variants,
)

router = APIRouter(tags=["credit notes"])

Reason = Literal[
    "size_issue",
    "damaged_in_transit",
    "defective",
    "colour_mismatch",
    "not_as_described",
    "customer_changed_mind",
    "delivery_failed",
    "other",
]
COMPONENTS = ("taxable_paise", "cgst_paise", "sgst_paise", "igst_paise", "total_paise")


class CreditLineIn(BaseModel):
    invoice_line_id: UUID
    qty: str | int | None = None
    resellable: bool | None = None
    discount_paise: int | None = Field(default=None, gt=0, description="After-sale discount (GST-inclusive), no stock")
    reason_code: Reason
    reason_text: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _kind(self):
        if self.discount_paise is not None:
            if self.qty not in (None, 0, "0"):
                raise ValueError("A line is either a return (qty) or a discount (discount_paise), not both.")
        else:
            if self.qty in (None, 0, "0"):
                raise ValueError("qty is required for a return line.")
            if self.resellable is None:
                raise ValueError("resellable is required for a return line.")
        return self


class CreditNoteIn(BaseModel):
    lines: list[CreditLineIn] = Field(min_length=1, max_length=200)
    reason_code: Reason | None = None
    reason_text: str | None = Field(default=None, max_length=500)


def create_credit_note(conn: Connection, user, invoice_id, body: CreditNoteIn, key: str) -> dict:
    inv = conn.execute(
        select(invoices, locations.c.state_code.label("loc_state"))
        .join(locations, locations.c.id == invoices.c.location_id)
        .where(invoices.c.id == invoice_id)
        .with_for_update(of=invoices)
    ).first()
    if inv is None:
        raise not_found("Invoice")
    if inv.status == "cancelled":
        raise conflict("A cancelled invoice cannot be returned.")
    intra = inv.place_of_supply_state == inv.loc_state

    lines = {
        r.id: r
        for r in conn.execute(
            select(invoice_lines, categories.c.qty_unit)
            .join(variants, variants.c.id == invoice_lines.c.variant_id)
            .join(products, products.c.id == variants.c.product_id)
            .join(categories, categories.c.id == products.c.category_id)
            .where(invoice_lines.c.invoice_id == invoice_id)
        )
    }
    prev = defaultdict(lambda: {"ret_qty": Decimal(0), **{c: 0 for c in COMPONENTS}, "ret": {c: 0 for c in COMPONENTS}})
    for r in conn.execute(select(credit_note_lines).where(credit_note_lines.c.invoice_line_id.in_(list(lines)))):
        p = prev[r.invoice_line_id]
        for c in COMPONENTS:
            p[c] += getattr(r, c)
            if r.kind == "return":
                p["ret"][c] += getattr(r, c)
        if r.kind == "return":
            p["ret_qty"] += r.qty

    # Validate and compute each line.
    planned = []
    asked_qty: dict[UUID, Decimal] = defaultdict(Decimal)
    asked_amt: dict[UUID, int] = defaultdict(int)
    over = []
    for i, ln in enumerate(body.lines):
        il = lines.get(ln.invoice_line_id)
        if il is None:
            raise validation("This line is not on the invoice.", f"lines[{i}].invoice_line_id")
        p = prev[il.id]
        remaining_value = il.line_total_paise - p["total_paise"] - asked_amt[il.id]
        if ln.discount_paise is not None:
            if ln.discount_paise > remaining_value:
                raise conflict(
                    "The discount is more than what is left to credit on the line.",
                    [{"invoice_line_id": str(il.id), "available_paise": remaining_value}],
                )
            t = line_tax(ln.discount_paise, il.gst_rate, intra)
            amounts = {
                "taxable_paise": t["taxable_paise"],
                "cgst_paise": t["cgst_paise"],
                "sgst_paise": t["sgst_paise"],
                "igst_paise": t["igst_paise"],
                "total_paise": ln.discount_paise,
            }
            planned.append((ln, il, Decimal(0), amounts))
            asked_amt[il.id] += ln.discount_paise
            continue
        qty = v.quantity(ln.qty, f"lines[{i}].qty", whole=il.qty_unit != "metre")
        before = p["ret_qty"] + asked_qty[il.id]
        cum = before + qty
        if cum > il.qty:
            over.append(
                {
                    "invoice_line_id": str(il.id),
                    "sku": il.sku_snapshot,
                    "sold": str(il.qty),
                    "already_returned": str(before),
                    "requested": str(qty),
                }
            )
            continue
        # Prorate on cumulative quantity: cum share of the line minus what returns already credited.
        prior_ret = p["ret"]
        extra = {c: 0 for c in COMPONENTS}
        if asked_qty[il.id]:
            for pl in planned:
                if pl[1].id == il.id and pl[2] > 0:
                    for c in COMPONENTS:
                        extra[c] += pl[3][c]
        total = prorate(il.line_total_paise, cum, il.qty) - prior_ret["total_paise"] - extra["total_paise"]
        taxable = prorate(il.taxable_paise, cum, il.qty) - prior_ret["taxable_paise"] - extra["taxable_paise"]
        if total > remaining_value:  # earlier discounts already credited part of the line
            total = max(remaining_value, 0)
            t = line_tax(total, il.gst_rate, intra)
            amounts = {c: t[c] for c in ("taxable_paise", "cgst_paise", "sgst_paise", "igst_paise")}
        else:
            tax = total - taxable
            if intra:
                cg_cum = prorate(il.cgst_paise, cum, il.qty) if cum != il.qty else il.cgst_paise
                cgst = cg_cum - prior_ret["cgst_paise"] - extra["cgst_paise"]
                cgst = min(max(cgst, 0), tax)
                amounts = {"taxable_paise": taxable, "cgst_paise": cgst, "sgst_paise": tax - cgst, "igst_paise": 0}
            else:
                amounts = {"taxable_paise": taxable, "cgst_paise": 0, "sgst_paise": 0, "igst_paise": tax}
        amounts["total_paise"] = total
        planned.append((ln, il, qty, amounts))
        asked_qty[il.id] += qty
        asked_amt[il.id] += total
    if over:
        raise conflict("Cannot return more than was sold.", over)

    # Work out which batches the returned stock goes back to (newest part of the sale first).
    dmg = None
    pairs = set()
    alloc = []  # (plan_index, ilb_row, qty)
    ilb_left: dict[UUID, Decimal] = {}
    for idx, (ln, il, qty, _) in enumerate(planned):
        if qty <= 0:
            continue
        parts = conn.execute(
            select(invoice_line_batches)
            .where(invoice_line_batches.c.invoice_line_id == il.id)
            .order_by(invoice_line_batches.c.created_at.desc(), invoice_line_batches.c.id.desc())
            .with_for_update()
        ).fetchall()
        need = qty
        for part in parts:
            left = ilb_left.setdefault(part.id, part.qty - part.qty_returned)
            if need <= 0 or left <= 0:
                continue
            take = min(need, left)
            ilb_left[part.id] = left - take
            alloc.append((idx, part, take))
            need -= take
        if ln.resellable:
            pairs.add((il.variant_id, inv.location_id))
        else:
            dmg = dmg or damaged_location(conn)
            pairs.add((il.variant_id, dmg["id"]))
    ledger.lock_balances(conn, pairs)

    cn_date = today_ist()
    number, fy = next_number(conn, "CN", cn_date)
    totals = {c: sum(pl[3][c] for pl in planned) for c in COMPONENTS}
    head_reason = body.reason_code or planned[0][0].reason_code
    head_text = body.reason_text or planned[0][0].reason_text
    cn_id = conn.execute(
        insert(credit_notes)
        .values(
            credit_note_number=number,
            financial_year=fy,
            credit_note_date=cn_date,
            invoice_id=invoice_id,
            reason_code=head_reason,
            reason_text=head_text,
            subtotal_paise=totals["total_paise"],
            **totals,
            idempotency_key=key,
            created_by=user.id,
        )
        .returning(credit_notes.c.id)
    ).scalar_one()

    for idx, (ln, il, qty, amounts) in enumerate(planned):
        cost = 0
        for a_idx, part, take in alloc:
            if a_idx != idx:
                continue
            cost += extend(part.unit_cost_paise, take)
            if ln.resellable:
                ledger.restore_to_batch(
                    conn, user.id, part.batch_id, take, "return_in", "credit_note", cn_id, ln.reason_text
                )
            else:
                src = conn.execute(select(variants.c.id).where(variants.c.id == il.variant_id)).scalar_one()
                ledger.receive(
                    conn,
                    user.id,
                    src,
                    dmg["id"],
                    take,
                    part.unit_cost_paise,
                    "return_damaged",
                    "return_damaged",
                    "credit_note",
                    cn_id,
                    ln.reason_text,
                    source_batch_id=part.batch_id,
                )
            conn.execute(
                update(invoice_line_batches)
                .where(invoice_line_batches.c.id == part.id)
                .values(qty_returned=invoice_line_batches.c.qty_returned + take, updated_at=func.now())
            )
        conn.execute(
            insert(credit_note_lines).values(
                credit_note_id=cn_id,
                invoice_line_id=il.id,
                variant_id=il.variant_id,
                kind="discount" if ln.discount_paise is not None else "return",
                qty=qty,
                resellable=ln.resellable if ln.discount_paise is None else None,
                reason_code=ln.reason_code,
                reason_text=ln.reason_text,
                cost_paise=cost,
                created_by=user.id,
                **amounts,
            )
        )
    sales_ledger.write_credit_note_rows(conn, cn_id, user.id)  # same transaction (1b, spec 4.1)
    audit(
        conn,
        user.id,
        "credit_note.created",
        "credit_note",
        cn_id,
        {"invoice_id": str(invoice_id), "number": number, "total_paise": totals["total_paise"]},
    )
    return credit_note_detail(conn, cn_id)


def credit_note_detail(conn: Connection, cn_id) -> dict:
    cn = conn.execute(
        select(
            credit_notes,
            invoices.c.invoice_number,
            invoices.c.invoice_date,
            invoices.c.place_of_supply_state,
            invoices.c.created_by.label("invoice_created_by"),
            locations.c.state_code.label("location_state"),
            invoices.c.seller_gstin.label("gstin"),
        )
        .join(invoices, invoices.c.id == credit_notes.c.invoice_id)
        .join(locations, locations.c.id == invoices.c.location_id)
        .where(credit_notes.c.id == cn_id)
    ).first()
    if cn is None:
        raise not_found("Credit note")
    out = dict(cn._mapping)
    out["lines"] = rows(
        conn.execute(
            select(
                credit_note_lines,
                invoice_lines.c.sku_snapshot,
                invoice_lines.c.product_name_snapshot,
                invoice_lines.c.hsn_code,
                invoice_lines.c.gst_rate,
            )
            .join(invoice_lines, invoice_lines.c.id == credit_note_lines.c.invoice_line_id)
            .where(credit_note_lines.c.credit_note_id == cn_id)
            .order_by(credit_note_lines.c.created_at, credit_note_lines.c.id)
        )
    )
    return out


@router.post("/invoices/{invoice_id}/credit-notes", status_code=201)
def create_credit_note_ep(
    invoice_id: UUID,
    body: CreditNoteIn,
    user: CurrentUser = Depends(owner_only),
    key: str = Depends(idempotency.required_key),
):
    return idempotency.run(
        user,
        key,
        f"POST /invoices/{invoice_id}/credit-notes",
        body.model_dump(mode="json"),
        lambda conn: create_credit_note(conn, user, invoice_id, body, key),
    )


@router.post("/invoices/{invoice_id}/credit-notes/preview")
def preview_credit_note(invoice_id: UUID, body: CreditNoteIn, user: CurrentUser = Depends(owner_only)):
    """The credit note as it would be saved now, so the return screen shows the credit total
    before the owner confirms. It runs the real calculation inside a savepoint and rolls it back:
    nothing is written and no number is used."""
    import uuid as _uuid

    with tx() as conn:
        sp = conn.begin_nested()
        try:
            out = create_credit_note(conn, user, invoice_id, body, f"preview-{_uuid.uuid4()}")
        finally:
            sp.rollback()
    out.pop("id", None)
    out["credit_note_number"] = None
    return respond(out, user)


@router.get("/credit-notes")
def list_credit_notes(
    from_: date | None = Query(None, alias="from"),
    to: date | None = None,
    invoice_id: UUID | None = None,
    search: str | None = Query(None, alias="q", description="Credit note or invoice number"),
    page: Page = Depends(),
    user: CurrentUser = Depends(current_user),
):
    q = select(credit_notes, invoices.c.invoice_number).join(invoices, invoices.c.id == credit_notes.c.invoice_id)
    if search:
        q = q.where(
            or_(credit_notes.c.credit_note_number.ilike(f"%{search}%"), invoices.c.invoice_number.ilike(f"%{search}%"))
        )
    if not user.is_owner:
        q = q.where(invoices.c.created_by == user.id)
    if from_:
        q = q.where(credit_notes.c.credit_note_date >= from_)
    if to:
        q = q.where(credit_notes.c.credit_note_date <= to)
    if invoice_id:
        q = q.where(credit_notes.c.invoice_id == invoice_id)
    with tx() as conn:
        items, nxt = paginate(
            conn, q, page, {"created_at": credit_notes.c.created_at}, "-created_at", credit_notes.c.id
        )
    return respond({"items": rows(items), "next_cursor": nxt, **page.totals()}, user)


@router.get("/credit-notes/{cn_id}")
def get_credit_note(cn_id: UUID, user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        return respond(credit_note_detail(conn, cn_id), user)


@router.get("/credit-notes/{cn_id}/pdf")
def credit_note_pdf(cn_id: UUID, user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        cn = credit_note_detail(conn, cn_id)
    meta = [
        ("Credit note number", cn["credit_note_number"]),
        ("Date", cn["credit_note_date"].strftime("%d-%m-%Y")),
        ("Against invoice", f"{cn['invoice_number']} dated {cn['invoice_date'].strftime('%d-%m-%Y')}"),
        ("Place of supply", pdf.state_label(cn["place_of_supply_state"])),
        ("Reason", cn["reason_code"].replace("_", " ") + (f" - {cn['reason_text']}" if cn["reason_text"] else "")),
    ]
    lines = [
        {
            "name": ln["product_name_snapshot"] + (" (discount)" if ln["kind"] == "discount" else ""),
            "sku": ln["sku_snapshot"],
            "hsn_code": ln["hsn_code"],
            "qty": ln["qty"],
            "unit_price_paise": 0,
            "discount_paise": 0,
            "taxable_paise": ln["taxable_paise"],
            "gst_rate": ln["gst_rate"],
            "cgst_paise": ln["cgst_paise"],
            "sgst_paise": ln["sgst_paise"],
            "igst_paise": ln["igst_paise"],
            "total_paise": ln["total_paise"],
        }
        for ln in cn["lines"]
    ]
    body = pdf.render(
        "Credit Note",
        cn["credit_note_number"],
        meta,
        lines,
        cn["place_of_supply_state"] == cn["location_state"],
        cn,
        cn["gstin"],
    )
    return Response(
        body,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{cn["credit_note_number"]}.pdf"'},
    )
