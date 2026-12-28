"""Phase 1b increment 3: Shopify orders import, held rows, returns.

Spec 11.1 item 4 (Shopify rows reach the sales ledger), plus the owner's decisions D-1 to D-7 and Q1 to Q7 in
docs/phase-1b-increment-3-design.md. The exports are made up, in the real export's layout (tests/shopify_export.py).
"""

import json
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select, update

from app.core.money import back_out_taxable
from app.db import tx
from app.jobs import tasks
from app.modules import storage
from app.modules.finance.parsers import shopify_orders as so
from app.tables import held_rows, import_jobs, sales_ledger, shopify_line_map
from tests import shopify_export as sx
from tests.helpers import category, invoice, product, purchase


@pytest.fixture
def kurtis(owner):
    """The kurti rate rule the owner gave (5% up to ₹2,500 before tax, after discount; 18% above), and the variants
    the made-up exports sell."""
    r = owner.post(
        "/gst-rates",
        {
            "category_id": category(owner)["id"],
            "threshold_paise": 250000,
            "rate_below": "5",
            "rate_above": "18",
            "threshold_basis": "taxable_value",
            "threshold_after_discount": True,
            "effective_from": "2026-01-01",
        },
    )
    assert r.status_code == 201, r.text
    p = product(
        owner,
        name="Kantha cotton coord set",
        variants=[
            {"price": 69900, "sku": "CLS0170-LAVENDER-L"},
            {"price": 69900, "sku": "CLS0170-LAVENDER-XXL"},
            {"price": 69900, "sku": "CLS0170-ROYAL-BLUE-XXL"},
        ],
    )
    q = product(owner, name="Net Cotta Kurti", variants=[{"price": 55000, "sku": "NETCOTTA-WHITE-M"}])
    s = product(owner, name="Silk set", variants=[{"price": 262500, "sku": "SILK-RED-M"}])
    return {v["sku"]: v["id"] for v in p["variants"] + q["variants"] + s["variants"]}


def _upload(owner, data: bytes):
    h = {**owner.h, "Idempotency-Key": str(uuid.uuid4())}
    r = owner.c.post(
        "/api/v1/imports",
        headers=h,
        data={"type": "shopify_orders"},
        files={"file": ("orders_export.csv", data, "text/csv")},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _import(owner, data: bytes, accept=False) -> dict:
    job = _upload(owner, data)
    r = owner.post(f"/imports/{job['id']}/commit", {"accept_failed_rows": accept}, idem=True)
    assert r.status_code == 200, r.text
    return r.json()


def _ledger() -> dict[str, dict]:
    with tx() as conn:
        q = select(sales_ledger).where(sales_ledger.c.channel == "shopify")
        return {r.source_ref: dict(r._mapping) for r in conn.execute(q)}


def _held(owner, **params) -> list[dict]:
    r = owner.get("/held-rows", params=params)
    assert r.status_code == 200, r.text
    return r.json()["items"]


def _map(owner, held_id, variant_id):
    return owner.post(f"/held-rows/{held_id}/map", {"variant_id": variant_id})


def _map_all(owner, kurtis):
    """Match every held name: the suggestion where there is one, else the Net Cotta kurti."""
    while held := _held(owner):
        h = held[0]
        sku = h["suggested"]["sku"] if h["suggested"] else "NETCOTTA-WHITE-M"
        assert _map(owner, h["id"], kurtis[sku]).status_code == 200


def _errors(owner, job_id) -> list[dict]:
    return owner.get(f"/imports/{job_id}/errors").json()["items"]


# ---------------------------------------------------------------------------------------------------------------
# The fixture export (spec 11.1 item 4)


def test_fixture_is_the_standard_export():
    assert sx.FIXTURE.read_bytes() == sx.standard_export()


def test_preview_of_the_standard_export(owner, kurtis):
    job = _upload(owner, sx.FIXTURE.read_bytes())
    # 7 item rows: CLS2001 (1), CLS2002 (2), CLS2004 (1), CLS2005 (1 shipped) held, as no name is matched yet;
    # CLS2003 (not shipped) and the second item of CLS2005 (not shipped) skipped.
    assert (job["rows_total"], job["rows_ok"], job["rows_held"], job["rows_skipped"], job["rows_failed"]) == (
        7,
        0,
        5,
        2,
        0,
    )
    assert job["summary"]["skipped"] == {"not shipped": 2}
    assert (job["period_start"], job["period_end"]) == ("2026-11-04", "2026-11-10")
    assert job["channel"] == "shopify"


def test_held_items_are_matched_once_and_written(owner, kurtis):
    _import(owner, sx.FIXTURE.read_bytes())
    assert _ledger() == {}
    held = {h["row_key"]: h for h in _held(owner)}
    assert sorted(held) == [
        "SHOPIFY/CLS2001/1",
        "SHOPIFY/CLS2002/1",
        "SHOPIFY/CLS2002/2",
        "SHOPIFY/CLS2004/1",
        "SHOPIFY/CLS2005/1",
    ]
    assert {h["reason"] for h in held.values()} == {"unmapped"}
    # D-1: a suggestion where the name carries a product code; none for a name without one
    assert held["SHOPIFY/CLS2001/1"]["suggested"] == {
        "variant_id": kurtis["CLS0170-LAVENDER-L"],
        "sku": "CLS0170-LAVENDER-L",
        "product_name": "Kantha cotton coord set",
    }
    assert held["SHOPIFY/CLS2004/1"]["suggested"] is None
    # one match of the CLS2001 name writes CLS2001 and CLS2005; the shipping-free others are on their own
    assert held["SHOPIFY/CLS2001/1"]["same_name_waiting"] == 2 and held["SHOPIFY/CLS2004/1"]["same_name_waiting"] == 1

    # Matching the name once writes every held row with that name (CLS2001 and CLS2005)
    r = _map(owner, held["SHOPIFY/CLS2001/1"]["id"], kurtis["CLS0170-LAVENDER-L"])
    assert r.status_code == 200, r.text
    assert r.json()["rows_written"] == 2
    led = _ledger()
    assert sorted(led) == ["SHOPIFY/CLS2001/1", "SHOPIFY/CLS2005/1"]
    row = led["SHOPIFY/CLS2001/1"]
    assert row["sale_taxable_paise"] == 66571  # ₹699 at 5%, GST worked out by the app (D-2)
    assert str(row["sale_date"]) == "2026-11-04" and str(row["order_date"]) == "2026-11-01"  # D-4
    assert row["delivery_state_code"] == "32" and row["delivery_city"] == "Thiruvananthapuram"
    assert row["review_flags"] == ["no_invoice"] and row["cogs_basis"] == "unknown" and row["location_id"] is None
    assert row["qty"] == Decimal("1.000") and row["source"] == "import"
    assert sorted(h["row_key"] for h in _held(owner)) == [
        "SHOPIFY/CLS2002/1",
        "SHOPIFY/CLS2002/2",
        "SHOPIFY/CLS2004/1",
    ]
    with tx() as conn:
        m = conn.execute(select(shopify_line_map)).one()
    assert m.line_name == sx.LAVENDER_L and m.variant_id == uuid.UUID(kurtis["CLS0170-LAVENDER-L"])


def test_saved_match_is_used_by_later_imports(owner, kurtis):
    _import(owner, sx.FIXTURE.read_bytes())
    _map_all(owner, kurtis)
    job = _import(owner, sx.to_csv(sx.order("CLS2010", [sx.item(sx.NET_COTTA, price="550.00")])))
    assert (job["rows_ok"], job["rows_held"]) == (1, 0)
    assert _ledger()["SHOPIFY/CLS2010/1"]["sale_taxable_paise"] == 52381  # ₹550 at 5%


def test_one_match_releases_every_row_with_that_name(owner, kurtis):
    _import(
        owner, sx.to_csv(sx.order("CLS2001", [sx.item(sx.LAVENDER_L)]), sx.order("CLS2006", [sx.item(sx.LAVENDER_L)]))
    )
    first, second = _held(owner)
    assert _map(owner, first["id"], kurtis["CLS0170-LAVENDER-L"]).status_code == 200
    assert sorted(_ledger()) == ["SHOPIFY/CLS2001/1", "SHOPIFY/CLS2006/1"]
    done = _held(owner, status="released")
    assert {d["matched"]["sku"] for d in done} == {"CLS0170-LAVENDER-L"} and all(d["suggested"] is None for d in done)
    listed = owner.get("/sales-ledger", params={"channel": "shopify"}).json()["items"]
    assert {i["product_name"] for i in listed} == {"Kantha cotton coord set"}
    r = _map(owner, second["id"], kurtis["CLS0170-LAVENDER-XXL"])
    assert r.status_code == 409 and r.json()["error"]["message"] == "This row is no longer held."
    # spaces and case do not matter to the saved name
    _import(owner, sx.to_csv(sx.order("CLS2007", [sx.item("  kantha cotton coord set - CLS0170 - LAVENDER / L")])))
    assert _ledger()["SHOPIFY/CLS2007/1"]["variant_id"] == uuid.UUID(kurtis["CLS0170-LAVENDER-L"])


def test_order_discount_is_shared_by_value(owner, kurtis):
    _import(owner, sx.FIXTURE.read_bytes())
    _map_all(owner, kurtis)
    led = _ledger()
    # ₹139.80 off two ₹699 items: ₹69.90 each, ₹629.10 per piece, 5% (D-3)
    assert led["SHOPIFY/CLS2002/1"]["sale_taxable_paise"] == 59914
    assert led["SHOPIFY/CLS2002/2"]["sale_taxable_paise"] == 59914
    assert led["SHOPIFY/CLS2002/1"]["delivery_state_code"] == "33"


def test_item_discount_comes_off_its_item_first(owner, kurtis):
    data = sx.to_csv(
        sx.order(
            "CLS2020",
            [
                sx.item(sx.LAVENDER_L, sku="CLS0170-LAVENDER-L", line_disc="99.00"),
                sx.item(sx.BLUE_XXL, sku="CLS0170-ROYAL-BLUE-XXL"),
            ],
            discount="199.00",
        )
    )
    _import(owner, data)
    led = _ledger()
    # ₹99 off item 1 first; the other ₹100 is shared by value after item discounts, 600 : 699 -> ₹46.19 and ₹53.81
    assert led["SHOPIFY/CLS2020/1"]["sale_taxable_paise"] == back_out_taxable(60000 - 4619, Decimal(5)) == 52744
    assert led["SHOPIFY/CLS2020/2"]["sale_taxable_paise"] == back_out_taxable(69900 - 5381, Decimal(5)) == 61447


@pytest.mark.parametrize(("price", "taxable"), [("2625.00", 250000), ("2626.00", 222542)])
def test_gst_rate_each_side_of_2500_before_tax(owner, kurtis, price, taxable):
    # ₹2,625 is exactly ₹2,500 before tax: 5%. ₹2,626 is above: 18% (D-2). A SKU in the file is used first.
    _import(owner, sx.to_csv(sx.order("CLS2030", [sx.item("Silk set - Red / M", price=price, sku="SILK-RED-M")])))
    assert _ledger()["SHOPIFY/CLS2030/1"]["sale_taxable_paise"] == taxable


def test_unknown_sku_is_held_and_matched_by_name(owner, kurtis):
    _import(owner, sx.to_csv(sx.order("CLS2031", [sx.item(sx.LAVENDER_L, sku="OLD-SKU-1")])))
    (h,) = _held(owner)
    assert h["reason"] == "unknown_sku" and h["sku"] == "OLD-SKU-1"
    assert _map(owner, h["id"], kurtis["CLS0170-LAVENDER-L"]).status_code == 200
    assert "SHOPIFY/CLS2031/1" in _ledger()


# ---------------------------------------------------------------------------------------------------------------
# Only shipped items count (D-5)


def test_item_shipped_later_is_picked_up_by_the_next_export(owner, kurtis):
    first = sx.order(
        "CLS2040",
        [
            sx.item(sx.LAVENDER_L, sku="CLS0170-LAVENDER-L"),
            sx.item(sx.BLUE_XXL, sku="CLS0170-ROYAL-BLUE-XXL", status="pending"),
        ],
    )
    job = _import(owner, sx.to_csv(first))
    assert (job["rows_ok"], job["rows_skipped"]) == (1, 1)
    later = sx.order(
        "CLS2040",
        [sx.item(sx.LAVENDER_L, sku="CLS0170-LAVENDER-L"), sx.item(sx.BLUE_XXL, sku="CLS0170-ROYAL-BLUE-XXL")],
        fulfilled="2026-11-12 10:00:00 +0530",
    )
    job = _import(owner, sx.to_csv(later))
    assert (job["rows_ok"], job["rows_duplicate"]) == (1, 1)
    assert sorted(_ledger()) == ["SHOPIFY/CLS2040/1", "SHOPIFY/CLS2040/2"]


def test_cancelled_before_shipping_and_test_orders_are_skipped(owner, kurtis):
    data = sx.to_csv(
        sx.order(
            "CLS2041",
            [sx.item("Test product - TS01 - S", price="1.00", status="pending")],
            cancelled="2026-11-08 22:32:34 +0530",
            refunded="1.00",
            financial="refunded",
        )
    )
    job = _import(owner, data)
    assert (job["rows_ok"], job["rows_held"], job["rows_skipped"]) == (0, 0, 1)
    assert _ledger() == {} and _held(owner) == []


# ---------------------------------------------------------------------------------------------------------------
# Checks per order (Q7), tax (Q1), shipping (Q4)


@pytest.mark.parametrize(
    ("kw", "message"),
    [
        ({"currency": "USD"}, "is in USD, not INR"),
        ({"country": "US"}, "not India"),
        ({"state": "Atlantis"}, "is not a known Indian state"),
        ({"subtotal": "1300.00"}, "do not add up to the order's Subtotal"),
    ],
)
def test_order_that_fails_a_check_is_an_error_on_every_row(owner, kurtis, kw, message):
    data = sx.to_csv(
        sx.order(
            "CLS2050",
            [sx.item(sx.LAVENDER_L, sku="CLS0170-LAVENDER-L"), sx.item(sx.BLUE_XXL, sku="CLS0170-ROYAL-BLUE-XXL")],
            **kw,
        )
    )
    job = _upload(owner, data)
    assert (job["rows_ok"], job["rows_failed"]) == (0, 2)
    errs = _errors(owner, job["id"])
    assert [e["row"] for e in errs] == [2, 3] and all(message in e["message"] for e in errs)


def test_item_discounts_above_the_order_discount_are_an_error(owner, kurtis):
    data = sx.to_csv(
        sx.order(
            "CLS2051",
            [sx.item(sx.LAVENDER_L, sku="CLS0170-LAVENDER-L", line_disc="50.00")],
            discount="20.00",
            subtotal="649.00",
        )
    )
    job = _upload(owner, data)
    assert (
        job["rows_failed"] == 1 and "more than the order's Discount Amount" in _errors(owner, job["id"])[0]["message"]
    )


def test_shopify_tax_is_ignored_but_marked(owner, kurtis):
    _import(owner, sx.to_csv(sx.order("CLS2052", [sx.item(sx.LAVENDER_L, sku="CLS0170-LAVENDER-L")], taxes="33.29")))
    row = _ledger()["SHOPIFY/CLS2052/1"]
    assert row["sale_taxable_paise"] == 66571 and row["review_flags"] == ["no_invoice", "shopify_tax_given"]


def test_order_with_shipping_charge_is_held_and_cannot_be_matched(owner, kurtis):
    _import(owner, sx.to_csv(sx.order("CLS2053", [sx.item(sx.LAVENDER_L, sku="CLS0170-LAVENDER-L")], shipping="50.00")))
    (h,) = _held(owner)
    assert h["reason"] == "shipping_charged" and h["suggested"] is None
    assert _map(owner, h["id"], kurtis["CLS0170-LAVENDER-L"]).status_code == 409
    assert _ledger() == {}


# ---------------------------------------------------------------------------------------------------------------
# Refunds and returns (D-6, Q2, Q3)


def _one_sale(owner, kurtis, qty=2, refunded="0.00", name="CLS2060"):
    data = sx.to_csv(sx.order(name, [sx.item(sx.LAVENDER_L, sku="CLS0170-LAVENDER-L", qty=qty)], refunded=refunded))
    _import(owner, data)
    return _ledger()[f"SHOPIFY/{name}/1"]


def _return(owner, row_id, qty=1, resellable=True, day="2026-11-20", key=None):
    return owner.post(
        f"/sales-ledger/{row_id}/returns",
        {"return_date": day, "qty": qty, "reason_code": "size_issue", "resellable": resellable},
        idem=key or True,
    )


def test_refund_shown_later_marks_the_order_until_a_return_is_entered(owner, kurtis):
    sale = _one_sale(owner, kurtis)
    assert sale["review_flags"] == ["no_invoice"]
    later = sx.to_csv(
        sx.order(
            "CLS2060",
            [sx.item(sx.LAVENDER_L, sku="CLS0170-LAVENDER-L", qty=2)],
            refunded="699.00",
            financial="partially_refunded",
        )
    )
    job = _import(owner, later)
    assert job["rows_duplicate"] == 1 and job["summary"]["rows_refreshed"] == 1
    assert _ledger()["SHOPIFY/CLS2060/1"]["review_flags"] == ["no_invoice", "refund_not_entered"]
    assert [r["source_ref"] for r in _held(owner, kind="refund_not_entered")] == ["SHOPIFY/CLS2060/1"]

    assert _return(owner, sale["id"]).status_code == 201
    assert _ledger()["SHOPIFY/CLS2060/1"]["review_flags"] == ["no_invoice"]
    assert _held(owner, kind="refund_not_entered") == []
    # A refund in a later export, once a return is entered, does not mark the order again
    again = sx.to_csv(
        sx.order(
            "CLS2060",
            [sx.item(sx.LAVENDER_L, sku="CLS0170-LAVENDER-L", qty=2)],
            refunded="699.00",
            financial="partially_refunded",
        ),
        sx.order("CLS2061", [sx.item(sx.LAVENDER_L, sku="CLS0170-LAVENDER-L")]),
    )
    assert _import(owner, again)["summary"]["rows_refreshed"] == 0
    assert _ledger()["SHOPIFY/CLS2060/1"]["review_flags"] == ["no_invoice"]


def test_return_amounts_and_cost(owner, kurtis):
    sale = _one_sale(owner, kurtis, qty=3)
    with tx() as conn:  # increment 4 will set the cost per SKU; set one here to check the cost rules (decision D)
        conn.execute(update(sales_ledger).where(sales_ledger.c.id == sale["id"]).values(cogs_paise=130000))
    a = _return(owner, sale["id"], qty=1, resellable=True)
    assert a.status_code == 201, a.text
    a = a.json()
    assert (a["qty"], a["sale_taxable_paise"], a["cogs_paise"], a["returns_cost_paise"]) == (
        "-1.000",
        -66571,
        -43333,
        0,
    )
    assert a["source"] == "return" and a["reverses_id"] == str(sale["id"]) and a["source_ref"].endswith("/1")
    assert a["sale_date"] == "2026-11-20" and a["return_flag"] and a["return_reason_code"] == "size_issue"
    b = _return(owner, sale["id"], qty=2, resellable=False, day="2026-11-25").json()
    # the last pieces take what is left, so the returns add up to the sale exactly; damaged: cost kept as a loss
    assert sale["sale_taxable_paise"] == 199714  # 3 x ₹699 at 5%
    assert (b["sale_taxable_paise"], b["cogs_paise"], b["returns_cost_paise"]) == (-(199714 - 66571), 0, 86667)
    assert _return(owner, sale["id"], qty=1).status_code == 422  # nothing left to return


def test_return_checks(owner, kurtis):
    sale = _one_sale(owner, kurtis, qty=1)
    assert _return(owner, sale["id"], qty=2).status_code == 422
    assert _return(owner, sale["id"], day="2026-11-01").status_code == 422  # before the sale date
    assert _return(owner, sale["id"], day="2099-01-01").status_code == 422
    assert (
        owner.post(
            f"/sales-ledger/{sale['id']}/returns",
            {"return_date": "2026-11-20", "qty": 1, "reason_code": "size_issue", "resellable": True},
        ).status_code
        == 422
    )  # no Idempotency-Key
    first = _return(owner, sale["id"], key="ret-1")
    again = _return(owner, sale["id"], key="ret-1")
    assert first.status_code == 201 and again.status_code == 200 and again.json() == first.json()


def test_store_sales_use_credit_notes_not_this_return(owner, kurtis):
    v = kurtis["CLS0170-LAVENDER-L"]
    purchase(owner, [(v, 2, 40000)])
    inv = invoice(owner, [(v, 1, None)])
    with tx() as conn:
        row_id = conn.execute(
            select(sales_ledger.c.id).where(sales_ledger.c.source_ref == f"{inv['invoice_number']}/1")
        ).scalar()
    r = _return(owner, row_id)
    assert r.status_code == 409 and "credit notes" in r.json()["error"]["message"]


# ---------------------------------------------------------------------------------------------------------------
# Undo, ledger list, personal data, the nightly check


def test_undo_removes_rows_and_held_rows_but_not_after_a_return(owner, kurtis):
    job = _import(owner, sx.FIXTURE.read_bytes())
    held = {h["row_key"]: h for h in _held(owner)}
    _map(owner, held["SHOPIFY/CLS2001/1"]["id"], kurtis["CLS0170-LAVENDER-L"])
    out = owner.post(f"/imports/{job['id']}/cancel", {"reason": "wrong file"}).json()
    assert out["status"] == "cancelled" and out["summary"]["removed"]["held_rows"] == 5
    assert _ledger() == {} and _held(owner) == [] and _held(owner, status="released") == []

    sale = _one_sale(owner, kurtis)
    assert _return(owner, sale["id"]).status_code == 201
    with tx() as conn:
        job_id = conn.execute(select(sales_ledger.c.import_job_id).where(sales_ledger.c.id == sale["id"])).scalar()
    r = owner.post(f"/imports/{job_id}/cancel", {"reason": "oops"})
    assert r.status_code == 409 and "Returns have been entered" in r.json()["error"]["message"]


def test_sales_ledger_list_filters(owner, kurtis):
    _one_sale(owner, kurtis, name="CLS2070")
    _one_sale(owner, kurtis, name="CLS2071", refunded="699.00")
    items = owner.get("/sales-ledger", params={"channel": "shopify"}).json()["items"]
    assert len(items) == 2
    flagged = owner.get("/sales-ledger", params={"review_flag": "refund_not_entered"}).json()["items"]
    assert [i["source_ref"] for i in flagged] == ["SHOPIFY/CLS2071/1"]
    assert owner.get("/sales-ledger", params={"from": "2026-11-05"}).json()["items"] == []


def test_personal_data_is_never_stored(owner, kurtis):
    job = _import(owner, sx.FIXTURE.read_bytes())
    with tx() as conn:
        att = conn.execute(select(import_jobs.c.file_attachment_id).where(import_jobs.c.id == job["id"])).scalar()
        _, stored = storage.load(conn, att)
        held = json.dumps([dict(r._mapping) for r in conn.execute(select(held_rows))], default=str)
    header = stored.decode().splitlines()[0].split(",")
    assert header[:2] == ["_row", "_problem"] and sorted(header[2:]) == sorted(so.KEEP)  # in the file's order
    for value in set(sx.PERSONAL.values()):
        assert value not in stored.decode() and value not in held


def test_nightly_ledger_check_ignores_shopify_rows(owner, kurtis):
    sale = _one_sale(owner, kurtis)
    _return(owner, sale["id"])
    assert tasks.ledger_check() == {"row_problems": 0, "total_problems": 0}


def test_suggested_sku():
    assert so.suggested_sku(sx.LAVENDER_L) == "CLS0170-LAVENDER-L"
    assert so.suggested_sku(sx.BLUE_XXL) == "CLS0170-ROYAL-BLUE-XXL"
    assert so.suggested_sku(sx.NET_COTTA) is None


# ---------------------------------------------------------------------------------------------------------------
# Screens batch 1: system changes (docs/phase-1b-screens-batch-1-design.md W-3, W-6, W-7)


def _preview(owner, row_id, qty=1, resellable=True, day="2026-11-20"):
    return owner.post(
        f"/sales-ledger/{row_id}/returns/preview",
        {"return_date": day, "qty": qty, "reason_code": "size_issue", "resellable": resellable},
    )


def test_return_preview_matches_what_is_saved_and_saves_nothing(owner, kurtis):
    sale = _one_sale(owner, kurtis, qty=3)
    with tx() as conn:
        conn.execute(update(sales_ledger).where(sales_ledger.c.id == sale["id"]).values(cogs_paise=130000))
    for qty, resellable in ((1, True), (2, False)):  # the second takes what is left, as saving does
        p = _preview(owner, sale["id"], qty, resellable)
        assert p.status_code == 200, p.text
        p = p.json()
        assert len(_ledger()) == 1 + (qty == 2)  # the preview saved nothing
        saved = _return(owner, sale["id"], qty, resellable).json()
        for k in ("qty", "sale_taxable_paise", "cogs_paise", "returns_cost_paise"):
            assert p[k] == saved[k], k
    assert (p["qty_sold"], p["qty_returned_before"]) == ("3.000", "1.000")
    assert _preview(owner, sale["id"]).status_code == 422  # nothing left
    r = owner.get(f"/sales-ledger/{sale['id']}").json()
    assert [x["qty"] for x in r["returns"]] == ["-1.000", "-2.000"] and r["reverses"] is None
    back = owner.get(f"/sales-ledger/{r['returns'][0]['id']}").json()
    assert back["reverses"]["id"] == str(sale["id"]) and back["returns"] == []


def test_shipping_held_item_is_checked_again_by_a_later_export(owner, kurtis):
    item = [sx.item(sx.LAVENDER_L, sku="CLS0170-LAVENDER-L")]
    first = _import(owner, sx.to_csv(sx.order("CLS2080", item, shipping="50.00")))
    # still charged in the next export: still held, now under the new import, not counted as already imported
    again = _import(owner, sx.to_csv(sx.order("CLS2080", item, shipping="50.00", created="2026-11-01 10:15:01 +0530")))
    assert (again["rows_held"], again["rows_duplicate"]) == (1, 0)
    (h,) = _held(owner)
    assert h["reason"] == "shipping_charged" and h["import_job_id"] == again["id"]
    # fixed in Shopify: the next export adds it to sales, and the held item is gone
    fixed = _import(owner, sx.to_csv(sx.order("CLS2080", item)))
    assert (fixed["rows_ok"], fixed["rows_held"], fixed["rows_duplicate"]) == (1, 0, 0)
    assert _held(owner) == [] and _ledger()["SHOPIFY/CLS2080/1"]["import_job_id"] == uuid.UUID(fixed["id"])
    # undoing the first import no longer touches it
    assert owner.post(f"/imports/{first['id']}/cancel", {"reason": "old"}).status_code == 200
    assert "SHOPIFY/CLS2080/1" in _ledger()


def test_shipping_fixed_but_unmatched_goes_on_to_matching(owner, kurtis):
    _import(owner, sx.to_csv(sx.order("CLS2081", [sx.item(sx.NET_COTTA, price="550.00")], shipping="50.00")))
    _import(owner, sx.to_csv(sx.order("CLS2081", [sx.item(sx.NET_COTTA, price="550.00")])))
    (h,) = _held(owner)
    assert h["reason"] == "unmapped"


def test_shopify_item_name_is_kept_on_sale_and_return_rows(owner, kurtis):
    sale = _one_sale(owner, kurtis)  # matched straight away by SKU
    assert sale["item_name"] == sx.LAVENDER_L
    assert _return(owner, sale["id"]).json()["item_name"] == sx.LAVENDER_L
    messy = "  Net Cotta Kurti with Yoke Heavy Embroidery -  White / M"
    _import(owner, sx.to_csv(sx.order("CLS2082", [sx.item(messy)])))
    (h,) = _held(owner)
    _map(owner, h["id"], kurtis["NETCOTTA-WHITE-M"])
    assert _ledger()["SHOPIFY/CLS2082/1"]["item_name"] == sx.NET_COTTA


def test_import_list_says_who_imported(owner, kurtis):
    _import(owner, sx.FIXTURE.read_bytes())
    (job,) = owner.get("/imports", params={"type": "shopify_orders"}).json()["items"]
    assert job["created_by_name"] and "error_report" not in job


def test_ledger_row_links_its_invoice(owner, kurtis):
    v = kurtis["CLS0170-LAVENDER-L"]
    purchase(owner, [(v, 2, 40000)])
    inv = invoice(owner, [(v, 1, None)])
    (r,) = owner.get("/sales-ledger", params={"source": "invoice"}).json()["items"]
    assert r["invoice_id"] == inv["id"] and r["product_name"] == "Kantha cotton coord set"
    assert owner.get(f"/sales-ledger/{r['id']}").json()["invoice_id"] == inv["id"]
