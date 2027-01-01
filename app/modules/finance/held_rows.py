"""Held import rows, and the owner's matching of a Shopify item name to a variant (spec 8.3; decision 38; design
note docs/phase-1b-increment-3-design.md D-1 and Q3).

Matching a held row saves the name in ``shopify_line_map`` and writes every held row with that name, from every
import, to the sales ledger. Later imports then match the name on their own. A match is never saved without the
owner: the suggestion shown with each row is only a suggestion.
"""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import Connection, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.auth.deps import CurrentUser, owner_only
from app.core.audit import audit
from app.core.errors import conflict, not_found, validation
from app.core.pagination import Page, paginate
from app.core.serialize import respond, rows
from app.db import tx
from app.modules.finance.importing import CellError
from app.modules.finance.ledger_api import _with_names
from app.modules.finance.parsers import shopify_orders as so
from app.modules.finance.sku_costs import Costs
from app.tables import held_rows, products, sales_ledger, shopify_line_map, variants

router = APIRouter(tags=["held rows"])

MAPPABLE = ("unmapped", "unknown_sku")


def _suggestion(conn: Connection, line_name: str | None) -> dict | None:
    sku = so.suggested_sku(line_name or "")
    if sku is None:
        return None
    r = conn.execute(
        select(variants.c.id, products.c.name)
        .join(products, products.c.id == variants.c.product_id)
        .where(variants.c.sku == sku)
    ).first()
    return {"variant_id": r.id, "sku": sku, "product_name": r.name} if r else None


def _matched(conn: Connection, ledger_row_id) -> dict | None:
    """The product a released row was matched to, from the sales row it was written as."""
    if ledger_row_id is None:
        return None
    r = conn.execute(
        select(sales_ledger.c.variant_id, sales_ledger.c.sku_snapshot, products.c.name)
        .outerjoin(products, products.c.id == sales_ledger.c.product_id)
        .where(sales_ledger.c.id == ledger_row_id)
    ).first()
    return {"variant_id": r.variant_id, "sku": r.sku_snapshot, "product_name": r.name} if r else None


def _waiting_by_name(conn: Connection) -> dict[str, int]:
    """Held rows a match can write, counted by item name (in the form names are matched in)."""
    out: dict[str, int] = {}
    q = select(held_rows.c.line_name).where(held_rows.c.status == "held", held_rows.c.reason.in_(MAPPABLE))
    for (name,) in conn.execute(q):
        k = so.name_key(name or "")
        out[k] = out.get(k, 0) + 1
    return out


@router.get("/held-rows")
def list_held_rows(
    kind: Literal["held", "refund_not_entered"] = "held",
    status: Literal["held", "released"] = "held",
    page: Page = Depends(),
    user: CurrentUser = Depends(owner_only),
):
    """``held``: rows waiting for the owner, each with a suggested variant where the name allows one.
    ``refund_not_entered``: imported Shopify rows whose order shows a refund but has no return entered yet (Q3)."""
    with tx() as conn:
        if kind == "refund_not_entered":
            q = _with_names().where(sales_ledger.c.source == "import", sales_ledger.c.review_flags.any(so.FLAG_REFUND))
            items, nxt = paginate(
                conn, q, page, {"sale_date": sales_ledger.c.sale_date}, "-sale_date", sales_ledger.c.id
            )
            out = rows(items)
        else:
            q = select(held_rows).where(held_rows.c.status == status)
            items, nxt = paginate(conn, q, page, {"created_at": held_rows.c.created_at}, "created_at", held_rows.c.id)
            out = []
            waiting = _waiting_by_name(conn) if status == "held" else {}
            for r in items:
                d = dict(r._mapping)
                d["suggested"] = _suggestion(conn, r.line_name) if r.reason in MAPPABLE and r.status == "held" else None
                d["matched"] = _matched(conn, r.ledger_row_id)
                # how many waiting items one match of this name writes (shown before saving)
                d["same_name_waiting"] = (
                    waiting.get(so.name_key(r.line_name or ""), 0) if r.reason in MAPPABLE and r.status == "held" else 0
                )
                out.append(d)
    return respond({"items": out, "next_cursor": nxt, **page.totals()}, user)


class MapIn(BaseModel):
    variant_id: UUID


@router.post("/held-rows/{held_id}/map")
def map_held_row(held_id: UUID, body: MapIn, user: CurrentUser = Depends(owner_only)):
    """Match the held row's item name to a variant, once. Every held row with that name is written."""
    with tx() as conn:
        h = conn.execute(select(held_rows).where(held_rows.c.id == held_id).with_for_update()).first()
        if h is None:
            raise not_found("Held row")
        if h.status != "held":
            raise conflict("This row is no longer held.")
        if h.reason not in MAPPABLE:
            raise conflict(
                "This row is held because its order shows a shipping charge. It cannot be matched to a product."
            )
        v = so.variant_facts(conn, body.variant_id)
        if v is None:
            raise validation("Variant not found.", "variant_id")
        key = so.name_key(h.line_name)
        mapped = conn.execute(select(shopify_line_map.c.variant_id).where(shopify_line_map.c.name_key == key)).scalar()
        if mapped is not None and mapped != body.variant_id:
            sku = conn.execute(select(variants.c.sku).where(variants.c.id == mapped)).scalar()
            raise conflict(f"This item name is already matched to {sku}.", {"variant_id": str(mapped)})
        if mapped is None:
            conn.execute(
                insert(shopify_line_map).values(
                    line_name=" ".join(h.line_name.split()),
                    name_key=key,
                    variant_id=body.variant_id,
                    created_by=user.id,
                )
            )
        waiting = [
            r
            for r in conn.execute(
                select(held_rows)
                .where(held_rows.c.status == "held", held_rows.c.reason.in_(MAPPABLE))
                .order_by(held_rows.c.created_at, held_rows.c.id)
                .with_for_update()
            )
            if so.name_key(r.line_name or "") == key
        ]
        written, costs = [], Costs(conn)
        for r in waiting:
            try:
                figures = so.priced(conn, r.data, v)
            except CellError as e:
                raise conflict(str(e)) from None
            new_id = conn.execute(
                pg_insert(sales_ledger)
                .values(so.ledger_values(r.data, figures, r.import_job_id, user.id, costs))
                .on_conflict_do_nothing(constraint="uq_sales_ledger_source_source_ref")
                .returning(sales_ledger.c.id)
            ).scalar()
            if new_id is None:
                raise conflict(f"The ledger already has a row {r.row_key}.")
            conn.execute(
                update(held_rows)
                .where(held_rows.c.id == r.id)
                .values(
                    status="released",
                    released_at=func.now(),
                    released_by=user.id,
                    ledger_row_id=new_id,
                    updated_at=func.now(),
                )
            )
            written.append(new_id)
        audit(
            conn,
            user.id,
            "held_rows.mapped",
            "shopify_line_map",
            key,
            {"line_name": h.line_name, "sku": v["sku"], "rows_written": len(written)},
        )
        ledger_rows = rows(
            conn.execute(select(sales_ledger).where(sales_ledger.c.id.in_(written)).order_by(sales_ledger.c.source_ref))
        )
    return respond(
        {
            "line_name": h.line_name,
            "variant_id": body.variant_id,
            "sku": v["sku"],
            "rows_written": len(written),
            "rows": ledger_rows,
        },
        user,
    )
