"""GST filings: the returns filed each month, what was paid, and the documents (docs/gst-filings-design.md).

Owner only. One entry per month (G-1, G-2). GST paid is not an expense, so filings stay out of Expenses and profit;
only the late fee and interest is a cost, and it is kept as an expense in the category tagged ``gst_late_fee`` (G-4).
Nothing is deleted (G-5): changes need a reason and are audited, and a replaced document is kept as an earlier version.
"""

import hashlib
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import Connection, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.auth.deps import CurrentUser, owner_only
from app.core import idempotency
from app.core import validators as v
from app.core.audit import audit
from app.core.errors import conflict, not_found, validation
from app.core.fy import financial_year, fy_bounds, today_ist
from app.core.serialize import jsonable, respond
from app.db import tx
from app.modules import storage
from app.tables import GST_DOCUMENT_KINDS, attachments, expense_categories, expenses, gst_filing_documents, gst_filings

router = APIRouter(tags=["gst filings"])

LATE_FEE_CODE = "gst_late_fee"
LATE_FEE_NAME = "GST late fee and interest"
FILING_FIELDS = (
    "gstr1_filed_on",
    "gstr1_arn",
    "gstr3b_filed_on",
    "gstr3b_arn",
    "tax_paid_paise",
    "cgst_paise",
    "sgst_paise",
    "igst_paise",
    "paid_on",
    "challan_number",
    "late_fee_paise",
    "notes",
)


class FilingFields(BaseModel):
    gstr1_filed_on: date | None = None
    gstr1_arn: str | None = Field(default=None, max_length=40)
    gstr3b_filed_on: date | None = None
    gstr3b_arn: str | None = Field(default=None, max_length=40)
    tax_paid_paise: int = Field(default=0, ge=0, description="GST paid in cash for the month")
    cgst_paise: int | None = Field(default=None, ge=0)
    sgst_paise: int | None = Field(default=None, ge=0)
    igst_paise: int | None = Field(default=None, ge=0)
    paid_on: date | None = None
    challan_number: str | None = Field(default=None, max_length=40, description="CPIN or CIN")
    late_fee_paise: int = Field(default=0, ge=0, description="Late fee and interest together")
    notes: str | None = Field(default=None, max_length=2000)


class FilingIn(FilingFields):
    period: str = Field(description="YYYY-MM")


class FilingPatch(FilingFields):
    reason: str = Field(min_length=1, max_length=500, description="Why the entry is changed (G-5)")


def _period(text: str) -> date:
    v.period(text)
    start = date(int(text[:4]), int(text[5:7]), 1)
    if start > today_ist().replace(day=1):
        raise validation("This month has not started yet.", "period")
    return start


def _label(start: date) -> str:
    return start.strftime("%B %Y")


def _clean(values: dict, start: date) -> dict:
    """Check one entry's fields against each other and its month; return them tidied."""
    out = dict(values)
    for k in ("gstr1_arn", "gstr3b_arn", "challan_number", "notes"):
        if isinstance(out.get(k), str):
            out[k] = out[k].strip() or None
    for k in ("gstr1_arn", "gstr3b_arn", "challan_number"):
        if out.get(k):
            out[k] = out[k].upper()
    today = today_ist()
    for k in ("gstr1_filed_on", "gstr3b_filed_on", "paid_on"):
        d = out.get(k)
        if d is not None and not (start <= d <= today):
            raise validation(f"The date must be between 1 {_label(start)} and today.", k)
    for ret in ("gstr1", "gstr3b"):
        if out.get(f"{ret}_arn") and out.get(f"{ret}_filed_on") is None:
            raise validation("Give the date this return was filed.", f"{ret}_filed_on")
    split = [out.get(k) for k in ("cgst_paise", "sgst_paise", "igst_paise")]
    if any(x is not None for x in split) and sum(x or 0 for x in split) != out["tax_paid_paise"]:
        raise validation("CGST, SGST and IGST must add up to the tax paid.", "cgst_paise")
    if (out["tax_paid_paise"] > 0 or out["late_fee_paise"] > 0) and out.get("paid_on") is None:
        raise validation("Give the date the tax was paid.", "paid_on")
    return out


def _late_fee_category(conn: Connection, user_id):
    """The category tagged gst_late_fee. An untagged one with the usual name gets the tag; otherwise it is made."""
    c = conn.execute(select(expense_categories).where(expense_categories.c.system_code == LATE_FEE_CODE)).first()
    if c is not None:
        return c
    c = conn.execute(
        select(expense_categories)
        .where(
            expense_categories.c.type == "expense",
            func.lower(func.btrim(expense_categories.c.name)) == LATE_FEE_NAME.lower(),
        )
        .order_by(expense_categories.c.created_at)
        .limit(1)
        .with_for_update()
    ).first()
    if c is not None:
        return conn.execute(
            update(expense_categories)
            .where(expense_categories.c.id == c.id)
            .values(system_code=LATE_FEE_CODE, updated_at=func.now())
            .returning(expense_categories)
        ).first()
    return conn.execute(
        insert(expense_categories)
        .values(
            name=LATE_FEE_NAME,
            type="expense",
            scope="business",
            cost_kind="direct",
            system_code=LATE_FEE_CODE,
            created_by=user_id,
        )
        .returning(expense_categories)
    ).first()


def _sync_late_fee(conn: Connection, user_id, filing, reason: str | None):
    """Make the late-fee expense match the entry (G-4). Returns the expense id, or None when there is no late fee."""
    note = f"Late fee and interest, GST returns for {_label(filing.period)}"
    if filing.late_fee_expense_id is None:
        if filing.late_fee_paise == 0:
            return None
        cat = _late_fee_category(conn, user_id)
        e = conn.execute(
            insert(expenses)
            .values(
                category_id=cat.id,
                expense_date=filing.paid_on,
                amount_paise=filing.late_fee_paise,
                gst_paise=0,
                total_paise=filing.late_fee_paise,
                scope="business",
                vendor_name="GST portal",
                notes=note,
                created_by=user_id,
            )
            .returning(expenses.c.id)
        ).scalar_one()
        audit(
            conn,
            user_id,
            "expense.created_from_gst_filing",
            "expense",
            e,
            {"filing_id": str(filing.id), "amount_paise": filing.late_fee_paise},
        )
        return e
    cur = conn.execute(select(expenses).where(expenses.c.id == filing.late_fee_expense_id).with_for_update()).first()
    if filing.late_fee_paise == 0:
        raise conflict(
            "The late fee is already saved as an expense, so it cannot go back to ₹0 here. Correct it in Expenses."
        )
    want = {
        "amount_paise": filing.late_fee_paise,
        "total_paise": filing.late_fee_paise + cur.gst_paise,
        "expense_date": filing.paid_on,
    }
    changed = {k: x for k, x in want.items() if getattr(cur, k) != x}
    if changed:
        conn.execute(update(expenses).where(expenses.c.id == cur.id).values(**changed, updated_at=func.now()))
        audit(
            conn,
            user_id,
            "expense.updated",
            "expense",
            cur.id,
            jsonable(
                {
                    "before": {k: getattr(cur, k) for k in changed},
                    "after": changed,
                    "reason": f"Changed on the GST filing for {_label(filing.period)}: {reason}",
                }
            ),
        )
    return cur.id


def _filing(conn: Connection, start: date, lock: bool = False):
    q = select(gst_filings).where(gst_filings.c.period == start)
    return conn.execute(q.with_for_update() if lock else q).first()


def _status(f) -> str:
    if f is None:
        return "not_recorded"
    filed = (f.gstr1_filed_on is not None) + (f.gstr3b_filed_on is not None)
    return ("not_filed", "partly_filed", "filed")[filed]


def _documents(conn: Connection, filing_id) -> list[dict]:
    rs = conn.execute(
        select(gst_filing_documents, attachments.c.file_name, attachments.c.content_type, attachments.c.size_bytes)
        .join(attachments, attachments.c.id == gst_filing_documents.c.attachment_id)
        .where(gst_filing_documents.c.filing_id == filing_id)
        .order_by(gst_filing_documents.c.created_at)
    ).all()
    return [
        {
            k: r._mapping[k]
            for k in (
                "id",
                "kind",
                "attachment_id",
                "file_name",
                "content_type",
                "size_bytes",
                "created_at",
                "replaced_by_id",
                "replaced_reason",
                "replaced_at",
            )
        }
        for r in rs
    ]


def _out(conn: Connection, f) -> dict:
    return {
        **f._mapping,
        "period": f.period.strftime("%Y-%m"),
        "status": _status(f),
        "documents": _documents(conn, f.id),
    }


@router.get("/gst-filings")
def list_filings(
    fy: str | None = Query(None, pattern=r"^\d{4}-\d{2}$", description="2026-27; default this year"),
    user: CurrentUser = Depends(owner_only),
):
    """The financial year's twelve months, April to March, with each month's entry if there is one."""
    fy = fy or financial_year(today_ist())
    first, last = fy_bounds(fy)
    this_month = today_ist().replace(day=1)
    with tx() as conn:
        found = {
            r.period: r
            for r in conn.execute(select(gst_filings).where(gst_filings.c.period.between(first, last))).all()
        }
        counts = dict(
            conn.execute(
                select(gst_filing_documents.c.filing_id, func.count())
                .where(gst_filing_documents.c.replaced_by_id.is_(None))
                .group_by(gst_filing_documents.c.filing_id)
            ).all()
        )
    months = []
    for i in range(12):
        start = date(first.year + (3 + i) // 12, (3 + i) % 12 + 1, 1)
        f = found.get(start)
        months.append(
            {
                "period": start.strftime("%Y-%m"),
                "started": start <= this_month,
                "status": _status(f),
                "id": f.id if f else None,
                "tax_paid_paise": f.tax_paid_paise if f else None,
                "late_fee_paise": f.late_fee_paise if f else None,
                "documents_count": counts.get(f.id, 0) if f else 0,
            }
        )
    return respond({"fy": fy, "months": months}, user)


@router.get("/gst-filings/{period}")
def get_filing(period: str, user: CurrentUser = Depends(owner_only)):
    """One month. ``filing`` is null when nothing is recorded yet."""
    v.period(period)
    start = date(int(period[:4]), int(period[5:7]), 1)
    with tx() as conn:
        f = _filing(conn, start)
        return respond({"period": period, "filing": _out(conn, f) if f else None}, user)


@router.post("/gst-filings", status_code=201)
def create_filing(
    body: FilingIn, user: CurrentUser = Depends(owner_only), key: str = Depends(idempotency.required_key)
):
    start = _period(body.period)
    values = _clean(body.model_dump(include=set(FILING_FIELDS)), start)

    def work(conn):
        try:
            with conn.begin_nested():
                f = conn.execute(
                    insert(gst_filings)
                    .values(
                        period=start,
                        **values,
                        idempotency_key=key,
                        created_by=user.id,
                    )
                    .returning(gst_filings)
                ).first()
        except IntegrityError:
            raise conflict(f"{_label(start)} is already recorded; change it instead.") from None
        e = _sync_late_fee(conn, user.id, f, None)
        if e is not None:
            f = conn.execute(
                update(gst_filings).where(gst_filings.c.id == f.id).values(late_fee_expense_id=e).returning(gst_filings)
            ).first()
        audit(conn, user.id, "gst_filing.created", "gst_filing", f.id, jsonable({"period": body.period, **values}))
        return _out(conn, f)

    return idempotency.run(user, key, "POST /gst-filings", body.model_dump(mode="json"), work)


@router.patch("/gst-filings/{period}")
def patch_filing(period: str, body: FilingPatch, user: CurrentUser = Depends(owner_only)):
    """Change an entry. Every field is sent, as on the form; a reason is required (G-5)."""
    v.period(period)
    start = date(int(period[:4]), int(period[5:7]), 1)
    values = _clean(body.model_dump(include=set(FILING_FIELDS)), start)
    with tx() as conn:
        cur = _filing(conn, start, lock=True)
        if cur is None:
            raise not_found("GST filing")
        changed = {k: x for k, x in values.items() if getattr(cur, k) != x}
        if not changed:
            return respond(_out(conn, cur), user)
        f = conn.execute(
            update(gst_filings)
            .where(gst_filings.c.id == cur.id)
            .values(**changed, updated_at=func.now())
            .returning(gst_filings)
        ).first()
        e = _sync_late_fee(conn, user.id, f, body.reason)
        if e != f.late_fee_expense_id:
            f = conn.execute(
                update(gst_filings).where(gst_filings.c.id == f.id).values(late_fee_expense_id=e).returning(gst_filings)
            ).first()
        audit(
            conn,
            user.id,
            "gst_filing.updated",
            "gst_filing",
            f.id,
            jsonable(
                {"before": {k: getattr(cur, k) for k in changed}, "after": changed, "reason": body.reason.strip()}
            ),
        )
        return respond(_out(conn, f), user)


def _read(file: UploadFile) -> bytes:
    return file.file.read(storage.get_settings().attachment_max_bytes + 1)


@router.post("/gst-filings/{period}/documents", status_code=201)
def add_document(
    period: str,
    kind: str = Form(...),
    file: UploadFile = File(...),
    user: CurrentUser = Depends(owner_only),
    key: str = Depends(idempotency.required_key),
):
    """Add a filed return, challan or other file, labelled with ``kind``."""
    v.period(period)
    if kind not in GST_DOCUMENT_KINDS:
        raise validation(f"kind must be one of {', '.join(GST_DOCUMENT_KINDS)}.", "kind")
    start = date(int(period[:4]), int(period[5:7]), 1)
    data = _read(file)

    def work(conn):
        f = _filing(conn, start, lock=True)
        if f is None:
            raise not_found("GST filing")
        att = storage.save(
            conn, user.id, data, file.filename, file.content_type, "gst_filing", allowed=storage.BILL_TYPES
        )
        d = conn.execute(
            insert(gst_filing_documents)
            .values(
                filing_id=f.id,
                kind=kind,
                attachment_id=att["id"],
                created_by=user.id,
            )
            .returning(gst_filing_documents.c.id)
        ).scalar_one()
        audit(
            conn,
            user.id,
            "gst_filing.document_added",
            "gst_filing",
            f.id,
            {"document_id": str(d), "kind": kind, "attachment_id": str(att["id"])},
        )
        return _out(conn, f)

    payload = {"period": period, "kind": kind, "sha256": hashlib.sha256(data).hexdigest()}
    return idempotency.run(user, key, f"POST /gst-filings/{period}/documents", payload, work)


@router.post("/gst-filings/{period}/documents/{document_id}/replace", status_code=201)
def replace_document(
    period: str,
    document_id: UUID,
    reason: str = Form(..., min_length=1, max_length=500),
    file: UploadFile = File(...),
    user: CurrentUser = Depends(owner_only),
    key: str = Depends(idempotency.required_key),
):
    """Replace a wrong file. The old one is kept as an earlier version, with the reason (G-5)."""
    v.period(period)
    start = date(int(period[:4]), int(period[5:7]), 1)
    if not reason.strip():
        raise validation("Give a reason.", "reason")
    data = _read(file)

    def work(conn):
        f = _filing(conn, start, lock=True)
        if f is None:
            raise not_found("GST filing")
        old = conn.execute(
            select(gst_filing_documents)
            .where(gst_filing_documents.c.id == document_id, gst_filing_documents.c.filing_id == f.id)
            .with_for_update()
        ).first()
        if old is None:
            raise not_found("Document")
        if old.replaced_by_id is not None:
            raise conflict("This file was already replaced.")
        att = storage.save(
            conn, user.id, data, file.filename, file.content_type, "gst_filing", allowed=storage.BILL_TYPES
        )
        new = conn.execute(
            insert(gst_filing_documents)
            .values(
                filing_id=f.id,
                kind=old.kind,
                attachment_id=att["id"],
                created_by=user.id,
            )
            .returning(gst_filing_documents.c.id)
        ).scalar_one()
        conn.execute(
            update(gst_filing_documents)
            .where(gst_filing_documents.c.id == old.id)
            .values(replaced_by_id=new, replaced_reason=reason.strip(), replaced_at=func.now(), updated_at=func.now())
        )
        audit(
            conn,
            user.id,
            "gst_filing.document_replaced",
            "gst_filing",
            f.id,
            {"old_document_id": str(old.id), "new_document_id": str(new), "reason": reason.strip()},
        )
        return _out(conn, f)

    payload = {"document_id": str(document_id), "reason": reason, "sha256": hashlib.sha256(data).hexdigest()}
    return idempotency.run(user, key, f"POST /gst-filings/{period}/documents/replace", payload, work)
