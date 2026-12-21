"""Categories, products, variants and price history (spec 4.4 to 4.6, 4.19)."""
import re
from datetime import date
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import BigInteger, Connection, cast, exists, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.auth.deps import CurrentUser, current_user, owner_only
from app.core import validators as v
from app.core.audit import audit
from app.core.errors import conflict, not_found, validation
from app.core.pagination import Page, paginate
from app.core.serialize import respond, rows
from app.db import tx
from app.tables import (
    batches, categories, invoice_lines, locations, price_history, products, stock_balances, variants,
)

router = APIRouter(tags=["catalogue"])

FIELD_TYPES = {"text", "number", "enum", "date"}
KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


# ---------------------------------------------------------------- categories

class FieldDef(BaseModel):
    key: str
    label: str
    type: Literal["text", "number", "enum", "date"]
    required: bool = False
    options: list[str] | None = None


class CategoryIn(BaseModel):
    code: str = Field(min_length=2, max_length=40, pattern=r"^[a-z0-9_\-]+$")
    name: str = Field(min_length=1, max_length=200)
    field_definitions: list[FieldDef] = []
    variant_axes: list[str] = []
    hsn_default: str | None = None
    gst_rate_default: Decimal | None = None
    qty_unit: Literal["piece", "metre"] = "piece"


class CategoryPatch(BaseModel):
    name: str | None = None
    field_definitions: list[FieldDef] | None = None
    variant_axes: list[str] | None = None
    hsn_default: str | None = None
    gst_rate_default: Decimal | None = None


def _check_defs(defs: list[FieldDef], axes: list[str]) -> None:
    keys = [d.key for d in defs]
    if len(set(keys)) != len(keys):
        raise validation("Field keys must be unique.", "field_definitions")
    for i, d in enumerate(defs):
        if not KEY_RE.match(d.key):
            raise validation("Field key must be lowercase letters, digits and underscores.", f"field_definitions[{i}].key")
        if d.type == "enum" and not d.options:
            raise validation("An enum field needs options.", f"field_definitions[{i}].options")
    if len(set(axes)) != len(axes):
        raise validation("Variant axes must be unique.", "variant_axes")
    for i, a in enumerate(axes):
        if not KEY_RE.match(a):
            raise validation("Axis key must be lowercase letters, digits and underscores.", f"variant_axes[{i}]")


def get_category(conn: Connection, category_id) -> dict:
    r = conn.execute(select(categories).where(categories.c.id == category_id)).first()
    if r is None:
        raise not_found("Category")
    return dict(r._mapping)


@router.get("/categories")
def list_categories(user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        r = conn.execute(select(categories).order_by(categories.c.name)).fetchall()
    return respond({"items": rows(r), "next_cursor": None}, user)


@router.get("/categories/{category_id}")
def get_category_ep(category_id: UUID, user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        return respond(get_category(conn, category_id), user)


@router.post("/categories", status_code=201)
def create_category(body: CategoryIn, user: CurrentUser = Depends(owner_only)):
    _check_defs(body.field_definitions, body.variant_axes)
    try:
        with tx() as conn:
            r = conn.execute(insert(categories).values(
                code=body.code, name=body.name,
                field_definitions=[d.model_dump(exclude_none=True) for d in body.field_definitions],
                variant_axes=body.variant_axes, hsn_default=v.hsn(body.hsn_default, "hsn_default"),
                gst_rate_default=v.gst_rate(body.gst_rate_default, "gst_rate_default"),
                qty_unit=body.qty_unit, created_by=user.id,
            ).returning(categories)).first()
    except IntegrityError:
        raise conflict("A category with that code already exists.")
    return respond(r._mapping, user, 201)


@router.patch("/categories/{category_id}")
def patch_category(category_id: UUID, body: CategoryPatch, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        cat = conn.execute(select(categories).where(categories.c.id == category_id).with_for_update()).first()
        if cat is None:
            raise not_found("Category")
        values: dict[str, Any] = {}
        has_products = conn.execute(select(exists().where(products.c.category_id == category_id))).scalar()
        bump = False
        if body.name is not None:
            values["name"] = body.name
        if body.hsn_default is not None:
            values["hsn_default"] = v.hsn(body.hsn_default, "hsn_default")
        if body.gst_rate_default is not None:
            values["gst_rate_default"] = v.gst_rate(body.gst_rate_default, "gst_rate_default")
        axes = body.variant_axes if body.variant_axes is not None else list(cat.variant_axes)
        if body.field_definitions is not None:
            new = body.field_definitions
            _check_defs(new, axes)
            old = {d["key"]: d for d in cat.field_definitions}
            new_by_key = {d.key: d for d in new}
            for key, od in old.items():
                nd = new_by_key.get(key)
                used = has_products and conn.execute(select(exists().where(
                    products.c.category_id == category_id, products.c.attributes.has_key(key)))).scalar()
                if nd is None and used:
                    raise conflict(f"Field '{key}' is used by existing products and cannot be removed.")
                if nd is not None and nd.type != od["type"] and used:
                    raise conflict(f"Field '{key}' is used by existing products; its type cannot change.")
            for key, nd in new_by_key.items():
                if key not in old and nd.required and has_products:
                    raise conflict(f"New field '{key}' must be optional because products already exist.")
            values["field_definitions"] = [d.model_dump(exclude_none=True) for d in new]
            bump = values["field_definitions"] != list(cat.field_definitions)
        if body.variant_axes is not None:
            _check_defs(body.field_definitions or [FieldDef(**d) for d in cat.field_definitions], axes)
            removed = set(cat.variant_axes) - set(axes)
            for a in removed:
                used = conn.execute(select(exists().where(
                    variants.c.product_id == products.c.id, products.c.category_id == category_id,
                    variants.c.attributes.has_key(a)))).scalar()
                if used:
                    raise conflict(f"Axis '{a}' is used by existing variants and cannot be removed.")
            values["variant_axes"] = axes
            bump = bump or axes != list(cat.variant_axes)
        if bump:
            values["version"] = cat.version + 1
        if values:
            r = conn.execute(update(categories).where(categories.c.id == category_id)
                             .values(**values, updated_at=func.now()).returning(categories)).first()
        else:
            r = cat
    return respond(r._mapping, user)


# ---------------------------------------------------------------- attributes

def validate_attributes(defs: list[dict], attrs: dict, partial: bool = False, lenient: bool = False) -> dict:
    """Check values against the category's field definitions. ``lenient`` keeps unknown
    keys and skips required checks (used by the Shopify import)."""
    attrs = dict(attrs or {})
    by_key = {d["key"]: d for d in defs}
    out: dict[str, Any] = {}
    for k, val in attrs.items():
        d = by_key.get(k)
        if d is None:
            if lenient:
                out[k] = val
                continue
            raise validation(f"'{k}' is not a field of this category.", f"attributes.{k}")
        if val is None:
            continue
        t = d["type"]
        if t == "text":
            out[k] = str(val)
        elif t == "number":
            try:
                out[k] = float(val) if not isinstance(val, (int, float)) else val
            except (TypeError, ValueError):
                raise validation(f"'{d['label']}' must be a number.", f"attributes.{k}")
        elif t == "enum":
            if str(val) not in (d.get("options") or []):
                raise validation(f"'{d['label']}' must be one of: {', '.join(d.get('options') or [])}.", f"attributes.{k}")
            out[k] = str(val)
        elif t == "date":
            try:
                date.fromisoformat(str(val))
            except ValueError:
                raise validation(f"'{d['label']}' must be a date (YYYY-MM-DD).", f"attributes.{k}")
            out[k] = str(val)
    if not partial and not lenient:
        missing = [d["key"] for d in defs if d.get("required") and d["key"] not in out]
        if missing:
            raise validation("Required fields are missing.", details=[
                {"field": f"attributes.{m}", "message": "required"} for m in missing])
    return out


def validate_axes(axes: list[str], attrs: dict, lenient: bool = False) -> dict:
    attrs = dict(attrs or {})
    out = {}
    for k, val in attrs.items():
        if k not in axes and not lenient:
            raise validation(f"'{k}' is not a variant axis of this category ({', '.join(axes)}).", f"attributes.{k}")
        if val is None or str(val).strip() == "":
            continue
        out[k] = str(val).strip()
    if not lenient:
        missing = [a for a in axes if a not in out]
        if missing:
            raise validation("Every variant axis needs a value.", details=[
                {"field": f"attributes.{m}", "message": "required"} for m in missing])
    return out


# ---------------------------------------------------------------- products

class ProductIn(BaseModel):
    category_id: UUID
    name: str = Field(min_length=1, max_length=300)
    description: str | None = None
    hsn_code: str | None = None
    gst_rate: Decimal | None = None
    attributes: dict[str, Any] = {}


class ProductPatch(BaseModel):
    category_id: UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    hsn_code: str | None = None
    gst_rate: Decimal | None = None
    attributes: dict[str, Any] | None = None
    status: Literal["active", "archived"] | None = None


def get_product(conn: Connection, product_id, lock: bool = False) -> dict:
    q = select(products).where(products.c.id == product_id)
    r = conn.execute(q.with_for_update() if lock else q).first()
    if r is None:
        raise not_found("Product")
    return dict(r._mapping)


def _variant_stock_cols(location_id: UUID | None):
    """Quantity on hand (sellable locations unless a location is given) and its value."""
    if location_id:
        qty = (select(func.coalesce(func.sum(stock_balances.c.qty_on_hand), 0))
               .where(stock_balances.c.variant_id == variants.c.id, stock_balances.c.location_id == location_id)
               .scalar_subquery())
        val = (select(func.coalesce(func.sum(batches.c.qty_remaining * batches.c.unit_cost_paise), 0))
               .where(batches.c.variant_id == variants.c.id, batches.c.location_id == location_id)
               .scalar_subquery())
    else:
        sellable = select(locations.c.id).where(locations.c.type.in_(["godown", "store"]))
        qty = (select(func.coalesce(func.sum(stock_balances.c.qty_on_hand), 0))
               .where(stock_balances.c.variant_id == variants.c.id, stock_balances.c.location_id.in_(sellable))
               .scalar_subquery())
        val = (select(func.coalesce(func.sum(batches.c.qty_remaining * batches.c.unit_cost_paise), 0))
               .where(batches.c.variant_id == variants.c.id, batches.c.location_id.in_(sellable))
               .scalar_subquery())
    return qty.label("qty_on_hand"), cast(func.round(val), BigInteger).label("stock_value_paise")


def product_with_variants(conn: Connection, product_id) -> dict:
    p = get_product(conn, product_id)
    qty, val = _variant_stock_cols(None)
    p["variants"] = rows(conn.execute(select(variants, qty, val).where(variants.c.product_id == product_id)
                                      .order_by(variants.c.sku)))
    return p


@router.get("/products")
def list_products(
    category: str | None = None, status: Literal["active", "archived"] | None = None, q: str | None = None,
    hsn: str | None = None, without_hsn: bool = False, page: Page = Depends(),
    user: CurrentUser = Depends(current_user),
):
    query = select(products, categories.c.code.label("category_code")).join(categories)
    if category:
        try:
            query = query.where(categories.c.id == UUID(category))
        except ValueError:
            query = query.where(categories.c.code == category)
    if status:
        query = query.where(products.c.status == status)
    if q:
        like = f"%{q}%"
        query = query.where(or_(products.c.name.ilike(like), exists().where(
            variants.c.product_id == products.c.id, variants.c.sku.ilike(like))))
    if hsn:
        query = query.where(products.c.hsn_code == hsn)
    if without_hsn:
        query = query.where(products.c.hsn_code.is_(None))
    with tx() as conn:
        items, nxt = paginate(conn, query, page, {"name": products.c.name, "created_at": products.c.created_at},
                              "name", products.c.id)
    return respond({"items": rows(items), "next_cursor": nxt}, user)


@router.post("/products", status_code=201)
def create_product(body: ProductIn, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        cat = get_category(conn, body.category_id)
        attrs = validate_attributes(cat["field_definitions"], body.attributes)
        r = conn.execute(insert(products).values(
            category_id=cat["id"], name=body.name, description=body.description,
            hsn_code=v.hsn(body.hsn_code) or cat["hsn_default"],
            gst_rate=v.gst_rate(body.gst_rate) if body.gst_rate is not None else cat["gst_rate_default"],
            attributes=attrs, created_by=user.id,
        ).returning(products.c.id)).first()
        out = product_with_variants(conn, r.id)
    return respond(out, user, 201)


@router.get("/products/{product_id}")
def get_product_ep(product_id: UUID, user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        return respond(product_with_variants(conn, product_id), user)


@router.patch("/products/{product_id}")
def patch_product(product_id: UUID, body: ProductPatch, user: CurrentUser = Depends(owner_only)):
    values = body.model_dump(exclude_unset=True)
    with tx() as conn:
        p = get_product(conn, product_id, lock=True)
        cat_id = p["category_id"]
        if "category_id" in values and values["category_id"] != p["category_id"]:
            has_variants = conn.execute(select(exists().where(variants.c.product_id == product_id))).scalar()
            if has_variants:
                raise conflict("The category cannot change once the product has variants.")
            cat_id = values["category_id"]
        cat = get_category(conn, cat_id)
        if "attributes" in values:
            values["attributes"] = validate_attributes(cat["field_definitions"], values["attributes"] or {})
        if "hsn_code" in values:
            values["hsn_code"] = v.hsn(values["hsn_code"])
        if "gst_rate" in values:
            values["gst_rate"] = v.gst_rate(values["gst_rate"])
        if values:
            conn.execute(update(products).where(products.c.id == product_id).values(**values, updated_at=func.now()))
            audit(conn, user.id, "product.updated", "product", product_id, {"fields": sorted(values)})
        out = product_with_variants(conn, product_id)
    return respond(out, user)


@router.post("/products/{product_id}/archive")
def archive_product(product_id: UUID, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        get_product(conn, product_id, lock=True)
        conn.execute(update(products).where(products.c.id == product_id).values(status="archived", updated_at=func.now()))
        conn.execute(update(variants).where(variants.c.product_id == product_id).values(status="archived", updated_at=func.now()))
        out = product_with_variants(conn, product_id)
    return respond(out, user)


# ---------------------------------------------------------------- variants

class VariantIn(BaseModel):
    sku: str = Field(min_length=1, max_length=100)
    attributes: dict[str, Any] = {}
    selling_price_paise: int = Field(ge=0)
    minimum_level: str | int | None = None


class VariantPatch(BaseModel):
    selling_price_paise: int | None = Field(default=None, ge=0)
    minimum_level: str | int | None = None
    status: Literal["active", "archived"] | None = None
    attributes: dict[str, Any] | None = None


def get_variant(conn: Connection, variant_id) -> dict:
    r = conn.execute(select(variants, products.c.name.label("product_name"), products.c.category_id,
                            categories.c.qty_unit, categories.c.variant_axes)
                     .join(products, products.c.id == variants.c.product_id)
                     .join(categories, categories.c.id == products.c.category_id)
                     .where(variants.c.id == variant_id)).first()
    if r is None:
        raise not_found("Variant")
    return dict(r._mapping)


def _check_combo_unique(conn, product_id, attrs: dict, exclude_id=None):
    if not attrs:
        return
    q = select(variants.c.sku).where(variants.c.product_id == product_id, variants.c.attributes == attrs)
    if exclude_id:
        q = q.where(variants.c.id != exclude_id)
    hit = conn.execute(q).first()
    if hit:
        raise conflict(f"Variant {hit.sku} already has these attributes.")


def create_variant_row(conn: Connection, user_id, product: dict, cat: dict, sku: str, attrs: dict,
                       price: int, minimum_level=None, lenient: bool = False, shopify_variant_id=None) -> UUID:
    attrs = validate_axes(cat["variant_axes"], attrs, lenient=lenient)
    if not lenient:
        _check_combo_unique(conn, product["id"], attrs)
    min_level = None
    if minimum_level is not None and minimum_level != "":
        min_level = v.quantity(minimum_level, "minimum_level", whole=cat["qty_unit"] == "piece", allow_zero=True)
    try:
        with conn.begin_nested():
            vid = conn.execute(insert(variants).values(
                product_id=product["id"], sku=sku.strip(), attributes=attrs, selling_price_paise=price,
                minimum_level=min_level, shopify_variant_id=shopify_variant_id, created_by=user_id,
            ).returning(variants.c.id)).scalar_one()
    except IntegrityError:
        raise conflict(f"SKU {sku} already exists.")
    conn.execute(insert(price_history).values(variant_id=vid, price_paise=price, changed_by=user_id, created_by=user_id))
    return vid


@router.post("/products/{product_id}/variants", status_code=201)
def create_variant(product_id: UUID, body: VariantIn, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        p = get_product(conn, product_id)
        if p["status"] == "archived":
            raise conflict("The product is archived.")
        cat = get_category(conn, p["category_id"])
        vid = create_variant_row(conn, user.id, p, cat, body.sku, body.attributes, body.selling_price_paise,
                                 body.minimum_level)
        out = variant_detail(conn, vid)
    return respond(out, user, 201)


def variant_detail(conn: Connection, variant_id, location_id=None) -> dict:
    qty, val = _variant_stock_cols(location_id)
    r = conn.execute(select(variants, qty, val, products.c.name.label("product_name"))
                     .join(products, products.c.id == variants.c.product_id)
                     .where(variants.c.id == variant_id)).first()
    if r is None:
        raise not_found("Variant")
    return dict(r._mapping)


@router.get("/variants")
def list_variants(product_id: UUID | None = None, sku: str | None = None, location_id: UUID | None = None,
                  status: Literal["active", "archived"] | None = None, page: Page = Depends(),
                  user: CurrentUser = Depends(current_user)):
    qty, val = _variant_stock_cols(location_id)
    query = select(variants, qty, val, products.c.name.label("product_name")).join(
        products, products.c.id == variants.c.product_id)
    if product_id:
        query = query.where(variants.c.product_id == product_id)
    if sku:
        query = query.where(variants.c.sku.ilike(f"%{sku}%"))
    if status:
        query = query.where(variants.c.status == status)
    with tx() as conn:
        items, nxt = paginate(conn, query, page, {"sku": variants.c.sku, "created_at": variants.c.created_at},
                              "sku", variants.c.id)
    return respond({"items": rows(items), "next_cursor": nxt}, user)


@router.get("/variants/{variant_id}")
def get_variant_ep(variant_id: UUID, location_id: UUID | None = None, user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        out = variant_detail(conn, variant_id, location_id)
        out["price_history"] = rows(conn.execute(
            select(price_history.c.price_paise, price_history.c.effective_from, price_history.c.changed_by)
            .where(price_history.c.variant_id == variant_id).order_by(price_history.c.effective_from.desc())))
    return respond(out, user)


@router.patch("/variants/{variant_id}")
def patch_variant(variant_id: UUID, body: VariantPatch, user: CurrentUser = Depends(owner_only)):
    values = body.model_dump(exclude_unset=True)
    with tx() as conn:
        cur = conn.execute(select(variants).where(variants.c.id == variant_id).with_for_update()).first()
        if cur is None:
            raise not_found("Variant")
        meta = get_variant(conn, variant_id)
        if "minimum_level" in values:
            ml = values["minimum_level"]
            values["minimum_level"] = None if ml is None or ml == "" else v.quantity(
                ml, "minimum_level", whole=meta["qty_unit"] == "piece", allow_zero=True)
        if "attributes" in values:
            values["attributes"] = validate_axes(meta["variant_axes"], values["attributes"] or {})
            _check_combo_unique(conn, cur.product_id, values["attributes"], exclude_id=variant_id)
        if values.get("selling_price_paise") is None:
            values.pop("selling_price_paise", None)
        if values:
            conn.execute(update(variants).where(variants.c.id == variant_id).values(**values, updated_at=func.now()))
        if "selling_price_paise" in values and values["selling_price_paise"] != cur.selling_price_paise:
            conn.execute(insert(price_history).values(variant_id=variant_id, price_paise=values["selling_price_paise"],
                                                      changed_by=user.id, created_by=user.id))
            audit(conn, user.id, "variant.price_changed", "variant", variant_id,
                  {"from": cur.selling_price_paise, "to": values["selling_price_paise"]})
        if "minimum_level" in values:
            from app.modules.alerts import evaluate_variant_everywhere
            evaluate_variant_everywhere(conn, variant_id)
        out = variant_detail(conn, variant_id)
    return respond(out, user)
