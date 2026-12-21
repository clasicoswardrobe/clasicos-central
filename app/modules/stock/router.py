from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import BigInteger, cast, func, select, update

from app.auth.deps import CurrentUser, current_user, owner_only
from app.core import idempotency, validators as v
from app.core.audit import audit
from app.core.errors import conflict, validation
from app.core.fy import IST
from app.core.pagination import Page, paginate
from app.core.serialize import respond, rows
from app.db import tx
from app.modules.catalogue import get_variant
from app.modules.locations import damaged_location, get_location
from app.modules.stock import ledger
from app.tables import batches, locations, products, stock_balances, stock_movements, variants

router = APIRouter(tags=["stock"])


def _value_col():
    return cast(func.round(select(func.coalesce(func.sum(batches.c.qty_remaining * batches.c.unit_cost_paise), 0))
                           .where(batches.c.variant_id == stock_balances.c.variant_id,
                                  batches.c.location_id == stock_balances.c.location_id)
                           .scalar_subquery()), BigInteger).label("stock_value_paise")


@router.get("/stock")
def list_stock(location_id: UUID | None = None, variant_id: UUID | None = None, below_minimum: bool = False,
               out_of_stock: bool = False, page: Page = Depends(), user: CurrentUser = Depends(current_user)):
    q = (select(stock_balances.c.variant_id, stock_balances.c.location_id, stock_balances.c.qty_on_hand,
                stock_balances.c.updated_at, variants.c.sku, variants.c.minimum_level,
                products.c.name.label("product_name"), locations.c.code.label("location_code"),
                locations.c.type.label("location_type"), _value_col())
         .join(variants, variants.c.id == stock_balances.c.variant_id)
         .join(products, products.c.id == variants.c.product_id)
         .join(locations, locations.c.id == stock_balances.c.location_id))
    if location_id:
        q = q.where(stock_balances.c.location_id == location_id)
    if variant_id:
        q = q.where(stock_balances.c.variant_id == variant_id)
    if below_minimum:
        q = q.where(variants.c.minimum_level.is_not(None), stock_balances.c.qty_on_hand < variants.c.minimum_level)
    if out_of_stock:
        q = q.where(stock_balances.c.qty_on_hand <= 0, locations.c.type.in_(["godown", "store"]))
    # Keyset on (sku, variant) is unique per location only, so sort by updated_at/sku with variant id tiebreak.
    with tx() as conn:
        items, nxt = paginate(conn, q, page, {"sku": variants.c.sku, "qty_on_hand": stock_balances.c.qty_on_hand},
                              "sku", stock_balances.c.variant_id) if location_id else _all(conn, q, page)
    return respond({"items": rows(items), "next_cursor": nxt}, user)


def _all(conn, q, page: Page):
    # Without a location filter the (sku, variant) key repeats across locations: offset cursor.
    import base64, json
    offset = 0
    if page.cursor:
        try:
            offset = int(json.loads(base64.urlsafe_b64decode(page.cursor).decode())["o"])
        except Exception:
            raise validation("Cursor is not valid.", "cursor")
    res = conn.execute(q.order_by(variants.c.sku, locations.c.code).offset(offset).limit(page.limit + 1)).fetchall()
    nxt = None
    if len(res) > page.limit:
        nxt = base64.urlsafe_b64encode(json.dumps({"o": offset + page.limit}).encode()).decode()
    return res[: page.limit], nxt


@router.get("/stock/movements")
def list_movements(variant_id: UUID | None = None, location_id: UUID | None = None,
                   from_: date | None = Query(None, alias="from"), to: date | None = None,
                   type: str | None = None, page: Page = Depends(), user: CurrentUser = Depends(current_user)):
    q = (select(stock_movements, variants.c.sku, locations.c.code.label("location_code"))
         .join(variants, variants.c.id == stock_movements.c.variant_id)
         .join(locations, locations.c.id == stock_movements.c.location_id))
    if variant_id:
        q = q.where(stock_movements.c.variant_id == variant_id)
    if location_id:
        q = q.where(stock_movements.c.location_id == location_id)
    if from_:
        q = q.where(stock_movements.c.created_at >= datetime.combine(from_, time.min, IST))
    if to:
        q = q.where(stock_movements.c.created_at < datetime.combine(to + timedelta(days=1), time.min, IST))
    if type:
        q = q.where(stock_movements.c.movement_type == type)
    with tx() as conn:
        items, nxt = paginate(conn, q, page, {"created_at": stock_movements.c.created_at}, "-created_at",
                              stock_movements.c.id)
    return respond({"items": rows(items), "next_cursor": nxt}, user)


class DamagedIn(BaseModel):
    variant_id: UUID
    location_id: UUID
    qty: str | int
    reason: str = Field(min_length=1, max_length=500)


@router.post("/stock/damaged", status_code=201)
def mark_damaged(body: DamagedIn, user: CurrentUser = Depends(current_user),
                 key: str | None = Depends(idempotency.optional_key)):
    def work(conn):
        loc = get_location(conn, body.location_id)
        if loc["type"] == "damaged":
            raise conflict("Stock is already in the damaged location.")
        qty = v.quantity(body.qty, whole=ledger.is_whole_unit(conn, body.variant_id))
        get_variant(conn, body.variant_id)
        dmg = damaged_location(conn)
        parts = ledger.move_to_damaged(conn, user.id, body.variant_id, body.location_id, dmg["id"], qty,
                                       body.reason, "damaged_mark", None)
        audit(conn, user.id, "stock.damaged", "variant", body.variant_id, {"qty": str(qty), "location": loc["code"]})
        return {"variant_id": body.variant_id, "from_location_id": body.location_id, "to_location_id": dmg["id"],
                "qty": qty, "reason": body.reason,
                "parts": [{"batch_id": p.batch_id, "qty": p.qty, "unit_cost_paise": p.unit_cost_paise} for p in parts]}
    return idempotency.run(user, key, "POST /stock/damaged", body.model_dump(mode="json"), work)


class OpeningIn(BaseModel):
    variant_id: UUID
    location_id: UUID
    qty: str | int
    unit_cost_paise: int = Field(ge=0)
    reason: str | None = None


@router.post("/stock/opening", status_code=201)
def add_opening(body: OpeningIn, user: CurrentUser = Depends(owner_only),
                key: str | None = Depends(idempotency.optional_key)):
    def work(conn):
        loc = get_location(conn, body.location_id)
        if loc["type"] == "damaged":
            raise conflict("Opening stock cannot be added to the damaged location.")
        get_variant(conn, body.variant_id)
        qty = v.quantity(body.qty, whole=ledger.is_whole_unit(conn, body.variant_id))
        bid, mid = ledger.receive(conn, user.id, body.variant_id, body.location_id, qty, body.unit_cost_paise,
                                  "opening", "opening", "opening", None, body.reason)
        return {"batch_id": bid, "movement_id": mid, "variant_id": body.variant_id, "location_id": body.location_id,
                "qty": qty, "unit_cost_paise": body.unit_cost_paise}
    return idempotency.run(user, key, "POST /stock/opening", body.model_dump(mode="json"), work)


class OpeningCostLine(BaseModel):
    variant_id: UUID
    unit_cost_paise: int = Field(gt=0)


class OpeningCostsIn(BaseModel):
    lines: list[OpeningCostLine] = Field(min_length=1, max_length=1000)


@router.post("/stock/opening-costs")
def set_opening_costs(body: OpeningCostsIn, user: CurrentUser = Depends(owner_only)):
    """Enter the cost for opening-stock batches that were imported at cost 0 (rule 5.4).
    Applies to stock still on hand; sales already made keep the cost recorded at the time."""
    updated = []
    with tx() as conn:
        for line in body.lines:
            ids = conn.execute(update(batches).where(
                batches.c.variant_id == line.variant_id, batches.c.origin == "opening",
                batches.c.unit_cost_paise == 0).values(unit_cost_paise=line.unit_cost_paise, updated_at=func.now())
                .returning(batches.c.id)).scalars().all()
            # Damaged copies of those batches carry the same cost.
            if ids:
                conn.execute(update(batches).where(batches.c.source_batch_id.in_(ids), batches.c.unit_cost_paise == 0)
                             .values(unit_cost_paise=line.unit_cost_paise, updated_at=func.now()))
            updated.append({"variant_id": line.variant_id, "batches_updated": len(ids)})
            audit(conn, user.id, "stock.opening_cost_set", "variant", line.variant_id,
                  {"unit_cost_paise": line.unit_cost_paise, "batches": len(ids)})
        # Once no stock is left at cost 0, the "enter the cost" alerts are done.
        left = conn.execute(select(func.count()).select_from(batches).where(
            batches.c.unit_cost_paise == 0, batches.c.qty_remaining > 0)).scalar()
        if not left:
            from app.modules.alerts import clear_alert
            clear_alert(conn, "system_check", "zero_cost:import")
            clear_alert(conn, "system_check", "zero_cost")
    return respond({"items": updated, "batches_still_at_zero_cost": left}, user)


class AdjustmentIn(BaseModel):
    variant_id: UUID
    location_id: UUID
    qty_delta: str | int
    reason: str = Field(min_length=1, max_length=500)


@router.post("/stock/adjustments", status_code=201)
def add_adjustment(body: AdjustmentIn, user: CurrentUser = Depends(owner_only),
                   key: str | None = Depends(idempotency.optional_key)):
    """A correction recorded as a new movement with its own reason (7.4 rule 6)."""
    def work(conn):
        get_location(conn, body.location_id)
        get_variant(conn, body.variant_id)
        raw = str(body.qty_delta).strip()
        neg = raw.startswith("-")
        qty = v.quantity(raw.lstrip("-+"), "qty_delta", whole=ledger.is_whole_unit(conn, body.variant_id))
        if neg:
            parts = ledger.consume_fifo(conn, user.id, body.variant_id, body.location_id, qty, "adjustment",
                                        "manual_adjustment", None, body.reason)
            mids = [p.movement_id for p in parts]
        else:
            cost = ledger.latest_cost(conn, body.variant_id, body.location_id)
            _, mid = ledger.receive(conn, user.id, body.variant_id, body.location_id, qty, cost, "adjustment",
                                    "adjustment", "manual_adjustment", None, body.reason)
            mids = [mid]
        audit(conn, user.id, "stock.adjusted", "variant", body.variant_id, {"qty_delta": raw, "reason": body.reason})
        return {"movement_ids": mids, "qty_delta": ("-" if neg else "") + str(qty)}
    return idempotency.run(user, key, "POST /stock/adjustments", body.model_dump(mode="json"), work)
