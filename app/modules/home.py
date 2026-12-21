"""Phase 2 screen helpers: the home summary (4.1) and global search (4.2).

Both exist so a screen loads in one call. They read only; role rules are the same as the
endpoints they summarise (staff see their own invoices, no money, masked phones)."""
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import BigInteger, cast, func, Integer, or_, select

from app.auth.deps import CurrentUser, current_user
from app.core import validators as v
from app.core.audit import audit
from app.core.crypto import phone_hash
from app.core.errors import AppError, validation
from app.core.fy import today_ist
from app.core.serialize import respond, rows
from app.db import tx
from app.modules.catalogue import _variant_stock_cols
from app.modules.customers import customer_out
from app.config import get_settings
from app.tables import (
    alerts, counts, credit_notes, customers, expense_categories, expenses, invoice_lines, invoices, locations, products, variants,
    write_offs,
)

router = APIRouter(tags=["home and search"])

SEARCH_TYPES = ("products", "variants", "customers", "invoices")


@router.get("/home")
def home(user: CurrentUser = Depends(current_user)):
    """Today's figures for the home screen. Staff get their own invoices and no money."""
    d = today_ist()
    issued = [invoices.c.invoice_date == d, invoices.c.status == "issued"]
    if not user.is_owner:
        issued.append(invoices.c.created_by == user.id)
    with tx() as conn:
        n, sales = conn.execute(select(func.count(), func.coalesce(func.sum(invoices.c.total_paise), 0))
                                .where(*issued)).one()
        items = conn.execute(select(func.coalesce(func.sum(invoice_lines.c.qty), 0))
                             .join(invoices, invoices.c.id == invoice_lines.c.invoice_id).where(*issued)).scalar()
        today = {"date": d, "invoices_created": n, "items_sent": items}
        out = {"today": today}
        if user.is_owner:
            today["sales_paise"] = int(sales)
            credited = (select(func.coalesce(func.sum(credit_notes.c.total_paise), 0))
                        .where(credit_notes.c.invoice_id == invoices.c.id).scalar_subquery())
            cod_n, cod_due = conn.execute(
                select(func.count(), func.coalesce(func.sum(invoices.c.total_paise - credited), 0))
                .where(invoices.c.status == "issued", invoices.c.payment_status == "cod_pending")).one()
            out["owner_only"] = {
                "open_alerts": conn.execute(select(func.count()).where(alerts.c.status == "open")).scalar(),
                "pending_write_offs": conn.execute(select(func.count()).where(write_offs.c.status == "pending"))
                .scalar(),
                "open_counts": rows(conn.execute(
                    select(counts.c.id, locations.c.code.label("location_code"), counts.c.period)
                    .join(locations, locations.c.id == counts.c.location_id)
                    .where(counts.c.status == "open").order_by(counts.c.period, locations.c.code))),
                "cod_pending_count": cod_n,
                "cod_pending_paise": int(cod_due),
                **_owner_trends(conn, d),
            }
    return respond(out, user, headers={"Cache-Control": "private, max-age=30"})


def _owner_trends(conn, d) -> dict:
    """Sales by IST hour today and by day for 30 days, yesterday's total, today's sales by channel,
    the COD orders still to collect, today's expenses by category, and the top sellers today."""
    hour = cast(func.extract("hour", func.timezone("Asia/Kolkata", invoices.c.created_at)), Integer)
    today_issued = [invoices.c.invoice_date == d, invoices.c.status == "issued"]
    by_hour = dict(conn.execute(
        select(hour, func.sum(invoices.c.total_paise)).where(*today_issued).group_by(hour)).all())
    start = d - timedelta(days=29)
    by_day = dict(conn.execute(
        select(invoices.c.invoice_date, func.sum(invoices.c.total_paise))
        .where(invoices.c.invoice_date >= start, invoices.c.invoice_date <= d, invoices.c.status == "issued")
        .group_by(invoices.c.invoice_date)).all())
    days = [start + timedelta(days=i) for i in range(30)]
    by_channel = dict(conn.execute(
        select(invoices.c.channel, func.sum(invoices.c.total_paise)).where(*today_issued)
        .group_by(invoices.c.channel)).all())
    store_sales = int(by_channel.get("store", 0))
    # Expense categories only (income entries such as scrap sales are not spending)
    spent = conn.execute(
        select(expense_categories.c.name, func.count(), func.sum(expenses.c.total_paise))
        .join(expense_categories, expense_categories.c.id == expenses.c.category_id)
        .where(expenses.c.expense_date == d, expense_categories.c.type == "expense")
        .group_by(expense_categories.c.name).order_by(func.sum(expenses.c.total_paise).desc())).all()
    credited = (select(func.coalesce(func.sum(credit_notes.c.total_paise), 0))
                .where(credit_notes.c.invoice_id == invoices.c.id).scalar_subquery())
    cod = rows(conn.execute(
        select(invoices.c.id, invoices.c.invoice_number, invoices.c.invoice_date, invoices.c.dispatched_at,
               cast(invoices.c.total_paise - credited, BigInteger).label("due_paise"), customers.c.name.label("customer_name"))
        .outerjoin(customers, customers.c.id == invoices.c.customer_id)
        .where(invoices.c.status == "issued", invoices.c.payment_status == "cod_pending")
        .order_by(invoices.c.invoice_date, invoices.c.invoice_number).limit(3)))
    top = rows(conn.execute(
        select(invoice_lines.c.variant_id, invoice_lines.c.sku_snapshot.label("sku"),
               invoice_lines.c.product_name_snapshot.label("product_name"),
               func.sum(invoice_lines.c.qty).label("qty"), cast(func.sum(invoice_lines.c.line_total_paise), BigInteger).label("sales_paise"))
        .join(invoices, invoices.c.id == invoice_lines.c.invoice_id).where(*today_issued)
        .group_by(invoice_lines.c.variant_id, invoice_lines.c.sku_snapshot, invoice_lines.c.product_name_snapshot)
        .order_by(func.sum(invoice_lines.c.qty).desc(), func.sum(invoice_lines.c.line_total_paise).desc()).limit(5)))
    budget = get_settings().daily_expense_budget_paise
    return {
        "sales_by_hour": [{"hour": h, "sales_paise": int(by_hour.get(h, 0))} for h in range(24)],
        "sales_by_day": [{"date": x, "sales_paise": int(by_day.get(x, 0))} for x in days],
        "yesterday_sales_paise": int(by_day.get(d - timedelta(days=1), 0)),
        "store_sales_paise": store_sales,
        "online_sales_paise": int(sum(by_channel.values())) - store_sales,
        "expenses_today_count": sum(n for _, n, _ in spent),
        "expenses_today_paise": int(sum(p for _, _, p in spent)),
        "expense_categories_today": [{"name": name, "count": n, "total_paise": int(p)} for name, n, p in spent],
        "daily_expense_budget_paise": budget or None,
        "cod_orders": cod,
        "top_items_today": top,
    }


@router.get("/search")
def search(q: str = Query(min_length=2, max_length=100),
           types: str = Query(",".join(SEARCH_TYPES), description="Comma list of: " + ", ".join(SEARCH_TYPES)),
           limit: int = Query(5, ge=1, le=20, description="Per type"),
           location_id: UUID | None = Query(None, description="Stock shown at this location (the device default)"),
           user: CurrentUser = Depends(current_user)):
    wanted = [t.strip() for t in types.split(",") if t.strip()]
    bad = [t for t in wanted if t not in SEARCH_TYPES]
    if bad:
        raise validation(f"Unknown types: {', '.join(bad)}.", "types")
    term = q.strip()
    like = f"%{term}%"
    out: dict = {"q": term}
    with tx() as conn:
        if "products" in wanted:
            nvar = (select(func.count()).where(variants.c.product_id == products.c.id).scalar_subquery())
            out["products"] = rows(conn.execute(
                select(products.c.id, products.c.name, products.c.status, products.c.hsn_code,
                       nvar.label("variant_count"))
                .where(products.c.name.ilike(like)).order_by(products.c.name).limit(limit)))
        if "variants" in wanted:
            qty, _ = _variant_stock_cols(location_id)
            out["variants"] = rows(conn.execute(
                select(variants.c.id, variants.c.sku, variants.c.attributes, variants.c.selling_price_paise,
                       variants.c.product_id, products.c.name.label("product_name"), qty)
                .join(products, products.c.id == variants.c.product_id)
                .where(variants.c.status == "active",
                       or_(variants.c.sku.ilike(f"{term}%"), products.c.name.ilike(like)))
                .order_by(variants.c.sku).limit(limit)))
        if "customers" in wanted:
            conds = [customers.c.name.ilike(like)]
            try:
                conds.append(customers.c.phone_hash == phone_hash(v.phone(term)))
            except AppError:
                pass
            found = conn.execute(select(customers).where(or_(*conds)).order_by(customers.c.name).limit(limit))
            out["customers"] = [customer_out(r, full=False) for r in found]
            audit(conn, user.id, "customer.list", "customer", None,
                  {"via": "search", "count": len(out["customers"])})
        if "invoices" in wanted:
            iq = (select(invoices.c.id, invoices.c.invoice_number, invoices.c.invoice_date, invoices.c.status,
                         invoices.c.total_paise, invoices.c.payment_status, customers.c.name.label("customer_name"))
                  .outerjoin(customers, customers.c.id == invoices.c.customer_id)
                  .where(invoices.c.invoice_number.ilike(like)))
            if not user.is_owner:
                iq = iq.where(invoices.c.created_by == user.id)
            out["invoices"] = rows(conn.execute(iq.order_by(invoices.c.created_at.desc()).limit(limit)))
    return respond(out, user)
