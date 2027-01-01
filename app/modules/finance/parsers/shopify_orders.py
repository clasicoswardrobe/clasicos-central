"""Shopify orders export -> sales ledger (spec 6.2, 5.1(4), 8.3; design note docs/phase-1b-increment-3-design.md).

The export has one row per item. An order's first row carries the order columns; later rows of the same order repeat
only the order name, the order date and the item columns.

Rules (owner decisions D-1 to D-7 and Q1 to Q7, 27 December 2026):
* only items Shopify shows as shipped count (D-5); others are skipped;
* the sale date is the shipping date `Fulfilled at`, as an IST date; the order date is kept too (D-4);
* an order discount is shared across the order's items in proportion to their value after item discounts, as
  invoices share a bill discount; an item's own discount comes off that item first (D-3, Q6);
* GST is worked out by the app from the GST rate rules, per piece after discount (D-2); Shopify's tax is ignored,
  and an order showing tax above 0.00 is marked ``shopify_tax_given`` for review (Q1);
* an item is matched to a variant by its SKU when Shopify gives one, otherwise through ``shopify_line_map`` by its
  name (decision 38); with no match the row is held (D-1);
* an order showing shipping above 0 is held (Q4: Clasicos never charges shipping);
* an order showing a refund, with no return entered yet, is marked ``refund_not_entered`` (Q3);
* checks per order (Q7): rupees, delivered in India to a known state, the items add up to `Subtotal`;
  if a check fails every row of the order is an error, so half an order is never saved;
* no stock change (decision 36); every row is marked ``no_invoice`` (the Lambda match is Phase 1c).

Row key: ``SHOPIFY/<order name>/<item position in the order>``, the order name exactly as Shopify writes it
(decision 40). Revenue is the taxable value (decision D1); the ledger holds no tax split.
"""

import re
from collections.abc import Iterable, Iterator
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Connection, and_, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.errors import conflict
from app.core.money import back_out_taxable, spread
from app.core.validators import GST_STATE_CODES
from app.modules import gst_rates
from app.modules.finance import importing
from app.modules.finance.importing import CellError, Held, Record, RowError, Skipped
from app.modules.finance.sku_costs import Costs
from app.tables import held_rows, products, sales_ledger, shopify_line_map, variants

TYPE = "shopify_orders"
KEY_PREFIX = "SHOPIFY/"
FLAG_NO_INVOICE = "no_invoice"
FLAG_TAX_GIVEN = "shopify_tax_given"
FLAG_REFUND = "refund_not_entered"

# The only columns kept from the export (P5). Names, emails, phones, addresses, notes, payment references,
# device ids and the staff name are dropped before the file is stored.
KEEP = (
    "Name",
    "Created at",
    "Fulfilled at",
    "Currency",
    "Subtotal",
    "Shipping",
    "Taxes",
    "Discount Amount",
    "Refunded Amount",
    "Lineitem quantity",
    "Lineitem name",
    "Lineitem price",
    "Lineitem sku",
    "Lineitem discount",
    "Lineitem fulfillment status",
    "Shipping City",
    "Shipping Country",
    "Shipping Province Name",
)
ORDER_MONEY = ("Subtotal", "Shipping", "Taxes", "Discount Amount", "Refunded Amount")

_MONEY = re.compile(r"^-?\d+(\.\d{1,2})?$")
# "Kantha cotton coord set - CLS0170 - lavender / L": title, product code, option values.
_NAME_WITH_CODE = re.compile(r"^.+? - (?P<code>[A-Za-z]{2,6}\d{3,}) - (?P<options>.+)$")


def name_key(line_name: str) -> str:
    """The form an item name is matched in: spaces collapsed, case ignored."""
    return " ".join(line_name.split()).casefold()


def suggested_sku(line_name: str) -> str | None:
    """The SKU the products import would have built for this item name, if the name carries a product code.

    A suggestion only: the owner confirms every match (D-1)."""
    m = _NAME_WITH_CODE.match(line_name.strip())
    if not m:
        return None
    parts = [re.sub(r"[^A-Z0-9]+", "-", o.upper()).strip("-") for o in m.group("options").split(" / ")]
    if not all(parts):
        return None
    return "-".join([m.group("code").upper(), *parts])


def _norm_state(name: str) -> str:
    return " ".join(name.replace("&", " and ").split()).casefold()


# Shopify's state name -> GST state code, from the CBIC list (96 and 97 are not delivery states).
_STATES = {_norm_state(name): code for code, name in GST_STATE_CODES.items() if code not in ("96", "97")}


def _paise(value: str) -> int:
    s = value.strip()
    if not _MONEY.match(s):
        raise CellError(f"'{s}' is not an amount such as 699.00.")
    return int(Decimal(s) * 100)


class _OrderError(Exception):
    def __init__(self, message: str, column: str | None = None):
        super().__init__(message)
        self.message = message
        self.column = column


def _cell(fn, value: str, column: str):
    try:
        return fn(value)
    except CellError as e:
        raise _OrderError(str(e), column) from None


# ---------------------------------------------------------------------------------------------------------------
# Working out one item's row


def variant_facts(conn: Connection, variant_id) -> dict | None:
    r = conn.execute(
        select(
            variants.c.id,
            variants.c.sku,
            variants.c.product_id,
            products.c.category_id,
            products.c.hsn_code,
            products.c.gst_rate,
        )
        .join(products, products.c.id == variants.c.product_id)
        .where(variants.c.id == variant_id)
    ).first()
    return dict(r._mapping) if r else None


def priced(conn: Connection, line: dict, variant: dict) -> dict:
    """The ledger figures for a shipped item, given its variant. Raises CellError when no GST rate applies."""
    qty = Decimal(line["qty"])
    sale_date = date.fromisoformat(line["sale_date"])
    after_per_piece = Decimal(line["after_paise"]) / qty
    res = gst_rates.resolve(
        conn,
        variant["category_id"],
        variant["hsn_code"],
        variant["gst_rate"],
        sale_date,
        Decimal(line["price_paise"]),
        after_per_piece,
    )
    if res.rate is None:
        raise CellError(f"No GST rate applies to {variant['sku']}. Set the product's GST rate or a rate rule.")
    return {
        "variant_id": str(variant["id"]),
        "product_id": str(variant["product_id"]),
        "category_id": str(variant["category_id"]) if variant["category_id"] else None,
        "sku": variant["sku"],
        "gst_rate": str(res.rate),
        "taxable_paise": back_out_taxable(line["after_paise"], res.rate),
    }


def ledger_values(line: dict, figures: dict, job_id, user_id, costs: Costs) -> dict:
    """A sale row, with its cost where the owner has chosen how to work it out (increment 4, C-13)."""
    cost = costs.cost(figures["product_id"], figures["variant_id"], line["sale_date"], line["qty"])
    return {
        "source": "import",
        "source_ref": line["key"],
        "channel": "shopify",
        "location_id": None,
        "sale_date": line["sale_date"],
        "order_date": line["order_date"],
        "variant_id": figures["variant_id"],
        "product_id": figures["product_id"],
        "category_id": figures["category_id"],
        "sku_snapshot": figures["sku"],
        "item_name": " ".join(line["line_name"].split()) or None,  # as Shopify wrote it (W-7)
        "qty": line["qty"],
        "sale_taxable_paise": figures["taxable_paise"],
        "returns_cost_paise": 0,
        **cost.ledger_values(),
        "delivery_state_code": line["state_code"],
        "delivery_city": line["city"] or None,
        "import_job_id": job_id,
        "review_flags": line["flags"],
        "created_by": user_id,
    }


# ---------------------------------------------------------------------------------------------------------------
# Parsing


def _returns_entered(conn: Connection, order_names: list[str]) -> set[str]:
    """Orders that already have a return entered against one of their rows."""
    if not order_names:
        return set()
    sale = sales_ledger.alias("sale")
    q = (
        select(sale.c.source_ref)
        .select_from(sales_ledger.join(sale, sale.c.id == sales_ledger.c.reverses_id))
        .where(sales_ledger.c.source == "return", sale.c.source_ref.like(f"{KEY_PREFIX}%"))
    )
    found = {ref.split("/")[1] for ref in conn.execute(q).scalars()}
    return found & set(order_names)


def _order(conn: Connection, rows: list[tuple[int, dict]], refunds_done: set[str]) -> Iterator[importing.Result]:
    name = rows[0][1]["Name"]
    first = rows[0][1]
    try:
        if not first["Currency"]:
            raise _OrderError("The order's details are missing from its first row.")
        if first["Currency"] != "INR":
            raise _OrderError(f"The order is in {first['Currency']}, not INR.", "Currency")
        if first["Shipping Country"] != "IN":
            raise _OrderError(
                f"The order was delivered to '{first['Shipping Country']}', not India.", "Shipping Country"
            )
        state = _STATES.get(_norm_state(first["Shipping Province Name"]))
        if state is None:
            raise _OrderError(
                f"'{first['Shipping Province Name']}' is not a known Indian state.", "Shipping Province Name"
            )
        money = {c: _cell(_paise, first[c], c) for c in ORDER_MONEY}
        order_date = _cell(lambda v: importing.parse_datetime_ist(v)[0], first["Created at"], "Created at")
        lines = []
        for pos, (row, d) in enumerate(rows, start=1):
            q = d["Lineitem quantity"]
            if not q.isdigit() or int(q) == 0:
                raise _OrderError(f"'{q}' is not a quantity of whole pieces.", "Lineitem quantity")
            price = _cell(_paise, d["Lineitem price"], "Lineitem price")
            line_disc = _cell(_paise, d["Lineitem discount"] or "0", "Lineitem discount")
            gross = price * int(q)
            if line_disc < 0 or line_disc > gross:
                raise _OrderError("The item discount is more than the item's value.", "Lineitem discount")
            shipped = d["Lineitem fulfillment status"] == "fulfilled"
            lines.append(
                {
                    "row": row,
                    "pos": pos,
                    "d": d,
                    "qty": int(q),
                    "price": price,
                    "gross": gross,
                    "line_disc": line_disc,
                    "shipped": shipped,
                }
            )
        item_disc = sum(ln["line_disc"] for ln in lines)
        order_disc = money["Discount Amount"] - item_disc
        if order_disc < 0:
            raise _OrderError("The item discounts add up to more than the order's Discount Amount.", "Discount Amount")
        if sum(ln["gross"] for ln in lines) - money["Discount Amount"] != money["Subtotal"]:
            raise _OrderError("The items less the discount do not add up to the order's Subtotal.", "Subtotal")
        weights = [ln["gross"] - ln["line_disc"] for ln in lines]
        try:
            shares = spread(order_disc, weights)
        except ValueError:
            raise _OrderError(
                "The order has a discount but no item value to share it over.", "Discount Amount"
            ) from None
        shipped = any(ln["shipped"] for ln in lines)
        sale_date = None
        if shipped:
            if not first["Fulfilled at"]:
                raise _OrderError("Items are shipped but the order has no 'Fulfilled at' date.", "Fulfilled at")
            sale_date = _cell(lambda v: importing.parse_datetime_ist(v)[0], first["Fulfilled at"], "Fulfilled at")
    except _OrderError as e:
        for row, _ in rows:
            yield RowError(row, f"Order {name}: {e.message}", e.column)
        return

    flags = [FLAG_NO_INVOICE]
    if money["Taxes"] > 0:
        flags.append(FLAG_TAX_GIVEN)
    if money["Refunded Amount"] > 0 and shipped and name not in refunds_done:
        flags.append(FLAG_REFUND)
    for ln, share in zip(lines, shares, strict=True):
        if not ln["shipped"]:
            yield Skipped(ln["row"], "not shipped")
            continue
        d = ln["d"]
        line = {
            "key": f"{KEY_PREFIX}{name}/{ln['pos']}",
            "order_name": name,
            "line_name": d["Lineitem name"],
            "sku": d["Lineitem sku"] or None,
            "qty": str(ln["qty"]),
            "price_paise": ln["price"],
            "after_paise": ln["gross"] - ln["line_disc"] - share,
            "sale_date": sale_date.isoformat(),
            "order_date": order_date.isoformat(),
            "state_code": state,
            "city": first["Shipping City"],
            "flags": flags,
        }
        if money["Shipping"] > 0:
            yield Held(ln["row"], line["key"], "shipping_charged", sale_date, line)
            continue
        variant_id = _variant_for(conn, line)
        if variant_id is None:
            reason = "unknown_sku" if line["sku"] else "unmapped"
            yield Held(ln["row"], line["key"], reason, sale_date, line)
            continue
        try:
            figures = priced(conn, line, variant_facts(conn, variant_id))
        except CellError as e:
            yield RowError(ln["row"], str(e))
            continue
        yield Record(ln["row"], line["key"], sale_date, {"line": line, "figures": figures})


def _variant_for(conn: Connection, line: dict):
    if line["sku"]:
        found = conn.execute(select(variants.c.id).where(variants.c.sku == line["sku"])).scalar()
        if found is not None:
            return found
    return conn.execute(
        select(shopify_line_map.c.variant_id).where(shopify_line_map.c.name_key == name_key(line["line_name"]))
    ).scalar()


def parse(conn: Connection, rows: Iterable[tuple[int, dict[str, str]]], options: dict) -> Iterator[importing.Result]:
    orders: dict[str, list[tuple[int, dict]]] = {}
    for row, d in rows:
        if not d["Name"]:
            yield RowError(row, "The row has no order name.", "Name")
            continue
        orders.setdefault(d["Name"], []).append((row, d))
    refunds_done = _returns_entered(conn, list(orders))
    for group in orders.values():
        yield from _order(conn, group, refunds_done)


# ---------------------------------------------------------------------------------------------------------------
# Writing, duplicates, undo


def existing(conn: Connection, keys: list[str]) -> dict[str, UUID | None]:
    found = {
        r.source_ref: r.import_job_id
        for r in conn.execute(
            select(sales_ledger.c.source_ref, sales_ledger.c.import_job_id).where(
                sales_ledger.c.source == "import", sales_ledger.c.source_ref.in_(keys)
            )
        )
    }
    for r in conn.execute(
        select(held_rows.c.row_key, held_rows.c.import_job_id).where(
            held_rows.c.type == TYPE,
            held_rows.c.row_key.in_(keys),
            # An item held only for a shipping charge is checked again by every later export (design note W-6):
            # once the order is fixed in Shopify, the new export's version replaces it (see write).
            ~((held_rows.c.status == "held") & (held_rows.c.reason == "shipping_charged")),
        )
    ):
        found.setdefault(r.row_key, r.import_job_id)
    return found


def write(conn: Connection, items: list[Record | Held], job) -> int:
    n = 0
    # The new export's version of an item held for a shipping charge replaces the held one (W-6).
    conn.execute(
        delete(held_rows).where(
            held_rows.c.type == TYPE,
            held_rows.c.status == "held",
            held_rows.c.reason == "shipping_charged",
            held_rows.c.row_key.in_([r.key for r in items]),
        )
    )
    records = [r for r in items if isinstance(r, Record)]
    held = [r for r in items if isinstance(r, Held)]
    if records:
        costs = Costs(conn)
        stmt = (
            insert(sales_ledger)
            .values([ledger_values(r.data["line"], r.data["figures"], job.id, job.created_by, costs) for r in records])
            .on_conflict_do_nothing(constraint="uq_sales_ledger_source_source_ref")
            .returning(sales_ledger.c.id)
        )
        n += len(conn.execute(stmt).fetchall())
    if held:
        stmt = (
            insert(held_rows)
            .values(
                [
                    {
                        "import_job_id": job.id,
                        "type": TYPE,
                        "row_key": h.key,
                        "reason": h.reason,
                        "line_name": h.data["line_name"],
                        "sku": h.data["sku"],
                        "business_date": h.business_date,
                        "data": h.data,
                        "created_by": job.created_by,
                    }
                    for h in held
                ]
            )
            .on_conflict_do_nothing(constraint="uq_held_rows_type_row_key")
            .returning(held_rows.c.id)
        )
        n += len(conn.execute(stmt).fetchall())
    return n


def undo(conn: Connection, job_id: UUID, limit: int) -> dict[str, int]:
    sale = sales_ledger.alias("sale")
    returns = conn.execute(
        select(func.count())
        .select_from(sales_ledger.join(sale, sale.c.id == sales_ledger.c.reverses_id))
        .where(sale.c.import_job_id == job_id)
    ).scalar()
    if returns:
        raise conflict(
            f"Returns have been entered against this import's rows ({returns}). It cannot be undone.",
            {"returns": returns},
        )
    held_ids = select(held_rows.c.id).where(held_rows.c.import_job_id == job_id).limit(limit).scalar_subquery()
    n_held = conn.execute(delete(held_rows).where(held_rows.c.id.in_(held_ids))).rowcount
    ids = select(sales_ledger.c.id).where(sales_ledger.c.import_job_id == job_id).limit(limit).scalar_subquery()
    gone = conn.execute(
        delete(sales_ledger).where(sales_ledger.c.id.in_(ids)).returning(sales_ledger.c.sale_taxable_paise)
    ).fetchall()
    return {"rows": n_held + len(gone), "held_rows": n_held, "sale_taxable_paise": sum(r[0] for r in gone)}


def refresh(conn: Connection, records: list[Record]) -> int:
    """A later export can show a refund on an order imported before: mark its rows (Q3)."""
    keys = [r.key for r in records if FLAG_REFUND in r.data["line"]["flags"]]
    if not keys:
        return 0
    return conn.execute(
        update(sales_ledger)
        .where(
            sales_ledger.c.source == "import",
            sales_ledger.c.source_ref.in_(keys),
            ~sales_ledger.c.review_flags.any(FLAG_REFUND),
        )
        .values(review_flags=func.array_append(sales_ledger.c.review_flags, FLAG_REFUND), updated_at=func.now())
    ).rowcount


def clear_refund_flag(conn: Connection, order_name: str) -> None:
    """A return has been entered for the order: its rows no longer need the reminder (Q3)."""
    conn.execute(
        update(sales_ledger)
        .where(
            and_(sales_ledger.c.source == "import", sales_ledger.c.source_ref.like(f"{KEY_PREFIX}{order_name}/%")),
            sales_ledger.c.review_flags.any(FLAG_REFUND),
        )
        .values(review_flags=func.array_remove(sales_ledger.c.review_flags, FLAG_REFUND), updated_at=func.now())
    )


importing.register(
    importing.Parser(
        type=TYPE,
        channel="shopify",
        keep=KEEP,
        required=KEEP,
        parse=parse,
        existing=existing,
        write=write,
        undo=undo,
        refresh=refresh,
    )
)
