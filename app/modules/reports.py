"""Staff daily summary, CA exports and backup status (spec 9.6)."""
import csv
import io
import re
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import func, select

from app.auth.deps import CurrentUser, current_user, owner_only
from app.core.errors import forbidden, validation
from app.core.fy import fy_bounds, today_ist
from app.core.serialize import respond, rows
from app.db import tx
from app.tables import (
    backup_runs, categories, credit_notes, customers, invoice_lines, invoices, locations, products, variants,
)

router = APIRouter(tags=["reports"])


def rupees(paise: int) -> str:
    """Plain decimal rupees for spreadsheets: 315000 -> '3150.00' (no thousands separators)."""
    sign = "-" if paise < 0 else ""
    p = abs(int(paise))
    return f"{sign}{p // 100}.{p % 100:02d}"


@router.get("/me/daily-summary")
def daily_summary(date_: date | None = Query(None, alias="date"), user_id: UUID | None = None,
                  user: CurrentUser = Depends(current_user)):
    d = date_ or today_ist()
    target = user_id or user.id
    if target != user.id and not user.is_owner:
        raise forbidden("Staff can see only their own summary.")
    base = (invoices.c.created_by == target, invoices.c.invoice_date == d, invoices.c.status == "issued")
    with tx() as conn:
        n = conn.execute(select(func.count()).select_from(invoices).where(*base)).scalar()
        by_cat = conn.execute(
            select(categories.c.code, func.sum(invoice_lines.c.qty))
            .select_from(invoice_lines).join(invoices, invoices.c.id == invoice_lines.c.invoice_id)
            .join(variants, variants.c.id == invoice_lines.c.variant_id)
            .join(products, products.c.id == variants.c.product_id)
            .join(categories, categories.c.id == products.c.category_id)
            .where(*base).group_by(categories.c.code)).all()
    total = sum((q for _, q in by_cat), start=0)
    return respond({"date": d, "user_id": target, "items_sent": str(total) if by_cat else "0.000",
                    "invoices_created": n, "total_items_by_category": {c: str(q) for c, q in by_cat}}, user)


def _fy(fy: str) -> tuple[date, date]:
    if not re.fullmatch(r"\d{4}-\d{2}", fy or "") or int(fy[5:]) != (int(fy[:4]) + 1) % 100:
        raise validation("fy must look like 2026-27.", "fy")
    return fy_bounds(fy)


def _csv(header: list[str], data: list[list], filename: str) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(data)
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/exports/invoices")
def export_invoices(fy: str, format: Literal["csv"] = "csv", user: CurrentUser = Depends(owner_only)):
    start, end = _fy(fy)
    with tx() as conn:
        rs = conn.execute(
            select(invoices, locations.c.code.label("location_code"),
                   customers.c.name.label("customer_name"), customers.c.state_code.label("customer_state"))
            .join(locations, locations.c.id == invoices.c.location_id)
            .outerjoin(customers, customers.c.id == invoices.c.customer_id)
            .where(invoices.c.invoice_date >= start, invoices.c.invoice_date <= end)
            .order_by(invoices.c.invoice_number)).fetchall()
    header = ["invoice_number", "invoice_date", "location", "gstin", "channel", "customer_name", "customer_state",
              "place_of_supply", "taxable_value", "cgst", "sgst", "igst", "total", "status", "payment_type",
              "payment_status", "cancel_reason"]
    data = [[r.invoice_number, r.invoice_date.isoformat(), r.location_code, r.seller_gstin, r.channel, r.customer_name or "",
             r.customer_state or "", r.place_of_supply_state, rupees(r.taxable_paise), rupees(r.cgst_paise),
             rupees(r.sgst_paise), rupees(r.igst_paise), rupees(r.total_paise), r.status, r.payment_type,
             r.payment_status, r.cancel_reason or ""] for r in rs]
    return _csv(header, data, f"invoices-{fy}.csv")


@router.get("/exports/credit-notes")
def export_credit_notes(fy: str, format: Literal["csv"] = "csv", user: CurrentUser = Depends(owner_only)):
    start, end = _fy(fy)
    with tx() as conn:
        rs = conn.execute(
            select(credit_notes, invoices.c.invoice_number, invoices.c.invoice_date, invoices.c.place_of_supply_state)
            .join(invoices, invoices.c.id == credit_notes.c.invoice_id)
            .where(credit_notes.c.credit_note_date >= start, credit_notes.c.credit_note_date <= end)
            .order_by(credit_notes.c.credit_note_number)).fetchall()
    header = ["credit_note_number", "credit_note_date", "invoice_number", "invoice_date", "place_of_supply",
              "reason_code", "taxable_value", "cgst", "sgst", "igst", "total"]
    data = [[r.credit_note_number, r.credit_note_date.isoformat(), r.invoice_number, r.invoice_date.isoformat(),
             r.place_of_supply_state, r.reason_code, rupees(r.taxable_paise), rupees(r.cgst_paise),
             rupees(r.sgst_paise), rupees(r.igst_paise), rupees(r.total_paise)] for r in rs]
    return _csv(header, data, f"credit-notes-{fy}.csv")


@router.get("/admin/backups")
def backups(user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        rs = rows(conn.execute(select(backup_runs).order_by(backup_runs.c.started_at.desc()).limit(30)))
    last_backup = next((r for r in rs if r["kind"] == "backup"), None)
    last_verify = next((r for r in rs if r["kind"] == "verify"), None)
    return respond({"last_backup": last_backup, "last_verify": last_verify, "recent": rs}, user)
