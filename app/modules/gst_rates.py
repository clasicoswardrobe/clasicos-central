"""Versioned GST rate rules.

A rule applies to a category or to an HSN prefix (for example '62' for woven apparel, or '6204').
It gives a flat rate, or a threshold rate: `rate_below` when the per-piece value is at or below
`threshold_paise`, else `rate_above`. Rules are never edited. A change is a new rule with a later
`effective_from`, and each invoice line stores the rate and rule it used, so old invoices never change.

Choosing a rule for a product on a date: among rules in effect on that date, the longest HSN prefix
that matches the product's HSN wins. If none matches, the product's category rule is used. If there
is no rule at all, the product's own gst_rate is used.

The CA has two questions to answer, and the answers are stored on each rule, not fixed in code:
* threshold_basis: whether the test uses the GST-inclusive price ('price_incl_gst') or the value
  before GST ('taxable_value'). For 'taxable_value' the value is worked out at rate_below; see the README.
* threshold_after_discount: whether the test uses the price after line and invoice discounts.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import Connection, delete, exists, insert, or_, select
from sqlalchemy.exc import IntegrityError

from app.auth.deps import CurrentUser, current_user, owner_only
from app.core import validators as v
from app.core.audit import audit
from app.core.errors import conflict, not_found, validation
from app.core.fy import today_ist
from app.core.money import round_half_up
from app.core.serialize import respond, rows
from app.db import tx
from app.tables import categories, gst_rate_rules, invoice_lines, invoices, products, variants

router = APIRouter(tags=["gst rates"])


@dataclass
class Resolved:
    rate: Decimal | None
    rule_id: UUID | None
    test_value_paise: int | None
    source: str  # 'hsn_rule', 'category_rule', 'product', 'none'
    slab: str | None = None  # 'below' or 'above' when a threshold rule applied


def rules_in_effect(conn: Connection, category_id, hsn: str | None, on: date) -> list:
    q = select(gst_rate_rules).where(gst_rate_rules.c.effective_from <= on, or_(
        gst_rate_rules.c.category_id == category_id, gst_rate_rules.c.hsn_prefix.is_not(None)))
    out = []
    for r in conn.execute(q):
        if r.hsn_prefix is not None and not (hsn and hsn.startswith(r.hsn_prefix)):
            continue
        out.append(r)
    return out


def pick_rule(candidates: list):
    hsn_rules = [r for r in candidates if r.hsn_prefix is not None]
    if hsn_rules:
        return max(hsn_rules, key=lambda r: (len(r.hsn_prefix), r.effective_from))
    cat_rules = [r for r in candidates if r.category_id is not None]
    return max(cat_rules, key=lambda r: r.effective_from) if cat_rules else None


def apply_rule(rule, unit_before_discount: Decimal, unit_after_discount: Decimal) -> tuple[Decimal, int | None]:
    if rule.threshold_paise is None:
        return rule.rate_below, None
    value = unit_after_discount if rule.threshold_after_discount else unit_before_discount
    if rule.threshold_basis == "taxable_value":
        test = round_half_up(Decimal(value) * 100 / (Decimal(100) + rule.rate_below))
    else:
        test = round_half_up(Decimal(value))
    return (rule.rate_below if test <= rule.threshold_paise else rule.rate_above), test


def resolve(conn: Connection, category_id, hsn: str | None, product_rate: Decimal | None, on: date,
            unit_before_discount: Decimal, unit_after_discount: Decimal) -> Resolved:
    rule = pick_rule(rules_in_effect(conn, category_id, hsn, on))
    if rule is not None:
        rate, test = apply_rule(rule, unit_before_discount, unit_after_discount)
        slab = None if test is None else ("below" if test <= rule.threshold_paise else "above")
        return Resolved(rate, rule.id, test, "hsn_rule" if rule.hsn_prefix else "category_rule", slab)
    if product_rate is not None:
        return Resolved(product_rate, None, None, "product")
    return Resolved(None, None, None, "none")


# ---------------------------------------------------------------- endpoints

class RuleIn(BaseModel):
    category_id: UUID | None = None
    hsn_prefix: str | None = Field(default=None, description="2, 4, 6 or 8 digits")
    threshold_paise: int | None = Field(default=None, gt=0, description="Per piece, e.g. 250000 for Rs 2,500")
    rate_below: Decimal = Field(description="Flat rate, or the rate at or below the threshold")
    rate_above: Decimal | None = None
    threshold_basis: Literal["price_incl_gst", "taxable_value"] | None = None
    threshold_after_discount: bool | None = None
    effective_from: date
    notes: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _shape(self):
        if (self.category_id is None) == (self.hsn_prefix is None):
            raise ValueError("Give exactly one of category_id or hsn_prefix.")
        parts = [self.rate_above, self.threshold_basis, self.threshold_after_discount]
        if self.threshold_paise is None and any(p is not None for p in parts):
            raise ValueError("rate_above, threshold_basis and threshold_after_discount need a threshold_paise.")
        if self.threshold_paise is not None and any(p is None for p in parts):
            raise ValueError("A threshold rule needs rate_above, threshold_basis and threshold_after_discount "
                             "(the CA confirms the last two).")
        return self


def _rule_out(conn, r) -> dict:
    d = dict(r._mapping)
    if r.category_id:
        d["category_code"] = conn.execute(select(categories.c.code).where(categories.c.id == r.category_id)).scalar()
    d["used_by_invoice_lines"] = conn.execute(select(exists().where(
        invoice_lines.c.gst_rate_rule_id == r.id))).scalar()
    return d


@router.get("/gst-rates")
def list_rules(category_id: UUID | None = None, hsn_prefix: str | None = None,
               as_of: date | None = Query(None, description="Only rules in effect on this date"),
               user: CurrentUser = Depends(current_user)):
    q = select(gst_rate_rules).order_by(gst_rate_rules.c.hsn_prefix.nulls_last(), gst_rate_rules.c.category_id,
                                        gst_rate_rules.c.effective_from.desc())
    if category_id:
        q = q.where(gst_rate_rules.c.category_id == category_id)
    if hsn_prefix:
        q = q.where(gst_rate_rules.c.hsn_prefix == hsn_prefix)
    with tx() as conn:
        items = [_rule_out(conn, r) for r in conn.execute(q)]
        if as_of:
            # keep only the latest version of each target that is in effect on as_of
            latest: dict = {}
            for it in items:
                if it["effective_from"] > as_of:
                    continue
                key = (it["category_id"], it["hsn_prefix"])
                if key not in latest or it["effective_from"] > latest[key]["effective_from"]:
                    latest[key] = it
            items = list(latest.values())
    return respond({"items": items, "next_cursor": None, "total_estimate": len(items), "total_is_capped": False}, user)


@router.post("/gst-rates", status_code=201)
def create_rule(body: RuleIn, user: CurrentUser = Depends(owner_only)):
    rate_below = v.gst_rate(body.rate_below, "rate_below")
    rate_above = v.gst_rate(body.rate_above, "rate_above")
    if body.hsn_prefix is not None and not (body.hsn_prefix.isdigit() and len(body.hsn_prefix) in (2, 4, 6, 8)):
        raise validation("HSN prefix must be 2, 4, 6 or 8 digits.", "hsn_prefix")
    with tx() as conn:
        if body.category_id and conn.execute(select(categories.c.id).where(categories.c.id == body.category_id)).first() is None:
            raise validation("Category not found.", "category_id")
        # A rule may start in the past only if no invoice has been issued since that date:
        # a backdated rate would disagree with invoices that are already final.
        if body.effective_from < today_ist() and conn.execute(select(exists().where(
                invoices.c.invoice_date >= body.effective_from))).scalar():
            raise conflict("Invoices have already been issued on or after that date; start the new rate today "
                           "or later. Issued invoices keep the rate they were issued with.")
        try:
            with conn.begin_nested():
                r = conn.execute(insert(gst_rate_rules).values(
                    category_id=body.category_id, hsn_prefix=body.hsn_prefix, threshold_paise=body.threshold_paise,
                    rate_below=rate_below, rate_above=rate_above, threshold_basis=body.threshold_basis,
                    threshold_after_discount=body.threshold_after_discount, effective_from=body.effective_from,
                    notes=body.notes, created_by=user.id).returning(gst_rate_rules)).first()
        except IntegrityError:
            raise conflict("A rule for this category or HSN prefix already starts on that date.")
        audit(conn, user.id, "gst_rate.created", "gst_rate_rule", r.id, {
            "category_id": str(body.category_id) if body.category_id else None, "hsn_prefix": body.hsn_prefix,
            "threshold_paise": body.threshold_paise, "rate_below": str(rate_below),
            "rate_above": str(rate_above) if rate_above is not None else None,
            "threshold_basis": body.threshold_basis, "threshold_after_discount": body.threshold_after_discount,
            "effective_from": body.effective_from.isoformat()})
        out = _rule_out(conn, r)
    return respond(out, user, 201)


@router.delete("/gst-rates/{rule_id}")
def delete_rule(rule_id: UUID, user: CurrentUser = Depends(owner_only)):
    """Only a rule that no invoice has used can be removed (e.g. one entered by mistake)."""
    with tx() as conn:
        r = conn.execute(select(gst_rate_rules).where(gst_rate_rules.c.id == rule_id).with_for_update()).first()
        if r is None:
            raise not_found("GST rate rule")
        if conn.execute(select(exists().where(invoice_lines.c.gst_rate_rule_id == rule_id))).scalar():
            raise conflict("Invoices have used this rule, so it cannot be removed. Add a new rule with a later "
                           "effective_from instead.")
        conn.execute(delete(gst_rate_rules).where(gst_rate_rules.c.id == rule_id))
        audit(conn, user.id, "gst_rate.deleted", "gst_rate_rule", rule_id,
              {"effective_from": r.effective_from.isoformat(), "rate_below": str(r.rate_below)})
    return respond({"ok": True}, user)


@router.get("/gst-rates/resolve")
def resolve_ep(variant_id: UUID, unit_price_paise: int | None = Query(None, ge=0),
               discount_per_unit_paise: int = Query(0, ge=0), on: date | None = None,
               user: CurrentUser = Depends(current_user)):
    """Preview the rate an invoice line would get (for checking rules with the CA)."""
    with tx() as conn:
        r = conn.execute(select(variants.c.selling_price_paise, products.c.category_id, products.c.hsn_code,
                                products.c.gst_rate).join(products, products.c.id == variants.c.product_id)
                         .where(variants.c.id == variant_id)).first()
        if r is None:
            raise not_found("Variant")
        price = r.selling_price_paise if unit_price_paise is None else unit_price_paise
        res = resolve(conn, r.category_id, r.hsn_code, r.gst_rate, on or today_ist(), Decimal(price),
                      Decimal(max(price - discount_per_unit_paise, 0)))
    return respond({"variant_id": variant_id, "hsn_code": r.hsn_code, "unit_price_paise": price,
                    "discount_per_unit_paise": discount_per_unit_paise, "gst_rate": res.rate,
                    "rule_id": res.rule_id, "source": res.source, "test_value_paise": res.test_value_paise}, user)
