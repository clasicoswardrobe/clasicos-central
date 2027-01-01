"""Cost per SKU for imported sales (design note docs/phase-1b-increment-4-design.md, C-1 to C-15).

Shopify does not say which purchase a sold piece came from, so the owner chooses how the cost is worked out: the
latest batch, the weighted average (off until the CA accepts it), or a typed cost. A choice is made for a product or
for one SKU, from a start date. Store sales are not touched: they keep their FIFO cost.

* ``Costs`` works out one sale's cost. The import and the release of held rows use it when they write a row (C-13).
* fill: gives a cost to sales that have none, after the owner has seen the count and the total (C-13).
* change: works saved costs out again, only when the owner asks, with a reason; the old figure is kept (C-14).

Both saves take the figures the owner saw and refuse if they are no longer right, so nothing unseen is saved.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import Connection, Date, cast, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.auth.deps import CurrentUser, owner_only
from app.config import get_settings
from app.core import idempotency
from app.core.audit import audit
from app.core.errors import conflict, not_found, validation
from app.core.fy import IST, today_ist
from app.core.money import extend, prorate, round_half_up
from app.core.pagination import Page, paginate
from app.core.serialize import jsonable, respond, row, rows
from app.db import tx
from app.tables import (
    batches,
    products,
    purchase_lines,
    purchases,
    sales_ledger,
    sku_cost_changes,
    sku_cost_choices,
    variants,
)

router = APIRouter(tags=["cost per SKU"])

ITEMS_SHOWN = 200  # sales listed in a preview; the count and totals always cover all of them

# Why a sale has no cost
NO_CHOICE = "no_choice"  # no method chosen for its date (C-11)
NO_STOCK = "no_stock"  # no purchase or opening stock with a cost by the sale date (C-2, C-4, C-8)
UNCLEAR_BILL = "unclear_bill"  # the latest bill has this SKU twice, at different costs
AVERAGE_OFF = "average_off"  # weighted average is switched off (C-1)


# ---------------------------------------------------------------------------------------------------------------
# Working out a cost


@dataclass(frozen=True)
class Cost:
    """A sale's cost for its whole quantity, or why there is none."""

    paise: int | None
    choice_id: UUID | None = None
    missing: str | None = None

    def ledger_values(self) -> dict:
        if self.paise is None:
            return {"cogs_paise": 0, "cogs_basis": "unknown", "cost_choice_id": None}
        return {"cogs_paise": self.paise, "cogs_basis": "sku_cost", "cost_choice_id": self.choice_id}


class Costs:
    """Works out costs within one transaction, reading each product's choices and each SKU's stock once."""

    def __init__(self, conn: Connection):
        self.conn = conn
        self._choices: dict[UUID, list] = {}
        self._stock: dict[UUID, list] = {}

    def choice(self, product_id: UUID, variant_id: UUID, on: date):
        """The choice in force for a SKU on a date: its own, else its product's (note 4.1)."""
        if product_id not in self._choices:
            self._choices[product_id] = self.conn.execute(
                select(sku_cost_choices)
                .where(sku_cost_choices.c.product_id == product_id, sku_cost_choices.c.replaced_at.is_(None))
                .order_by(sku_cost_choices.c.start_date.desc())
            ).fetchall()
        started = [c for c in self._choices[product_id] if c.start_date <= on]
        own = next((c for c in started if c.variant_id == variant_id), None)
        if own is not None and own.method != "follow_product":
            return own
        return next((c for c in started if c.variant_id is None), None)

    def stock(self, variant_id: UUID) -> list:
        """Purchases and opening stock with a cost, newest first (C-3 to C-5, C-7, C-8). A purchase counts from its
        bill date; opening stock from the Indian date it was entered."""
        if variant_id not in self._stock:
            since = func.coalesce(
                purchases.c.bill_date, cast(func.timezone(IST.key, batches.c.received_at), Date)
            ).label("since")
            self._stock[variant_id] = self.conn.execute(
                select(
                    since,
                    batches.c.qty_received.label("qty"),
                    batches.c.unit_cost_paise,
                    batches.c.created_at,
                    purchases.c.id.label("purchase_id"),
                )
                .outerjoin(purchase_lines, purchase_lines.c.id == batches.c.purchase_line_id)
                .outerjoin(purchases, purchases.c.id == purchase_lines.c.purchase_id)
                .where(
                    batches.c.variant_id == variant_id,
                    batches.c.unit_cost_paise > 0,
                    or_(
                        batches.c.origin == "opening",
                        (batches.c.origin == "purchase") & (purchases.c.status == "active"),
                    ),
                )
                .order_by(since.desc(), batches.c.created_at.desc())
            ).fetchall()
        return self._stock[variant_id]

    def cost(self, product_id, variant_id, sale_date: date | str, qty) -> Cost:
        product_id, variant_id = UUID(str(product_id)), UUID(str(variant_id))
        on = date.fromisoformat(sale_date) if isinstance(sale_date, str) else sale_date
        qty = Decimal(qty)
        c = self.choice(product_id, variant_id, on)
        if c is None:
            return Cost(None, missing=NO_CHOICE)
        if c.method == "entered":
            return Cost(extend(c.unit_cost_paise, qty), c.id)
        if c.method == "average_batch" and not get_settings().average_cost_enabled:
            return Cost(None, missing=AVERAGE_OFF)
        had = [b for b in self.stock(variant_id) if b.since <= on]
        if not had:
            return Cost(None, missing=NO_STOCK)
        if c.method == "average_batch":
            bought = sum(Decimal(b.qty) for b in had)
            value = sum(Decimal(b.qty) * b.unit_cost_paise for b in had)
            return Cost(round_half_up(value * qty / bought), c.id)  # rounded once, for the whole quantity (note 4.6)
        last = had[0]
        # One bill can hold the SKU twice. The app does not keep which line came last, so it does not guess.
        same = [
            b for b in had if (b.since, b.created_at, b.purchase_id) == (last.since, last.created_at, last.purchase_id)
        ]
        if len({b.unit_cost_paise for b in same}) > 1:
            return Cost(None, missing=UNCLEAR_BILL)
        return Cost(extend(last.unit_cost_paise, qty), c.id)


# ---------------------------------------------------------------------------------------------------------------
# Choices


class ChoiceIn(BaseModel):
    product_id: UUID | None = Field(default=None, description="For the whole product")
    variant_id: UUID | None = Field(default=None, description="For one SKU")
    start_date: date = Field(description="Sales from this date; earlier sales keep the earlier choice")
    method: Literal["latest_batch", "average_batch", "entered", "follow_product"]
    unit_cost_paise: int | None = Field(
        default=None, gt=0, description="Typed cost per piece: with transport and other charges, without GST"
    )

    @model_validator(mode="after")
    def _one_target(self):
        if (self.product_id is None) == (self.variant_id is None):
            raise ValueError("Give either product_id or variant_id.")
        return self


class ReplaceIn(BaseModel):
    start_date: date
    method: Literal["latest_batch", "average_batch", "entered", "follow_product"]
    unit_cost_paise: int | None = Field(default=None, gt=0)
    reason: str = Field(min_length=3, max_length=500)


def _check(body: "ChoiceIn | ReplaceIn | SeveralChoicesIn", for_sku: bool) -> None:
    if body.start_date > today_ist():
        raise validation("The start date is in the future.", "start_date")
    if body.method == "entered" and body.unit_cost_paise is None:
        raise validation("Enter the cost per piece.", "unit_cost_paise")
    if body.method != "entered" and body.unit_cost_paise is not None:
        raise validation("A cost is typed only with the 'entered' method.", "unit_cost_paise")
    if body.method == "follow_product" and not for_sku:
        raise validation("Only a single SKU can go back to following its product.", "method")
    if body.method == "average_batch" and not get_settings().average_cost_enabled:
        raise conflict("Weighted average cost is switched off until the CA accepts it (CA question 17).")


def _insert_choice(
    conn: Connection, user, product_id, variant_id, body: "ChoiceIn | ReplaceIn | SeveralChoicesIn"
) -> dict:
    try:
        with conn.begin_nested():
            r = conn.execute(
                insert(sku_cost_choices)
                .values(
                    product_id=product_id,
                    variant_id=variant_id,
                    start_date=body.start_date,
                    method=body.method,
                    unit_cost_paise=body.unit_cost_paise,
                    created_by=user.id,
                )
                .returning(sku_cost_choices)
            ).first()
    except IntegrityError as e:
        if getattr(e.orig.diag, "constraint_name", "") != "uq_sku_cost_choices_in_force":
            raise
        raise conflict("There is already a choice from this date. Replace that one, with a reason.") from None
    return row(r)


def _create_choice(conn: Connection, user, body: ChoiceIn) -> dict:
    product_id = body.product_id
    if body.variant_id:
        product_id = conn.execute(select(variants.c.product_id).where(variants.c.id == body.variant_id)).scalar()
        if product_id is None:
            raise not_found("Variant")
    elif conn.execute(select(products.c.id).where(products.c.id == product_id)).first() is None:
        raise not_found("Product")
    _check(body, for_sku=body.variant_id is not None)
    out = _insert_choice(conn, user, product_id, body.variant_id, body)
    audit(conn, user.id, "sku_cost.chosen", "sku_cost_choices", out["id"], body.model_dump(mode="json"))
    return out


@router.post("/sku-costs", status_code=201)
def create_choice(
    body: ChoiceIn, user: CurrentUser = Depends(owner_only), key: str = Depends(idempotency.required_key)
):
    """Choose how a product's or a SKU's cost is worked out, from a date. Saved costs do not change; sales without a
    cost are filled separately, after a preview. Later imports use the choice on their own."""
    return idempotency.run(
        user, key, "POST /sku-costs", body.model_dump(mode="json"), lambda conn: _create_choice(conn, user, body)
    )


class SeveralIn(BaseModel):
    product_ids: list[UUID] = Field(min_length=1, max_length=500)


class SeveralChoicesIn(SeveralIn):
    """One method for several products. A typed cost is set one product at a time (screen note P-2)."""

    start_date: date
    method: Literal["latest_batch", "average_batch"]
    unit_cost_paise: None = None


def _with_and_without_choice(conn: Connection, ids: list[UUID]) -> tuple[list, list]:
    """The products to set, and those left alone because they have a choice of their own, whatever its start date
    (screen note P-3 and 4.2). A choice for one SKU does not count."""
    has_one = (
        select(sku_cost_choices.c.id)
        .where(
            sku_cost_choices.c.product_id == products.c.id,
            sku_cost_choices.c.variant_id.is_(None),
            sku_cost_choices.c.replaced_at.is_(None),
        )
        .exists()
    )
    found = conn.execute(
        select(products.c.id, products.c.name, has_one.label("has_one"))
        .where(products.c.id.in_(ids))
        .order_by(products.c.name, products.c.id)
    ).fetchall()
    if len(found) != len(set(ids)):
        raise not_found("Product")
    return [p for p in found if not p.has_one], [p for p in found if p.has_one]


def _several(to_set: list, left: list) -> dict:
    return {
        "product_ids": [p.id for p in to_set],
        "left_alone": [{"product_id": p.id, "name": p.name} for p in left],
    }


@router.post("/sku-costs/several/preview")
def preview_several(body: SeveralIn, user: CurrentUser = Depends(owner_only)):
    """Which of these products would get the method, and which already have one and are left alone. Saves nothing."""
    with tx() as conn:
        out = _several(*_with_and_without_choice(conn, body.product_ids))
    return respond(out, user)


def _create_several(conn: Connection, user, body: SeveralChoicesIn) -> dict:
    _check(body, for_sku=False)
    to_set, left = _with_and_without_choice(conn, body.product_ids)
    for p in to_set:
        out = _insert_choice(conn, user, p.id, None, body)
        detail = {"product_id": str(p.id), "start_date": body.start_date.isoformat(), "method": body.method}
        audit(conn, user.id, "sku_cost.chosen", "sku_cost_choices", out["id"], detail)
    return jsonable(_several(to_set, left))


@router.post("/sku-costs/several", status_code=201)
def create_several(
    body: SeveralChoicesIn, user: CurrentUser = Depends(owner_only), key: str = Depends(idempotency.required_key)
):
    """Set one method for several products at once. Products that already have a method are left alone."""
    return idempotency.run(
        user,
        key,
        "POST /sku-costs/several",
        body.model_dump(mode="json"),
        lambda conn: _create_several(conn, user, body),
    )


def _retire(conn: Connection, user, choice_id: UUID, reason: str):
    """Take a choice out of force. It stays in the history with the reason."""
    old = conn.execute(select(sku_cost_choices).where(sku_cost_choices.c.id == choice_id).with_for_update()).first()
    if old is None:
        raise not_found("Cost choice")
    if old.replaced_at is not None:
        raise conflict("This choice has already been replaced or removed.")
    return conn.execute(
        update(sku_cost_choices)
        .where(sku_cost_choices.c.id == choice_id)
        .values(replaced_at=func.now(), replaced_by=user.id, replaced_reason=reason, updated_at=func.now())
        .returning(sku_cost_choices)
    ).first()


def _replace_choice(conn: Connection, user, choice_id: UUID, body: ReplaceIn) -> dict:
    old = _retire(conn, user, choice_id, body.reason)
    _check(body, for_sku=old.variant_id is not None)
    out = _insert_choice(conn, user, old.product_id, old.variant_id, body)
    conn.execute(update(sku_cost_choices).where(sku_cost_choices.c.id == choice_id).values(replacement_id=out["id"]))
    audit(
        conn,
        user.id,
        "sku_cost.replaced",
        "sku_cost_choices",
        out["id"],
        {"replaces": str(choice_id), **body.model_dump(mode="json")},
    )
    return out


@router.post("/sku-costs/{choice_id}/replace", status_code=201)
def replace_choice(
    choice_id: UUID,
    body: ReplaceIn,
    user: CurrentUser = Depends(owner_only),
    key: str = Depends(idempotency.required_key),
):
    """Put a wrong choice right, with a reason. The old one stays in the history; saved costs do not change."""
    return idempotency.run(
        user,
        key,
        f"POST /sku-costs/{choice_id}/replace",
        body.model_dump(mode="json"),
        lambda conn: _replace_choice(conn, user, choice_id, body),
    )


class RemoveIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


def _remove_choice(conn: Connection, user, choice_id: UUID, body: RemoveIn) -> dict:
    old = _retire(conn, user, choice_id, body.reason)
    audit(conn, user.id, "sku_cost.removed", "sku_cost_choices", choice_id, {"reason": body.reason})
    return row(old)


@router.post("/sku-costs/{choice_id}/remove")
def remove_choice(
    choice_id: UUID,
    body: RemoveIn,
    user: CurrentUser = Depends(owner_only),
    key: str = Depends(idempotency.required_key),
):
    """Take away a choice made by mistake, with a reason. The choice before it applies again; with none, later imports
    are without cost. It stays in the history, and saved costs do not change."""
    return idempotency.run(
        user,
        key,
        f"POST /sku-costs/{choice_id}/remove",
        body.model_dump(mode="json"),
        lambda conn: _remove_choice(conn, user, choice_id, body),
        200,
    )


# ---------------------------------------------------------------------------------------------------------------
# Filling sales without a cost, and changing saved costs


class Scope(BaseModel):
    product_id: UUID | None = None
    product_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=500, description="Several products")
    variant_id: UUID | None = None
    from_date: date | None = Field(default=None, description="Sale date from")
    to_date: date | None = Field(default=None, description="Sale date to")


class ChangeScope(Scope):
    @model_validator(mode="after")
    def _a_target(self):
        if self.product_id is None and self.variant_id is None:
            raise ValueError("Give product_id or variant_id.")
        return self


class FillIn(Scope):
    expected_sales: int = Field(ge=1, description="'sales' from the preview")
    expected_cost_paise: int = Field(description="'cost_paise' from the preview")


class ChangeIn(ChangeScope):
    expected_sales: int = Field(ge=1, description="'sales' from the preview")
    expected_new_cost_paise: int = Field(description="'new_cost_paise' from the preview")
    reason: str = Field(min_length=3, max_length=500)


def _return_figures(sale, returns: list, cost: int) -> list[tuple]:
    """Each return's (row, cogs, returns_cost) for a sale of this cost: shared by quantity, the last pieces taking
    what is left, as when the return was entered. A piece that can be sold again takes its cost off; a damaged one
    is a loss (decision D)."""
    out, qty_back, cost_back = [], Decimal(0), 0
    for r in returns:
        qty = -Decimal(r.qty)
        part = cost - cost_back if qty_back + qty == sale.qty else prorate(cost, qty, sale.qty)
        qty_back, cost_back = qty_back + qty, cost_back + part
        out.append((r, -part if r.resellable else 0, 0 if r.resellable else part))
    return out


def _sales(conn: Connection, scope: Scope, basis: str, lock: bool) -> list:
    q = (
        select(sales_ledger)
        .where(
            sales_ledger.c.source == "import",
            sales_ledger.c.cogs_basis == basis,
            sales_ledger.c.variant_id.is_not(None),
        )
        .order_by(sales_ledger.c.sale_date, sales_ledger.c.source_ref)
    )
    for col, val in ((sales_ledger.c.product_id, scope.product_id), (sales_ledger.c.variant_id, scope.variant_id)):
        if val is not None:
            q = q.where(col == val)
    if scope.product_ids:
        q = q.where(sales_ledger.c.product_id.in_(scope.product_ids))
    if scope.from_date:
        q = q.where(sales_ledger.c.sale_date >= scope.from_date)
    if scope.to_date:
        q = q.where(sales_ledger.c.sale_date <= scope.to_date)
    # Entering a return locks its sale row too, so a return can't slip in with the old cost.
    return conn.execute(q.with_for_update() if lock else q).fetchall()


def _returns_of(conn: Connection, sale_ids: list[UUID]) -> dict[UUID, list]:
    out = defaultdict(list)
    if sale_ids:
        for r in conn.execute(select(sales_ledger).where(sales_ledger.c.reverses_id.in_(sale_ids))):
            out[r.reverses_id].append(r)
    for rs in out.values():
        rs.sort(key=lambda r: int(r.source_ref.rsplit("/", 1)[1]))  # RETURN/<sale>/<n>, in the order entered
    return out


def _item(sale, cost: Cost) -> dict:
    return {
        "ledger_row_id": sale.id,
        "source_ref": sale.source_ref,
        "sale_date": sale.sale_date,
        "sku": sale.sku_snapshot,
        "item_name": sale.item_name,
        "qty": sale.qty,
        "cost_paise": cost.paise,
    }


def _set_cost(conn: Connection, sale, returns: list, cost: Cost) -> list[tuple]:
    """Write a sale's cost and its returns'. Gives back (row, new values) for each row written."""
    written = [(sale, {**cost.ledger_values(), "returns_cost_paise": 0})]
    for r, cogs, loss in _return_figures(sale, returns, cost.paise or 0):
        written.append((r, {**cost.ledger_values(), "cogs_paise": cogs, "returns_cost_paise": loss}))
    for r, values in written:
        conn.execute(update(sales_ledger).where(sales_ledger.c.id == r.id).values(**values, updated_at=func.now()))
    return written


def _plan_fill(conn: Connection, scope: Scope, lock: bool = False) -> tuple[dict, list]:
    costs = Costs(conn)
    found, missing = [], defaultdict(int)
    for sale in _sales(conn, scope, "unknown", lock):
        c = costs.cost(sale.product_id, sale.variant_id, sale.sale_date, sale.qty)
        if c.paise is None:
            missing[c.missing] += 1
        else:
            found.append((sale, c))
    return {
        "sales": len(found),
        "cost_paise": sum(c.paise for _, c in found),
        "still_without_cost": sum(missing.values()),
        "still_without_cost_by_reason": dict(missing),
        "items": [_item(s, c) for s, c in found[:ITEMS_SHOWN]],
    }, found


@router.post("/sku-costs/fill/preview")
def preview_fill(body: Scope, user: CurrentUser = Depends(owner_only)):
    """How many sales without a cost would get one, and the total. Saves nothing."""
    with tx() as conn:
        out, _ = _plan_fill(conn, body)
    return respond(out, user)


def _changed_since(out: dict) -> Exception:
    shown = {k: v for k, v in out.items() if k != "items"}
    return conflict("The figures have changed since the preview. Look at them again before saving.", shown)


def _fill(conn: Connection, user, body: FillIn) -> dict:
    out, found = _plan_fill(conn, body, lock=True)
    if (out["sales"], out["cost_paise"]) != (body.expected_sales, body.expected_cost_paise):
        raise _changed_since(out)
    returns = _returns_of(conn, [s.id for s, _ in found])
    for sale, c in found:
        _set_cost(conn, sale, returns[sale.id], c)
    audit(
        conn,
        user.id,
        "sku_cost.filled",
        "sales_ledger",
        None,
        {**body.model_dump(mode="json"), "sales": out["sales"], "cost_paise": out["cost_paise"]},
    )
    del out["items"]
    return out


@router.post("/sku-costs/fill")
def fill(body: FillIn, user: CurrentUser = Depends(owner_only), key: str = Depends(idempotency.required_key)):
    """Give a cost to the sales the preview counted. Refused if the figures are no longer what the owner saw."""
    return idempotency.run(
        user, key, "POST /sku-costs/fill", body.model_dump(mode="json"), lambda conn: _fill(conn, user, body), 200
    )


def _plan_change(conn: Connection, scope: ChangeScope, lock: bool = False) -> tuple[dict, list]:
    costs = Costs(conn)
    found = []
    for sale in _sales(conn, scope, "sku_cost", lock):
        c = costs.cost(sale.product_id, sale.variant_id, sale.sale_date, sale.qty)
        if c.paise != sale.cogs_paise:
            found.append((sale, c))
    return {
        "sales": len(found),
        "old_cost_paise": sum(s.cogs_paise for s, _ in found),
        "new_cost_paise": sum(c.paise or 0 for _, c in found),
        "left_without_cost": sum(c.paise is None for _, c in found),
        "items": [
            {**_item(s, c), "old_cost_paise": s.cogs_paise, "missing": c.missing} for s, c in found[:ITEMS_SHOWN]
        ],
    }, found


@router.post("/sku-costs/change/preview")
def preview_change(body: ChangeScope, user: CurrentUser = Depends(owner_only)):
    """Saved costs that would be different if worked out again now, old and new. Saves nothing. A sale that no longer
    has a cost (its purchase was reversed) shows ``cost_paise`` null and would go back to "without cost"."""
    with tx() as conn:
        out, _ = _plan_change(conn, body)
    return respond(out, user)


def _change(conn: Connection, user, body: ChangeIn) -> dict:
    out, found = _plan_change(conn, body, lock=True)
    if (out["sales"], out["new_cost_paise"]) != (body.expected_sales, body.expected_new_cost_paise):
        raise _changed_since(out)
    returns = _returns_of(conn, [s.id for s, _ in found])
    history = []
    for sale, c in found:
        for r, new in _set_cost(conn, sale, returns[sale.id], c):
            history.append(
                {
                    "ledger_row_id": r.id,
                    "source_ref": r.source_ref,
                    "sale_date": r.sale_date,
                    "product_id": r.product_id,
                    "variant_id": r.variant_id,
                    "old_cogs_paise": r.cogs_paise,
                    "old_returns_cost_paise": r.returns_cost_paise,
                    "new_cogs_paise": new["cogs_paise"],
                    "new_returns_cost_paise": new["returns_cost_paise"],
                    "new_cogs_basis": new["cogs_basis"],
                    "old_choice_id": r.cost_choice_id,
                    "new_choice_id": new["cost_choice_id"],
                    "reason": body.reason,
                    "created_by": user.id,
                }
            )
    conn.execute(insert(sku_cost_changes), history)
    del out["items"]
    audit(conn, user.id, "sku_cost.changed", "sales_ledger", None, {**body.model_dump(mode="json"), **out})
    return out


@router.post("/sku-costs/change")
def change(body: ChangeIn, user: CurrentUser = Depends(owner_only), key: str = Depends(idempotency.required_key)):
    """Save the new costs the preview showed, with a reason. Every old figure is kept in the history."""
    return idempotency.run(
        user, key, "POST /sku-costs/change", body.model_dump(mode="json"), lambda conn: _change(conn, user, body), 200
    )


# ---------------------------------------------------------------------------------------------------------------
# Reading


@router.get("/sku-costs")
def list_costs(
    q: str | None = Query(None, description="Product name"),
    without_cost: bool = Query(False, description="Only products with sales that have no cost"),
    page: Page = Depends(),
    user: CurrentUser = Depends(owner_only),
):
    """Products by name, with the product's choice in force today and how many of its imported sales have no cost."""
    missing = (
        select(sales_ledger.c.product_id, func.count().label("n"))
        .where(sales_ledger.c.source == "import", sales_ledger.c.cogs_basis == "unknown")
        .group_by(sales_ledger.c.product_id)
        .subquery()
    )
    n = func.coalesce(missing.c.n, 0).label("sales_without_cost")
    query = select(products.c.id, products.c.name, products.c.status, n).outerjoin(
        missing, missing.c.product_id == products.c.id
    )
    if q:
        query = query.where(products.c.name.icontains(q, autoescape=True))
    if without_cost:
        query = query.where(missing.c.n > 0)
    with tx() as conn:
        found, nxt = paginate(conn, query, page, {"name": products.c.name}, "name", products.c.id)
        chosen = {
            r.product_id: row(r)
            for r in conn.execute(
                select(sku_cost_choices)
                .where(
                    sku_cost_choices.c.product_id.in_([p.id for p in found]),
                    sku_cost_choices.c.variant_id.is_(None),
                    sku_cost_choices.c.replaced_at.is_(None),
                )
                .order_by(sku_cost_choices.c.start_date)  # the latest start wins
            )
        }
        items = [{**row(p), "choice": chosen.get(p.id)} for p in found]
    return respond(
        {
            "items": items,
            "average_cost_enabled": get_settings().average_cost_enabled,
            "next_cursor": nxt,
            **page.totals(),
        },
        user,
    )


@router.get("/sku-costs/changes")
def list_changes(product_id: UUID | None = None, page: Page = Depends(), user: CurrentUser = Depends(owner_only)):
    """The history of changed costs: old and new figures, and the reason."""
    q = select(sku_cost_changes)
    if product_id:
        q = q.where(sku_cost_changes.c.product_id == product_id)
    with tx() as conn:
        items, nxt = paginate(
            conn, q, page, {"created_at": sku_cost_changes.c.created_at}, "-created_at", sku_cost_changes.c.id
        )
    return respond({"items": rows(items), "next_cursor": nxt, **page.totals()}, user)


@router.get("/sku-costs/products/{product_id}")
def get_product_costs(product_id: UUID, user: CurrentUser = Depends(owner_only)):
    """One product: its choices, each SKU's choice and cost per piece today, and the choices replaced or removed."""
    with tx() as conn:
        p = conn.execute(select(products.c.id, products.c.name).where(products.c.id == product_id)).first()
        if p is None:
            raise not_found("Product")
        choices = rows(
            conn.execute(
                select(sku_cost_choices)
                .where(sku_cost_choices.c.product_id == product_id)
                .order_by(sku_cost_choices.c.start_date.desc(), sku_cost_choices.c.created_at.desc())
            )
        )
        costs, today = Costs(conn), today_ist()
        skus = []
        for v in conn.execute(
            select(variants.c.id, variants.c.sku, variants.c.status)
            .where(variants.c.product_id == product_id)
            .order_by(variants.c.sku)
        ).fetchall():
            c, now = costs.choice(product_id, v.id, today), costs.cost(product_id, v.id, today, 1)
            skus.append(
                {
                    "variant_id": v.id,
                    "sku": v.sku,
                    "status": v.status,
                    "choice_id": c.id if c else None,
                    "method": c.method if c else None,
                    "own_choice": bool(c and c.variant_id),
                    "unit_cost_paise": now.paise,
                    "missing": now.missing,
                }
            )
    return respond(
        {
            "product_id": p.id,
            "name": p.name,
            "average_cost_enabled": get_settings().average_cost_enabled,
            "choices": [c for c in choices if c["replaced_at"] is None],
            "replaced": [c for c in choices if c["replaced_at"] is not None],
            "skus": skus,
        },
        user,
    )
