"""Sales ledger endpoints (spec 4.1; design note docs/phase-1b-increment-3-design.md D-6 and Q2).

* ``GET /sales-ledger``: the ledger rows, filtered and paged.
* ``POST /sales-ledger/{row id}/returns``: a return the owner enters against an imported Shopify row. The Shopify
  export has no refund date and no refunded items, so returns cannot be imported (D-6, option B).

A return writes a minus row on the return date and never changes the sale row (decision A). The amount comes from
the sale row's own figures, never typed (Q2). Cost follows decision D: a piece that can be sold again takes its
cost off; a damaged piece keeps the cost in, and the cost is booked as a loss in ``returns_cost_paise``. Shopify
sales do not change stock in 1b, so neither do their returns (decision 36).
"""

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import Connection, func, insert, select

from app.auth.deps import CurrentUser, owner_only
from app.core import idempotency
from app.core.audit import audit
from app.core.errors import conflict, not_found, validation
from app.core.fy import today_ist
from app.core.money import prorate
from app.core.pagination import Page, paginate
from app.core.serialize import respond, row, rows
from app.db import tx
from app.modules.finance.parsers import shopify_orders as so
from app.tables import CHANNELS, CN_REASONS, LEDGER_SOURCES, invoice_lines, products, sales_ledger, sku_cost_choices

router = APIRouter(tags=["sales ledger"])


def _with_names():
    """Ledger rows with the product's name, the cost method used and, for store sales, the invoice they came from
    (for the screens)."""
    return select(
        sales_ledger,
        products.c.name.label("product_name"),
        invoice_lines.c.invoice_id,
        sku_cost_choices.c.method.label("cost_method"),
    ).select_from(
        sales_ledger.outerjoin(products, products.c.id == sales_ledger.c.product_id)
        .outerjoin(invoice_lines, invoice_lines.c.id == sales_ledger.c.invoice_line_id)
        .outerjoin(sku_cost_choices, sku_cost_choices.c.id == sales_ledger.c.cost_choice_id)
    )


Channel = Literal[tuple(CHANNELS)]
Source = Literal[tuple(LEDGER_SOURCES)]
Reason = Literal[tuple(CN_REASONS)]


@router.get("/sales-ledger")
def list_sales_ledger(
    channel: Channel | None = None,
    source: Source | None = None,
    from_: date | None = Query(None, alias="from"),
    to: date | None = None,
    import_job_id: UUID | None = None,
    variant_id: UUID | None = None,
    review_flag: str | None = None,
    without_cost: bool = Query(False, description="Only imported sales that have no cost"),
    page: Page = Depends(),
    user: CurrentUser = Depends(owner_only),
):
    """Ledger rows, newest sale date first. ``from`` and ``to`` filter the sale date (the shipping date for Shopify)."""
    q = _with_names()
    for col, val in (
        (sales_ledger.c.channel, channel),
        (sales_ledger.c.source, source),
        (sales_ledger.c.import_job_id, import_job_id),
        (sales_ledger.c.variant_id, variant_id),
    ):
        if val is not None:
            q = q.where(col == val)
    if from_:
        q = q.where(sales_ledger.c.sale_date >= from_)
    if to:
        q = q.where(sales_ledger.c.sale_date <= to)
    if review_flag:
        q = q.where(sales_ledger.c.review_flags.any(review_flag))
    if without_cost:  # sales only, as the cost screen counts them (docs/phase-1b-screens-product-costs-design.md)
        q = q.where(sales_ledger.c.source == "import", sales_ledger.c.cogs_basis == "unknown")
    with tx() as conn:
        items, nxt = paginate(
            conn,
            q,
            page,
            {"sale_date": sales_ledger.c.sale_date, "created_at": sales_ledger.c.created_at},
            "-sale_date",
            sales_ledger.c.id,
        )
    return respond({"items": rows(items), "next_cursor": nxt, **page.totals()}, user)


class ReturnIn(BaseModel):
    return_date: date
    qty: int = Field(gt=0, description="Whole pieces")
    reason_code: Reason
    resellable: bool = Field(description="The piece can be sold again")


def _returnable(conn: Connection, row_id: UUID, lock: bool):
    q = select(sales_ledger).where(sales_ledger.c.id == row_id)
    sale = conn.execute(q.with_for_update() if lock else q).first()
    if sale is None:
        raise not_found("Sales ledger row")
    return sale


def _figures(conn: Connection, sale, body: ReturnIn) -> dict:
    """What a return would be. Used by the preview and by the save, so the screen shows exactly what is saved."""
    if sale.source != "import" or sale.channel != "shopify" or not sale.source_ref.startswith(so.KEY_PREFIX):
        raise conflict("Returns are entered here only for imported Shopify sales. Store sales use credit notes.")
    if body.return_date < sale.sale_date:
        raise validation("The return date is before the sale date.", "return_date")
    if body.return_date > today_ist():
        raise validation("The return date is in the future.", "return_date")
    done = conn.execute(
        select(
            func.count(),
            func.coalesce(func.sum(-sales_ledger.c.qty), 0),
            func.coalesce(func.sum(-sales_ledger.c.sale_taxable_paise), 0),
            func.coalesce(func.sum(-sales_ledger.c.cogs_paise + sales_ledger.c.returns_cost_paise), 0),
        ).where(sales_ledger.c.reverses_id == sale.id)
    ).one()
    n_before, qty_back, taxable_back, cost_back = done
    left = Decimal(sale.qty) - Decimal(qty_back)
    qty = Decimal(body.qty)
    if qty > left:
        raise validation(f"Only {left.normalize():f} piece(s) of this sale are left to return.", "qty")
    if qty == left:  # the last pieces take whatever is left, so the returns add up to the sale exactly
        taxable = sale.sale_taxable_paise - int(taxable_back)
        cost = sale.cogs_paise - int(cost_back)
    else:
        taxable = prorate(sale.sale_taxable_paise, qty, sale.qty)
        cost = prorate(sale.cogs_paise, qty, sale.qty)
    return {
        "n_before": n_before,
        "qty_sold": Decimal(sale.qty),
        "qty_returned_before": Decimal(qty_back),
        "qty": -qty,
        "sale_taxable_paise": -taxable,
        "cogs_paise": -cost if body.resellable else 0,
        "returns_cost_paise": 0 if body.resellable else cost,
    }


def _create_return(conn: Connection, user, row_id: UUID, body: ReturnIn) -> dict:
    sale = _returnable(conn, row_id, lock=True)
    f = _figures(conn, sale, body)
    order_name = sale.source_ref.split("/")[1]
    r = conn.execute(
        insert(sales_ledger)
        .values(
            source="return",
            source_ref=f"RETURN/{sale.source_ref}/{f['n_before'] + 1}",
            reverses_id=sale.id,
            channel=sale.channel,
            location_id=sale.location_id,
            sale_date=body.return_date,
            order_date=sale.order_date,
            variant_id=sale.variant_id,
            product_id=sale.product_id,
            category_id=sale.category_id,
            sku_snapshot=sale.sku_snapshot,
            item_name=sale.item_name,
            qty=f["qty"],
            sale_taxable_paise=f["sale_taxable_paise"],
            cogs_paise=f["cogs_paise"],
            returns_cost_paise=f["returns_cost_paise"],
            cogs_basis=sale.cogs_basis,
            cost_choice_id=sale.cost_choice_id,
            delivery_state_code=sale.delivery_state_code,
            delivery_city=sale.delivery_city,
            return_flag=True,
            return_reason_code=body.reason_code,
            resellable=body.resellable,
            created_by=user.id,
        )
        .returning(sales_ledger)
    ).first()
    so.clear_refund_flag(conn, order_name)
    audit(
        conn,
        user.id,
        "sales_ledger.return_entered",
        "sales_ledger",
        r.id,
        {
            "sale": sale.source_ref,
            "qty": str(-f["qty"]),
            "taxable_paise": f["sale_taxable_paise"],
            "resellable": body.resellable,
        },
    )
    return row(r)


@router.post("/sales-ledger/{row_id}/returns", status_code=201)
def create_return(
    row_id: UUID,
    body: ReturnIn,
    user: CurrentUser = Depends(owner_only),
    key: str = Depends(idempotency.required_key),
):
    """Enter a return against an imported Shopify sale (D-6). Needs an Idempotency-Key."""
    return idempotency.run(
        user,
        key,
        f"POST /sales-ledger/{row_id}/returns",
        body.model_dump(mode="json"),
        lambda conn: _create_return(conn, user, row_id, body),
    )


@router.post("/sales-ledger/{row_id}/returns/preview")
def preview_return(row_id: UUID, body: ReturnIn, user: CurrentUser = Depends(owner_only)):
    """What this return would be, worked out exactly as saving would, without saving anything (design note W-3)."""
    with tx() as conn:
        f = _figures(conn, _returnable(conn, row_id, lock=False), body)
    del f["n_before"]
    for k in ("qty", "qty_sold", "qty_returned_before"):  # three places, as a saved row shows them
        f[k] = f[k].quantize(Decimal("0.001"))
    return respond(f, user)


@router.get("/sales-ledger/{row_id}")
def get_sales_ledger_row(row_id: UUID, user: CurrentUser = Depends(owner_only)):
    """One ledger row with the returns entered against it, and the row it reverses when it is a return."""
    with tx() as conn:
        r = conn.execute(_with_names().where(sales_ledger.c.id == row_id)).first()
        if r is None:
            raise not_found("Sales ledger row")
        out = row(r)
        out["returns"] = rows(
            conn.execute(
                _with_names()
                .where(sales_ledger.c.reverses_id == row_id)
                .order_by(sales_ledger.c.sale_date, sales_ledger.c.created_at)
            )
        )
        out["reverses"] = (
            row(conn.execute(_with_names().where(sales_ledger.c.id == r.reverses_id)).first())
            if r.reverses_id
            else None
        )
    return respond(out, user)
