"""The stock ledger: the ONLY code that writes stock_movements, batches.qty_remaining and
stock_balances (spec section 5).

Rules kept here:
* movements are append-only (a DB trigger also refuses UPDATE/DELETE);
* the balance cache is updated in the same transaction, under a row lock;
* locks are taken in sorted (variant_id, location_id) order to avoid deadlocks;
* FIFO: consumption takes the oldest batch first (received_at, then id);
* balances never go negative (checked here and by a CHECK constraint).
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable
from uuid import UUID

from sqlalchemy import Connection, func, insert, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.errors import AppError
from app.tables import batches, locations, products, stock_balances, stock_movements, variants

ZERO = Decimal("0")


@dataclass
class Part:
    batch_id: UUID
    qty: Decimal
    unit_cost_paise: int
    movement_id: UUID


def lock_balances(conn: Connection, pairs: Iterable[tuple]) -> dict[tuple, Decimal]:
    """Lock (creating if needed) the balance rows for the pairs, in a fixed order."""
    keys = sorted({(UUID(str(v)), UUID(str(l))) for v, l in pairs}, key=lambda p: (str(p[0]), str(p[1])))
    out: dict[tuple, Decimal] = {}
    for vid, lid in keys:
        conn.execute(pg_insert(stock_balances).values(variant_id=vid, location_id=lid, qty_on_hand=0)
                     .on_conflict_do_nothing())
        qty = conn.execute(select(stock_balances.c.qty_on_hand).where(
            stock_balances.c.variant_id == vid, stock_balances.c.location_id == lid).with_for_update()).scalar_one()
        out[(vid, lid)] = qty
    return out


def available(conn: Connection, pairs: Iterable[tuple]) -> dict[tuple, Decimal]:
    """Balances without locking or creating rows: for previews that write nothing."""
    keys = {(UUID(str(v)), UUID(str(l))) for v, l in pairs}
    out = {k: Decimal(0) for k in keys}
    if keys:
        for r in conn.execute(select(stock_balances.c.variant_id, stock_balances.c.location_id,
                                     stock_balances.c.qty_on_hand)
                              .where(tuple_(stock_balances.c.variant_id, stock_balances.c.location_id).in_(keys))):
            out[(r.variant_id, r.location_id)] = r.qty_on_hand
    return out


def shortages(conn: Connection, needs: dict[tuple, Decimal], have: dict[tuple, Decimal]) -> list[dict]:
    """The insufficient_stock details: one entry per short item."""
    short = [(vid, lid, qty, have[(UUID(str(vid)), UUID(str(lid)))]) for (vid, lid), qty in needs.items()
             if qty > have[(UUID(str(vid)), UUID(str(lid)))]]
    if not short:
        return []
    skus = dict(conn.execute(select(variants.c.id, variants.c.sku).where(
        variants.c.id.in_([s[0] for s in short]))).all())
    return [{"variant_id": str(vid), "location_id": str(lid), "sku": skus.get(UUID(str(vid))),
             "requested": str(q), "available": str(a)} for vid, lid, q, a in short]


def require_available(conn: Connection, needs: dict[tuple, Decimal]) -> None:
    """Lock balances and refuse with insufficient_stock listing every short item."""
    details = shortages(conn, needs, lock_balances(conn, needs.keys()))
    if details:
        n = len(details)
        raise AppError("insufficient_stock", f"Not enough stock for {n} item{'s' if n != 1 else ''}.", details)


def _move(conn: Connection, user_id, variant_id, location_id, delta: Decimal, mtype: str, batch_id,
          unit_cost, ref_type, ref_id, reason) -> UUID:
    mid = conn.execute(insert(stock_movements).values(
        variant_id=variant_id, location_id=location_id, qty_delta=delta, movement_type=mtype, batch_id=batch_id,
        unit_cost_paise=unit_cost, ref_type=ref_type, ref_id=ref_id, reason=reason, created_by=user_id,
    ).returning(stock_movements.c.id)).scalar_one()
    # Balance row must already be locked by lock_balances (creates it if missing).
    lock_balances(conn, [(variant_id, location_id)])
    conn.execute(update(stock_balances).where(
        stock_balances.c.variant_id == variant_id, stock_balances.c.location_id == location_id,
    ).values(qty_on_hand=stock_balances.c.qty_on_hand + delta, updated_at=func.now()))
    from app.modules.alerts import evaluate_stock  # late import: alerts reads ledger state
    evaluate_stock(conn, variant_id, location_id)
    return mid


def receive(conn: Connection, user_id, variant_id, location_id, qty: Decimal, unit_cost_paise: int, mtype: str,
            origin: str, ref_type: str | None, ref_id, reason: str | None = None, purchase_line_id=None,
            source_batch_id=None, received_at=None) -> tuple[UUID, UUID]:
    """Create a new batch and a positive movement. Returns (batch_id, movement_id)."""
    values = dict(variant_id=variant_id, location_id=location_id, purchase_line_id=purchase_line_id,
                  source_batch_id=source_batch_id, origin=origin, qty_received=qty, qty_remaining=qty,
                  unit_cost_paise=unit_cost_paise, created_by=user_id)
    if received_at is not None:
        values["received_at"] = received_at
    bid = conn.execute(insert(batches).values(**values).returning(batches.c.id)).scalar_one()
    mid = _move(conn, user_id, variant_id, location_id, qty, mtype, bid, unit_cost_paise, ref_type, ref_id, reason)
    return bid, mid


def fifo_cost(conn: Connection, variant_id, location_id, qty: Decimal) -> int | None:
    """What consume_fifo would cost now, without locking or consuming. None if stock is short."""
    from app.core.money import extend
    left, cost = Decimal(qty), 0
    for b in conn.execute(select(batches.c.qty_remaining, batches.c.unit_cost_paise)
                          .where(batches.c.variant_id == variant_id, batches.c.location_id == location_id,
                                 batches.c.qty_remaining > 0).order_by(batches.c.received_at, batches.c.id)):
        if left <= 0:
            break
        take = min(left, b.qty_remaining)
        cost += extend(b.unit_cost_paise, take)
        left -= take
    return None if left > 0 else cost


def consume_fifo(conn: Connection, user_id, variant_id, location_id, qty: Decimal, mtype: str,
                 ref_type: str | None, ref_id, reason: str | None = None) -> list[Part]:
    """Take ``qty`` from the oldest batches first; one negative movement per batch used."""
    require_available(conn, {(variant_id, location_id): qty})
    open_batches = conn.execute(
        select(batches.c.id, batches.c.qty_remaining, batches.c.unit_cost_paise)
        .where(batches.c.variant_id == variant_id, batches.c.location_id == location_id, batches.c.qty_remaining > 0)
        .order_by(batches.c.received_at, batches.c.id).with_for_update()
    ).fetchall()
    left = qty
    parts: list[Part] = []
    for b in open_batches:
        if left <= 0:
            break
        take = min(left, b.qty_remaining)
        conn.execute(update(batches).where(batches.c.id == b.id).values(
            qty_remaining=batches.c.qty_remaining - take, updated_at=func.now()))
        mid = _move(conn, user_id, variant_id, location_id, -take, mtype, b.id, b.unit_cost_paise, ref_type, ref_id, reason)
        parts.append(Part(b.id, take, b.unit_cost_paise, mid))
        left -= take
    if left > 0:
        # Balance said yes but batches disagree: the ledger is inconsistent. Refuse loudly.
        raise AppError("conflict", "Stock batches do not match the balance; run the balance check.",
                       {"variant_id": str(variant_id), "location_id": str(location_id)}, status=500)
    return parts


def consume_batch(conn: Connection, user_id, batch_id, qty: Decimal, mtype: str, ref_type, ref_id,
                  reason: str | None = None) -> Part:
    """Take ``qty`` from one specific batch (used by purchase reversal)."""
    b = conn.execute(select(batches).where(batches.c.id == batch_id)).first()
    require_available(conn, {(b.variant_id, b.location_id): qty})
    b = conn.execute(select(batches).where(batches.c.id == batch_id).with_for_update()).first()
    if b.qty_remaining < qty:
        sku = conn.execute(select(variants.c.sku).where(variants.c.id == b.variant_id)).scalar()
        raise AppError("insufficient_stock", "Part of this batch has already been used.", [{
            "variant_id": str(b.variant_id), "sku": sku, "requested": str(qty), "available": str(b.qty_remaining)}])
    conn.execute(update(batches).where(batches.c.id == batch_id).values(
        qty_remaining=batches.c.qty_remaining - qty, updated_at=func.now()))
    mid = _move(conn, user_id, b.variant_id, b.location_id, -qty, mtype, b.id, b.unit_cost_paise, ref_type, ref_id, reason)
    return Part(b.id, qty, b.unit_cost_paise, mid)


def restore_to_batch(conn: Connection, user_id, batch_id, qty: Decimal, mtype: str, ref_type, ref_id,
                     reason: str | None = None) -> Part:
    """Put stock back into the batch it came from, at that batch's cost (returns, cancellations)."""
    b = conn.execute(select(batches.c.variant_id, batches.c.location_id).where(batches.c.id == batch_id)).first()
    lock_balances(conn, [(b.variant_id, b.location_id)])
    b = conn.execute(select(batches).where(batches.c.id == batch_id).with_for_update()).first()
    conn.execute(update(batches).where(batches.c.id == batch_id).values(
        qty_remaining=batches.c.qty_remaining + qty, updated_at=func.now()))
    mid = _move(conn, user_id, b.variant_id, b.location_id, qty, mtype, b.id, b.unit_cost_paise, ref_type, ref_id, reason)
    return Part(b.id, qty, b.unit_cost_paise, mid)


def move_to_damaged(conn: Connection, user_id, variant_id, from_location_id, damaged_location_id, qty: Decimal,
                    reason: str, ref_type: str, ref_id) -> list[Part]:
    """damaged_mark: FIFO out of the source, into new DAMAGED batches at the same cost."""
    lock_balances(conn, [(variant_id, from_location_id), (variant_id, damaged_location_id)])
    parts = consume_fifo(conn, user_id, variant_id, from_location_id, qty, "damaged_mark", ref_type, ref_id, reason)
    out = []
    for p in parts:
        src = conn.execute(select(batches.c.received_at).where(batches.c.id == p.batch_id)).scalar_one()
        bid, mid = receive(conn, user_id, variant_id, damaged_location_id, p.qty, p.unit_cost_paise, "damaged_mark",
                           "damaged_move", ref_type, ref_id, reason, source_batch_id=p.batch_id, received_at=src)
        out.append(Part(bid, p.qty, p.unit_cost_paise, mid))
    return out


def latest_cost(conn: Connection, variant_id, location_id=None) -> int:
    """Most recent known unit cost for a variant (used for 'found' stock in counts)."""
    q = select(batches.c.unit_cost_paise).where(batches.c.variant_id == variant_id)
    if location_id is not None:
        q2 = q.where(batches.c.location_id == location_id).order_by(batches.c.received_at.desc()).limit(1)
        r = conn.execute(q2).scalar()
        if r is not None:
            return r
    r = conn.execute(q.order_by(batches.c.received_at.desc()).limit(1)).scalar()
    return r or 0


def is_whole_unit(conn: Connection, variant_id) -> bool:
    from app.tables import categories
    unit = conn.execute(select(categories.c.qty_unit).select_from(variants)
                        .join(products, products.c.id == variants.c.product_id)
                        .join(categories, categories.c.id == products.c.category_id)
                        .where(variants.c.id == variant_id)).scalar()
    return unit != "metre"


def sellable_location(conn: Connection, location_id) -> dict:
    loc = conn.execute(select(locations).where(locations.c.id == location_id)).first()
    if loc is None:
        from app.core.errors import not_found
        raise not_found("Location")
    return dict(loc._mapping)
