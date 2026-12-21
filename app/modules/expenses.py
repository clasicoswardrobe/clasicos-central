"""Expense and income categories, expenses and bill attachments (spec 4.16). Owner only."""
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import Connection, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.auth.deps import CurrentUser, owner_only
from app.core import idempotency
from app.core.audit import audit
from app.core.errors import conflict, not_found, validation
from app.core.fy import today_ist
from app.core.pagination import Page, paginate
from app.core.serialize import jsonable, respond, rows
from app.db import tx
from app.modules import storage
from app.tables import CHANNELS, attachments, expense_categories, expenses, locations

router = APIRouter(tags=["expenses"])

Scope = Literal["channel", "store", "business"]
Channel = Literal["store", "shopify", "meesho", "amazon", "myntra", "online_other"]


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    type: Literal["expense", "income"] = "expense"
    scope: Scope = "business"
    channel: Channel | None = None
    cost_kind: Literal["direct", "shared"] = "direct"
    is_marketing: bool = False


class CategoryPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    scope: Scope | None = None
    channel: Channel | None = None
    cost_kind: Literal["direct", "shared"] | None = None
    is_marketing: bool | None = None
    active: bool | None = None


class ExpenseIn(BaseModel):
    category_id: UUID
    expense_date: date
    amount_paise: int = Field(gt=0, description="Before GST")
    gst_paise: int = Field(default=0, ge=0)
    scope: Scope | None = None
    channel: Channel | None = None
    location_id: UUID | None = None
    shared_rule_code: str | None = Field(default=None, max_length=60)
    vendor_name: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)


class ExpensePatch(BaseModel):
    category_id: UUID | None = None
    expense_date: date | None = None
    amount_paise: int | None = Field(default=None, gt=0)
    gst_paise: int | None = Field(default=None, ge=0)
    scope: Scope | None = None
    channel: Channel | None = None
    location_id: UUID | None = None
    shared_rule_code: str | None = None
    vendor_name: str | None = None
    notes: str | None = None
    reason: str | None = Field(default=None, max_length=500, description="Required to change the amount of an older expense")


def _check_scope(scope: str, channel: str | None, location_id) -> None:
    if scope == "channel" and not channel:
        raise validation("A channel is needed when scope is channel.", "channel")
    if scope == "store" and not location_id:
        raise validation("A location is needed when scope is store.", "location_id")


@router.get("/expense-categories")
def list_categories(type: Literal["expense", "income"] | None = None, user: CurrentUser = Depends(owner_only)):
    q = select(expense_categories).order_by(expense_categories.c.type, expense_categories.c.name)
    if type:
        q = q.where(expense_categories.c.type == type)
    with tx() as conn:
        items = rows(conn.execute(q))
    return respond({"items": items, "next_cursor": None, "total_estimate": len(items), "total_is_capped": False}, user)


@router.post("/expense-categories", status_code=201)
def create_category(body: CategoryIn, user: CurrentUser = Depends(owner_only)):
    if body.scope == "channel" and not body.channel:
        raise validation("A channel is needed when scope is channel.", "channel")
    try:
        with tx() as conn:
            r = conn.execute(insert(expense_categories).values(**body.model_dump(), created_by=user.id)
                             .returning(expense_categories)).first()
    except IntegrityError:
        raise conflict("A category with that name and type already exists.")
    return respond(r._mapping, user, 201)


@router.patch("/expense-categories/{cid}")
def patch_category(cid: UUID, body: CategoryPatch, user: CurrentUser = Depends(owner_only)):
    values = body.model_dump(exclude_unset=True)
    with tx() as conn:
        cur = conn.execute(select(expense_categories).where(expense_categories.c.id == cid).with_for_update()).first()
        if cur is None:
            raise not_found("Expense category")
        scope = values.get("scope", cur.scope)
        if scope == "channel" and not values.get("channel", cur.channel):
            raise validation("A channel is needed when scope is channel.", "channel")
        r = conn.execute(update(expense_categories).where(expense_categories.c.id == cid)
                         .values(**values, updated_at=func.now()).returning(expense_categories)).first()
    return respond(r._mapping, user)


def _category(conn: Connection, cid):
    c = conn.execute(select(expense_categories).where(expense_categories.c.id == cid)).first()
    if c is None:
        raise validation("Expense category not found.", "category_id")
    return c


@router.post("/expenses", status_code=201)
def create_expense(body: ExpenseIn, user: CurrentUser = Depends(owner_only),
                   key: str = Depends(idempotency.required_key)):
    def work(conn):
        cat = _category(conn, body.category_id)
        if not cat.active:
            raise conflict("This category is inactive.")
        scope = body.scope or cat.scope
        channel = body.channel or cat.channel
        _check_scope(scope, channel, body.location_id)
        if body.location_id and conn.execute(select(locations.c.id).where(locations.c.id == body.location_id)).first() is None:
            raise validation("Location not found.", "location_id")
        r = conn.execute(insert(expenses).values(
            category_id=cat.id, expense_date=body.expense_date, amount_paise=body.amount_paise, gst_paise=body.gst_paise,
            total_paise=body.amount_paise + body.gst_paise, scope=scope, channel=channel,
            location_id=body.location_id, shared_rule_code=body.shared_rule_code, vendor_name=body.vendor_name,
            notes=body.notes, idempotency_key=key, created_by=user.id,
        ).returning(expenses)).first()
        return {**r._mapping, "category_type": cat.type}
    return idempotency.run(user, key, "POST /expenses", body.model_dump(mode="json"), work)


@router.get("/expenses")
def list_expenses(from_: date | None = Query(None, alias="from"), to: date | None = None,
                  category_id: UUID | None = None, scope: Scope | None = None, page: Page = Depends(),
                  user: CurrentUser = Depends(owner_only)):
    q = select(expenses, expense_categories.c.name.label("category_name"), expense_categories.c.type.label("category_type")) \
        .join(expense_categories, expense_categories.c.id == expenses.c.category_id)
    if from_:
        q = q.where(expenses.c.expense_date >= from_)
    if to:
        q = q.where(expenses.c.expense_date <= to)
    if category_id:
        q = q.where(expenses.c.category_id == category_id)
    if scope:
        q = q.where(expenses.c.scope == scope)
    with tx() as conn:
        items, nxt = paginate(conn, q, page, {"expense_date": expenses.c.expense_date, "created_at": expenses.c.created_at},
                              "-expense_date", expenses.c.id)
    return respond({"items": rows(items), "next_cursor": nxt, **page.totals()}, user)


def _expense(conn, eid, lock=False):
    q = select(expenses).where(expenses.c.id == eid)
    r = conn.execute(q.with_for_update() if lock else q).first()
    if r is None:
        raise not_found("Expense")
    return r


@router.get("/expenses/{eid}")
def get_expense(eid: UUID, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        return respond(_expense(conn, eid)._mapping, user)


@router.patch("/expenses/{eid}")
def patch_expense(eid: UUID, body: ExpensePatch, user: CurrentUser = Depends(owner_only)):
    values = body.model_dump(exclude_unset=True)
    reason = values.pop("reason", None)
    with tx() as conn:
        cur = _expense(conn, eid, lock=True)
        month_start = today_ist().replace(day=1)
        amount_change = any(k in values and values[k] != getattr(cur, k) for k in ("amount_paise", "gst_paise"))
        if amount_change and cur.expense_date < month_start and not reason:
            raise conflict("This expense is from an earlier month; give a reason to change its amount.")
        if "category_id" in values:
            _category(conn, values["category_id"])
        _check_scope(values.get("scope", cur.scope), values.get("channel", cur.channel),
                     values.get("location_id", cur.location_id))
        if amount_change:
            values["total_paise"] = values.get("amount_paise", cur.amount_paise) + values.get("gst_paise", cur.gst_paise)
        before = {k: getattr(cur, k) for k in values if k != "total_paise"}
        r = conn.execute(update(expenses).where(expenses.c.id == eid).values(**values, updated_at=func.now())
                         .returning(expenses)).first()
        audit(conn, user.id, "expense.updated", "expense", eid,
              jsonable({"before": before, "after": {k: values[k] for k in before}, "reason": reason}))
    return respond(r._mapping, user)


@router.post("/expenses/{eid}/attachments", status_code=201)
def upload_bill(eid: UUID, file: UploadFile = File(...), user: CurrentUser = Depends(owner_only)):
    data = file.file.read(storage.get_settings().attachment_max_bytes + 1)
    with tx() as conn:
        _expense(conn, eid, lock=True)
        att = storage.save(conn, user.id, data, file.filename, file.content_type, "expense_bill",
                           allowed=storage.BILL_TYPES)
        conn.execute(update(expenses).where(expenses.c.id == eid).values(bill_attachment_id=att["id"],
                                                                         updated_at=func.now()))
        audit(conn, user.id, "expense.bill_attached", "expense", eid, {"attachment_id": str(att["id"])})
    return respond({k: att[k] for k in ("id", "file_name", "content_type", "size_bytes", "sha256", "created_at")},
                   user, 201)


@router.get("/attachments/{aid}")
def download_attachment(aid: UUID, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        meta, data = storage.load(conn, aid)
    return Response(data, media_type=meta["content_type"],
                    headers={"Content-Disposition": f'attachment; filename="{meta["file_name"]}"'})
