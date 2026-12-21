"""Monthly stock counts (spec 4.18, 7.4) and write-offs (4.17, 5.6)."""
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import Connection, and_, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.auth.deps import CurrentUser, current_user, owner_only
from app.core import idempotency, validators as v
from app.core.audit import audit
from app.core.errors import conflict, not_found, validation
from app.core.money import extend
from app.core.pagination import Page, paginate
from app.core.serialize import respond, rows
from app.db import tx
from app.modules.catalogue import get_variant
from app.modules.locations import get_location
from app.modules.stock import ledger
from app.tables import (
    COUNT_REASONS, categories, count_lines, counts, locations, products, stock_balances, variants, write_offs,
)

router = APIRouter(tags=["counts and write-offs"])

CountReason = Literal["damaged", "lost", "miscount", "found", "other"]

# Staff enter counts blind (Phase 2, 4.5): the system figure and anything that reveals it is never
# sent to them. The server still uses it at submit.
COUNT_SYSTEM = ("system_qty", "system_qty_now", "system_qty_at_submit", "gap_qty", "qty_on_hand")


def count_respond(data, user, status: int = 200):
    return respond(data, user, status, extra_hidden=COUNT_SYSTEM)


# ---------------------------------------------------------------- counts

class CountIn(BaseModel):
    location_id: UUID
    period: str


class CountLineIn(BaseModel):
    variant_id: UUID
    counted_qty: str | int


class SubmitReason(BaseModel):
    variant_id: UUID
    reason: CountReason


class SubmitIn(BaseModel):
    lines: list[SubmitReason] = []


def count_detail(conn: Connection, count_id) -> dict:
    c = conn.execute(select(counts, locations.c.code.label("location_code"))
                     .join(locations, locations.c.id == counts.c.location_id).where(counts.c.id == count_id)).first()
    if c is None:
        raise not_found("Count")
    out = dict(c._mapping)
    live = func.coalesce(select(stock_balances.c.qty_on_hand).where(
        stock_balances.c.variant_id == count_lines.c.variant_id,
        stock_balances.c.location_id == c.location_id).scalar_subquery(), 0)
    lines = rows(conn.execute(
        select(count_lines, variants.c.sku, products.c.name.label("product_name"), live.label("system_qty_now"))
        .join(variants, variants.c.id == count_lines.c.variant_id)
        .join(products, products.c.id == variants.c.product_id)
        .where(count_lines.c.count_id == count_id).order_by(variants.c.sku)))
    for ln in lines:
        ln["system_qty"] = ln["system_qty_at_submit"] if c.status == "submitted" else ln["system_qty_now"]
        if c.status == "open":
            ln["gap_qty"] = ln["counted_qty"] - ln["system_qty_now"]
    out["lines"] = lines
    counted = {ln["variant_id"] for ln in lines}
    out["not_counted"] = [] if c.status == "submitted" else [
        dict(r._mapping) for r in conn.execute(
            select(stock_balances.c.variant_id, variants.c.sku, stock_balances.c.qty_on_hand)
            .join(variants, variants.c.id == stock_balances.c.variant_id)
            .where(stock_balances.c.location_id == c.location_id, stock_balances.c.qty_on_hand > 0)
            .order_by(variants.c.sku)) if r.variant_id not in counted]
    return out


@router.post("/counts", status_code=201)
def open_count(body: CountIn, user: CurrentUser = Depends(current_user)):
    period = v.period(body.period)
    with tx() as conn:
        get_location(conn, body.location_id)
        new = conn.execute(pg_insert(counts).values(
            location_id=body.location_id, period=period, opened_by=user.id, created_by=user.id,
        ).on_conflict_do_nothing().returning(counts.c.id)).scalar()
        if new is None:
            cid = conn.execute(select(counts.c.id).where(counts.c.location_id == body.location_id,
                                                         counts.c.period == period)).scalar_one()
            return count_respond(count_detail(conn, cid), user, 200)
        out = count_detail(conn, new)
    return count_respond(out, user, 201)


@router.get("/counts")
def list_counts(location_id: UUID | None = None, status: Literal["open", "submitted"] | None = None,
                page: Page = Depends(), user: CurrentUser = Depends(current_user)):
    q = select(counts, locations.c.code.label("location_code")).join(locations, locations.c.id == counts.c.location_id)
    if location_id:
        q = q.where(counts.c.location_id == location_id)
    if status:
        q = q.where(counts.c.status == status)
    with tx() as conn:
        items, nxt = paginate(conn, q, page, {"created_at": counts.c.created_at, "period": counts.c.period},
                              "-created_at", counts.c.id)
    return respond({"items": rows(items), "next_cursor": nxt, **page.totals()}, user)


@router.get("/counts/{count_id}")
def get_count(count_id: UUID, user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        return count_respond(count_detail(conn, count_id), user)


@router.get("/counts/{count_id}/next-lines")
def next_lines(count_id: UUID, after: str | None = Query(None, description="SKU of the last line shown"),
               limit: int = Query(20, ge=1, le=200), include_system_qty: bool = False,
               user: CurrentUser = Depends(current_user)):
    """Variants to count at the location, one page at a time in SKU order (Phase 2, 4.5).

    The set is every active variant with a balance row at the location (so stock the system
    thinks is there is asked for), plus anything already counted. ``system_qty`` is sent only
    to the owner, and only with ``include_system_qty=true``."""
    with tx() as conn:
        c = conn.execute(select(counts).where(counts.c.id == count_id)).first()
        if c is None:
            raise not_found("Count")
        counted = select(count_lines.c.variant_id, count_lines.c.counted_qty).where(
            count_lines.c.count_id == count_id).subquery()
        bal = select(stock_balances.c.variant_id, stock_balances.c.qty_on_hand).where(
            stock_balances.c.location_id == c.location_id).subquery()
        base = (select(variants.c.id.label("variant_id"), variants.c.sku, variants.c.attributes,
                       products.c.name.label("product_name"), categories.c.qty_unit,
                       counted.c.counted_qty, func.coalesce(bal.c.qty_on_hand, 0).label("system_qty"))
                .join(products, products.c.id == variants.c.product_id)
                .join(categories, categories.c.id == products.c.category_id)
                .outerjoin(counted, counted.c.variant_id == variants.c.id)
                .outerjoin(bal, bal.c.variant_id == variants.c.id)
                .where(or_(counted.c.variant_id.is_not(None),
                           and_(bal.c.variant_id.is_not(None), variants.c.status == "active"))))
        sub = base.subquery()
        totals = conn.execute(select(func.count(), func.count(sub.c.counted_qty)).select_from(sub)).first()
        q = base.order_by(variants.c.sku).limit(limit + 1)
        if after:
            q = q.where(variants.c.sku > after)
        items = rows(conn.execute(q))
    more = len(items) > limit
    items = items[:limit]
    show = user.is_owner and include_system_qty
    for it in items:
        if not show:
            it.pop("system_qty")
    out = {"count_id": count_id, "status": c.status, "items": items, "total": totals[0], "counted": totals[1],
           "next_after": items[-1]["sku"] if more and items else None}
    return respond(out, user) if show else count_respond(out, user)


@router.put("/counts/{count_id}/lines")
def put_count_lines(count_id: UUID, body: list[CountLineIn], user: CurrentUser = Depends(current_user)):
    if len(body) > 5000:
        raise validation("At most 5000 lines per call.", "lines")
    with tx() as conn:
        c = conn.execute(select(counts).where(counts.c.id == count_id).with_for_update()).first()
        if c is None:
            raise not_found("Count")
        if c.status != "open":
            raise conflict("This count is already submitted and cannot be edited.")
        for i, ln in enumerate(body):
            get_variant(conn, ln.variant_id)
            qty = v.quantity(ln.counted_qty, f"[{i}].counted_qty", whole=ledger.is_whole_unit(conn, ln.variant_id),
                             allow_zero=True)
            conn.execute(pg_insert(count_lines).values(count_id=count_id, variant_id=ln.variant_id, counted_qty=qty,
                                                       created_by=user.id)
                         .on_conflict_do_update(constraint="uq_count_lines_count_variant",
                                                set_={"counted_qty": qty, "updated_at": func.now()}))
        out = count_detail(conn, count_id)
    return count_respond(out, user)


def submit_count(conn: Connection, user, count_id, body: SubmitIn) -> dict:
    c = conn.execute(select(counts).where(counts.c.id == count_id).with_for_update()).first()
    if c is None:
        raise not_found("Count")
    if c.status != "open":
        raise conflict("This count is already submitted.")
    lines = conn.execute(select(count_lines).where(count_lines.c.count_id == count_id)).fetchall()
    have = ledger.lock_balances(conn, [(ln.variant_id, c.location_id) for ln in lines])
    reasons = {r.variant_id: r.reason for r in body.lines}
    skus = dict(conn.execute(select(variants.c.id, variants.c.sku).where(
        variants.c.id.in_([ln.variant_id for ln in lines]))).all()) if lines else {}
    missing = []
    plan = []
    for ln in lines:
        system = have[(ln.variant_id, c.location_id)]
        gap = ln.counted_qty - system
        if gap != 0 and ln.variant_id not in reasons:
            d = {"field": "lines", "variant_id": str(ln.variant_id), "sku": skus.get(ln.variant_id)}
            if user.is_owner:
                d.update(message=f"gap of {gap} needs a reason", gap_qty=str(gap))
            else:  # staff learn that a line differs, not by how much
                d["message"] = "this count differs from the system; choose a reason"
            missing.append(d)
        plan.append((ln, system, gap))
    if missing:
        raise validation("Every line with a gap needs a reason.", details=missing)
    posted = []
    for ln, system, gap in plan:
        mid = None
        if gap != 0:
            reason = reasons[ln.variant_id]
            text = f"Count {c.period}: {reason}"
            if gap < 0:
                parts = ledger.consume_fifo(conn, user.id, ln.variant_id, c.location_id, -gap, "adjustment", "count",
                                            count_id, text)
                mid = parts[0].movement_id
            else:
                cost = ledger.latest_cost(conn, ln.variant_id, c.location_id)
                _, mid = ledger.receive(conn, user.id, ln.variant_id, c.location_id, gap, cost, "adjustment",
                                        "adjustment", "count", count_id, text)
            posted.append({"variant_id": ln.variant_id, "gap_qty": gap, "reason": reason, "movement_id": mid})
        conn.execute(update(count_lines).where(count_lines.c.id == ln.id).values(
            system_qty_at_submit=system, gap_qty=gap, reason=reasons.get(ln.variant_id) if gap != 0 else None,
            adjustment_movement_id=mid, updated_at=func.now()))
    conn.execute(update(counts).where(counts.c.id == count_id).values(
        status="submitted", submitted_by=user.id, submitted_at=func.now(), updated_at=func.now()))
    audit(conn, user.id, "count.submitted", "count", count_id,
          {"period": c.period, "lines": len(lines), "adjustments": len(posted)})
    out = count_detail(conn, count_id)
    out["adjustments"] = posted
    return out


@router.post("/counts/{count_id}/submit")
def submit_count_ep(count_id: UUID, body: SubmitIn, user: CurrentUser = Depends(current_user),
                    key: str = Depends(idempotency.required_key)):
    return idempotency.run(user, key, f"POST /counts/{count_id}/submit", body.model_dump(mode="json"),
                           lambda conn: submit_count(conn, user, count_id, body), status=200,
                           extra_hidden=COUNT_SYSTEM)


# ---------------------------------------------------------------- write-offs

class WriteOffIn(BaseModel):
    variant_id: UUID
    location_id: UUID
    qty: str | int
    reason: Literal["damaged", "lost", "expired", "other"]
    reason_text: str | None = Field(default=None, max_length=500)


class RejectIn(BaseModel):
    decision_note: str = Field(min_length=3, max_length=500)


class ApproveIn(BaseModel):
    decision_note: str | None = Field(default=None, max_length=500)


def _wo(conn, wid, lock=False):
    q = select(write_offs).where(write_offs.c.id == wid)
    r = conn.execute(q.with_for_update() if lock else q).first()
    if r is None:
        raise not_found("Write-off")
    return r


@router.post("/write-offs", status_code=201)
def request_write_off(body: WriteOffIn, user: CurrentUser = Depends(current_user),
                      key: str | None = Depends(idempotency.optional_key)):
    def work(conn):
        get_location(conn, body.location_id)
        get_variant(conn, body.variant_id)
        qty = v.quantity(body.qty, whole=ledger.is_whole_unit(conn, body.variant_id))
        r = conn.execute(insert(write_offs).values(
            variant_id=body.variant_id, location_id=body.location_id, qty=qty, reason=body.reason,
            reason_text=body.reason_text, requested_by=user.id, created_by=user.id).returning(write_offs)).first()
        return dict(r._mapping)
    return idempotency.run(user, key, "POST /write-offs", body.model_dump(mode="json"), work)


@router.get("/write-offs")
def list_write_offs(status: Literal["pending", "approved", "rejected"] | None = None,
                    from_: date | None = Query(None, alias="from"), to: date | None = None,
                    search: str | None = Query(None, alias="q", description="SKU"),
                    page: Page = Depends(), user: CurrentUser = Depends(current_user)):
    q = select(write_offs, variants.c.sku, locations.c.code.label("location_code")) \
        .join(variants, variants.c.id == write_offs.c.variant_id) \
        .join(locations, locations.c.id == write_offs.c.location_id)
    if status:
        q = q.where(write_offs.c.status == status)
    if from_:
        q = q.where(func.date(func.timezone("Asia/Kolkata", write_offs.c.created_at)) >= from_)
    if to:
        q = q.where(func.date(func.timezone("Asia/Kolkata", write_offs.c.created_at)) <= to)
    if search:
        q = q.where(variants.c.sku.ilike(f"%{search}%"))
    if not user.is_owner:
        q = q.where(write_offs.c.requested_by == user.id)
    with tx() as conn:
        items, nxt = paginate(conn, q, page, {"created_at": write_offs.c.created_at}, "-created_at", write_offs.c.id)
    return respond({"items": rows(items), "next_cursor": nxt, **page.totals()}, user)


@router.get("/write-offs/{wid}")
def get_write_off(wid: UUID, user: CurrentUser = Depends(current_user)):
    """One write-off. For a pending one the owner also gets ``estimated_cost_paise``: the loss that
    approving now would record (FIFO), so it can be shown before the owner confirms."""
    with tx() as conn:
        w = conn.execute(select(write_offs, variants.c.sku, products.c.name.label("product_name"),
                                locations.c.code.label("location_code"))
                         .join(variants, variants.c.id == write_offs.c.variant_id)
                         .join(products, products.c.id == variants.c.product_id)
                         .join(locations, locations.c.id == write_offs.c.location_id)
                         .where(write_offs.c.id == wid)).first()
        if w is None or (not user.is_owner and w.requested_by != user.id):
            raise not_found("Write-off")
        out = dict(w._mapping)
        if w.status == "pending" and user.is_owner:
            out["estimated_cost_paise"] = ledger.fifo_cost(conn, w.variant_id, w.location_id, w.qty)
    return respond(out, user)


@router.post("/write-offs/{wid}/approve")
def approve_write_off(wid: UUID, body: ApproveIn | None = None, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        w = _wo(conn, wid, lock=True)
        if w.status != "pending":
            raise conflict(f"This write-off is already {w.status}.")
        text = f"Write-off ({w.reason})" + (f": {w.reason_text}" if w.reason_text else "")
        parts = ledger.consume_fifo(conn, user.id, w.variant_id, w.location_id, w.qty, "write_off", "write_off", wid, text)
        cost = sum(extend(p.unit_cost_paise, p.qty) for p in parts)
        r = conn.execute(update(write_offs).where(write_offs.c.id == wid).values(
            status="approved", decided_by=user.id, decided_at=func.now(), cost_paise=cost,
            decision_note=body.decision_note if body else None, movement_id=parts[0].movement_id,
            updated_at=func.now()).returning(write_offs)).first()
        audit(conn, user.id, "write_off.approved", "write_off", wid, {"qty": str(w.qty), "cost_paise": cost})
    return respond(r._mapping, user)


@router.post("/write-offs/{wid}/reject")
def reject_write_off(wid: UUID, body: RejectIn, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        w = _wo(conn, wid, lock=True)
        if w.status != "pending":
            raise conflict(f"This write-off is already {w.status}.")
        r = conn.execute(update(write_offs).where(write_offs.c.id == wid).values(
            status="rejected", decided_by=user.id, decided_at=func.now(), decision_note=body.decision_note,
            updated_at=func.now()).returning(write_offs)).first()
        audit(conn, user.id, "write_off.rejected", "write_off", wid, {"note": body.decision_note})
    return respond(r._mapping, user)
