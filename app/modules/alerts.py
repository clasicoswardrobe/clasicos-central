"""Owner alerts (spec section 8). Staff never see alerts.

Dedupe: one live (open or seen) alert per (type, key). For stock alerts the key is
variant:location, so a second low-stock event updates the live alert instead of raising
another. Stock alerts clear themselves when stock recovers; any alert ends when the
owner marks it seen (a seen stock alert is kept, still deduping, until stock recovers).
"""
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Connection, func, select, text, update
from sqlalchemy.dialects.postgresql import insert

from app.auth.deps import CurrentUser, owner_only
from app.core.errors import conflict, not_found
from app.core.fy import now_ist
from app.core.pagination import Page, paginate
from app.core.serialize import jsonable, respond, rows
from app.db import tx
from app.tables import alerts, batches, locations, products, stock_balances, variants

router = APIRouter(tags=["alerts"])

LIVE = text("status IN ('open','seen')")


def raise_alert(conn: Connection, alert_type: str, key: str, message: str, payload: dict,
                variant_id=None, location_id=None) -> None:
    payload = jsonable({**payload, "at": now_ist()})
    if alert_type in ("system_check", "new_order"):
        # A seen system alert is finished: a new finding opens a fresh alert.
        conn.execute(update(alerts).where(alerts.c.alert_type == alert_type, alerts.c.alert_key == key,
                                          alerts.c.status == "seen")
                     .values(status="cleared", cleared_at=func.now(), updated_at=func.now()))
    conn.execute(
        insert(alerts).values(alert_type=alert_type, alert_key=key, variant_id=variant_id,
                              location_id=location_id, message=message, payload=payload)
        .on_conflict_do_update(index_elements=["alert_type", "alert_key"], index_where=LIVE,
                               set_={"message": message, "payload": payload, "updated_at": func.now()})
    )


def clear_alert(conn: Connection, alert_type: str, key: str) -> None:
    conn.execute(update(alerts).where(alerts.c.alert_type == alert_type, alerts.c.alert_key == key, LIVE)
                 .values(status="cleared", cleared_at=func.now(), updated_at=func.now()))


def evaluate_stock(conn: Connection, variant_id, location_id) -> None:
    """Raise or clear low_stock / out_of_stock for one variant at one sellable location."""
    r = conn.execute(
        select(locations.c.type, locations.c.code, variants.c.sku, variants.c.minimum_level, variants.c.status,
               products.c.name.label("product_name"),
               func.coalesce(select(stock_balances.c.qty_on_hand).where(
                   stock_balances.c.variant_id == variant_id, stock_balances.c.location_id == location_id
               ).scalar_subquery(), 0).label("qty"))
        .select_from(variants).join(products, products.c.id == variants.c.product_id)
        .join(locations, locations.c.id == location_id)
        .where(variants.c.id == variant_id)
    ).first()
    if r is None or r.type not in ("godown", "store"):
        return
    key = f"{variant_id}:{location_id}"
    qty: Decimal = r.qty
    value = conn.execute(select(func.coalesce(func.sum(batches.c.qty_remaining * batches.c.unit_cost_paise), 0))
                         .where(batches.c.variant_id == variant_id, batches.c.location_id == location_id)).scalar()
    payload = {"items": [{"variant_id": variant_id, "sku": r.sku, "product": r.product_name}],
               "sku": r.sku, "location": r.code, "qty_on_hand": qty, "minimum_level": r.minimum_level,
               "value_paise": int(round(value))}
    # Out of stock: only for active (sellable) variants.
    if qty <= 0 and r.status == "active":
        raise_alert(conn, "out_of_stock", key, f"{r.sku} ({r.product_name}) is out of stock at {r.code}.",
                    payload, variant_id, location_id)
    elif qty > 0:
        clear_alert(conn, "out_of_stock", key)
    # Low stock: only when a minimum is set.
    if r.minimum_level is None or qty >= r.minimum_level:
        clear_alert(conn, "low_stock", key)
    elif qty > 0:
        raise_alert(conn, "low_stock", key,
                    f"{r.sku} ({r.product_name}) is low at {r.code}: {qty} left, minimum {r.minimum_level}.",
                    payload, variant_id, location_id)


def evaluate_variant_everywhere(conn: Connection, variant_id) -> None:
    locs = conn.execute(select(stock_balances.c.location_id).where(stock_balances.c.variant_id == variant_id)).scalars()
    for lid in list(locs):
        evaluate_stock(conn, variant_id, lid)


@router.get("/alerts")
def list_alerts(status: Literal["open", "seen", "cleared", "any"] | None = Query(
                    None, description="Default 'open'; with since, default 'any' so the poll also sees alerts that "
                                      "were seen or cleared"),
                type: Literal["new_order", "low_stock", "out_of_stock", "system_check"] | None = None,
                since: datetime | None = Query(None, description="Only alerts changed after this time (the last "
                                                                  "poll's server_time)"),
                page: Page = Depends(), user: CurrentUser = Depends(owner_only)):
    q = select(alerts)
    if since:
        q = q.where(alerts.c.updated_at > since)
    status = status or ("any" if since else "open")
    if status != "any":
        q = q.where(alerts.c.status == status)
    if type:
        q = q.where(alerts.c.alert_type == type)
    with tx() as conn:
        items, nxt = paginate(conn, q, page, {"created_at": alerts.c.created_at, "updated_at": alerts.c.updated_at},
                              "-updated_at", alerts.c.id)
        now = conn.execute(select(func.now())).scalar_one()
    return respond({"items": rows(items), "next_cursor": nxt, "server_time": now, **page.totals()}, user)


@router.post("/alerts/{alert_id}/seen")
def mark_seen(alert_id: UUID, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        a = conn.execute(select(alerts).where(alerts.c.id == alert_id).with_for_update()).first()
        if a is None:
            raise not_found("Alert")
        if a.status != "open":
            raise conflict(f"The alert is already {a.status}.")
        # Stock alerts stay 'seen' (still deduping) until stock recovers; others are done.
        r = conn.execute(update(alerts).where(alerts.c.id == alert_id).values(
            status="seen", seen_by=user.id, seen_at=func.now(), updated_at=func.now(),
        ).returning(alerts)).first()
    return respond(r._mapping, user)
