"""Phase 1b increment 4: cost per SKU (docs/phase-1b-increment-4-design.md, C-1 to C-14 and section 4)."""

import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from app.config import get_settings
from app.core.fy import today_ist
from app.db import tx
from app.tables import audit_events, batches, sales_ledger
from tests import shopify_export as sx
from tests.helpers import invoice, loc, product, supplier

L, XXL = "CLS0170-LAVENDER-L", "CLS0170-LAVENDER-XXL"


@pytest.fixture
def kurti(owner):
    """One product with two SKUs: {"id", L: variant id, XXL: variant id}."""
    p = product(owner, name="Coord set", variants=[{"price": 69900, "sku": L}, {"price": 69900, "sku": XXL}])
    return {"id": p["id"], **{v["sku"]: v["id"] for v in p["variants"]}}


@pytest.fixture
def average_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "average_cost_enabled", True)


def _buy(owner, bill_date, *lines, transport=0) -> dict:
    r = owner.post(
        "/purchases",
        {
            "supplier_id": supplier(owner, f"S-{uuid.uuid4().hex[:6]}"),
            "location_id": loc(owner, "GODOWN"),
            "bill_number": f"B-{uuid.uuid4().hex[:6]}",
            "bill_date": bill_date,
            "transport_paise": transport,
            "lines": [{"variant_id": v, "qty": str(q), "unit_price_paise": c, "gst_rate": "5"} for v, q, c in lines],
        },
        idem=True,
    )
    assert r.status_code == 201, r.text
    return r.json()


def _sell(owner, *sales) -> str:
    """Import Shopify sales: (order name, SKU, shipping date, quantity). Gives back the import job id."""
    orders = [
        sx.order(
            name,
            [sx.item(f"Item {sku}", sku=sku, qty=qty)],
            created=f"{day} 09:00:00 +0530",
            fulfilled=f"{day} 12:00:00 +0530",
        )
        for name, sku, day, qty in sales
    ]
    h = {**owner.h, "Idempotency-Key": str(uuid.uuid4())}
    job = owner.c.post(
        "/api/v1/imports",
        headers=h,
        data={"type": "shopify_orders"},
        files={"file": ("orders_export.csv", sx.to_csv(*orders), "text/csv")},
    ).json()
    r = owner.post(f"/imports/{job['id']}/commit", {"accept_failed_rows": False}, idem=True)
    assert r.status_code == 200, r.text
    return job["id"]


def _choose(owner, expect=201, **body):
    r = owner.post("/sku-costs", body, idem=True)
    assert r.status_code == expect, r.text
    return r.json()


def _row(order: str):
    with tx() as conn:
        return conn.execute(select(sales_ledger).where(sales_ledger.c.source_ref == f"SHOPIFY/{order}/1")).first()


def _cost(order: str):
    """The sale's cost, or None when it is without cost."""
    r = _row(order)
    assert (r.cogs_basis == "sku_cost") == (r.cost_choice_id is not None)
    if r.cogs_basis == "unknown":
        assert r.cogs_paise == 0
        return None
    return r.cogs_paise


def _fill(owner, expect=200, **scope):
    p = owner.post("/sku-costs/fill/preview", scope).json()
    r = owner.post(
        "/sku-costs/fill",
        {**scope, "expected_sales": p["sales"], "expected_cost_paise": p["cost_paise"]},
        idem=True,
    )
    assert r.status_code == expect, r.text
    return p


def _preview_change(owner, **scope):
    r = owner.post("/sku-costs/change/preview", scope)
    assert r.status_code == 200, r.text
    return r.json()


def _change(owner, **scope):
    p = _preview_change(owner, **scope)
    r = owner.post(
        "/sku-costs/change",
        {
            **scope,
            "expected_sales": p["sales"],
            "expected_new_cost_paise": p["new_cost_paise"],
            "reason": "Typing mistake",
        },
        idem=True,
    )
    assert r.status_code == 200, r.text
    return p


def _return(owner, order, qty, resellable, day="2026-11-28"):
    r = owner.post(
        f"/sales-ledger/{_row(order).id}/returns",
        {"return_date": day, "qty": qty, "reason_code": "size_issue", "resellable": resellable},
        idem=True,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _by_id(row_id):
    with tx() as conn:
        return conn.execute(select(sales_ledger).where(sales_ledger.c.id == row_id)).first()


# ---------------------------------------------------------------------------------------------------------------
# The example in the design note, section 3


def _example(owner, kurti):
    _buy(owner, "2026-11-01", (kurti[L], 10, 46000))
    _buy(owner, "2026-11-20", (kurti[L], 30, 42000))
    _choose(owner, product_id=kurti["id"], start_date="2026-04-01", method="entered", unit_cost_paise=45000)


SALES = [
    ("CLS1", L, "2026-03-15", 1),
    ("CLS2", L, "2026-10-10", 1),
    ("CLS3", L, "2026-11-05", 1),
    ("CLS4", L, "2026-11-25", 1),
]


def test_the_design_note_example(owner, kurti):
    _example(owner, kurti)
    _choose(owner, product_id=kurti["id"], start_date="2026-11-01", method="latest_batch")
    _sell(owner, *SALES)  # imported long after every sale: only stock by the sale date counts (C-2)
    assert [_cost(o[0]) for o in SALES] == [None, 45000, 46000, 42000]


def test_weighted_average_once_switched_on(owner, kurti, average_on):
    _example(owner, kurti)
    _choose(owner, product_id=kurti["id"], start_date="2026-11-01", method="average_batch")
    # Selling stock in the store does not move the average (C-6)
    invoice(owner, [(kurti[L], 8, None)], location="GODOWN")
    _sell(owner, *SALES)
    assert [_cost(o[0]) for o in SALES] == [None, 45000, 46000, 43000]


def test_weighted_average_is_refused_while_switched_off(owner, kurti, monkeypatch):
    body = {"product_id": kurti["id"], "start_date": "2026-11-01", "method": "average_batch"}
    assert "CA" in _choose(owner, expect=409, **body)["error"]["message"]
    # Switched off again after use: nothing is worked out with it
    monkeypatch.setattr(get_settings(), "average_cost_enabled", True)
    _choose(owner, **body)
    monkeypatch.setattr(get_settings(), "average_cost_enabled", False)
    _buy(owner, "2026-11-01", (kurti[L], 10, 46000))
    _sell(owner, SALES[2])
    assert _cost("CLS3") is None
    p = owner.post("/sku-costs/fill/preview", {}).json()
    assert p["still_without_cost_by_reason"] == {"average_off": 1}


def test_average_is_rounded_once_for_the_whole_quantity(owner, kurti, average_on):
    _buy(owner, "2026-11-01", (kurti[L], 1, 10000), (kurti[L], 2, 10001))  # 30002 / 3 = 10000.67 a piece
    _choose(owner, product_id=kurti["id"], start_date="2026-11-01", method="average_batch")
    _sell(owner, ("CLS3", L, "2026-11-05", 3))
    assert _cost("CLS3") == 30002  # not 3 x 10001


# ---------------------------------------------------------------------------------------------------------------
# Which stock counts


def test_opening_stock_counts_from_the_day_it_was_entered(owner, kurti):
    r = owner.post(
        "/stock/opening",
        {
            "variant_id": kurti[L],
            "location_id": loc(owner, "GODOWN"),
            "qty": "5",
            "unit_cost_paise": 46000,
            "reason": "Opening",
        },
    )
    assert r.status_code == 201, r.text
    with tx() as conn:  # 20:00 UTC on the 9th is already the 10th in India
        conn.execute(update(batches).values(received_at=text("'2026-11-09 20:00:00+00'::timestamptz")))
    _choose(owner, product_id=kurti["id"], start_date="2026-04-01", method="latest_batch")
    _sell(owner, ("CLS1", L, "2026-11-09", 1), ("CLS2", L, "2026-11-10", 1))
    assert (_cost("CLS1"), _cost("CLS2")) == (None, 46000)


def test_damaged_corrected_zero_cost_and_reversed_stock_never_count(owner, kurti, average_on):
    _buy(owner, "2026-11-01", (kurti[L], 10, 46000))
    gone = _buy(owner, "2026-11-02", (kurti[L], 10, 99000))
    assert owner.post(f"/purchases/{gone['id']}/reverse", {"reason": "Wrong bill"}).status_code == 200
    _buy(owner, "2026-11-03", (kurti[L], 10, 0))  # no cost: ignored (C-8)
    with tx() as conn:
        for origin in ("damaged_move", "return_damaged", "adjustment"):
            conn.execute(
                text(
                    "INSERT INTO batches (variant_id, location_id, origin, qty_received, qty_remaining, "
                    "unit_cost_paise, received_at) VALUES (:v, :l, :o, 50, 50, 77000, '2026-11-04 06:00+00')"
                ),
                {"v": kurti[L], "l": loc(owner, "GODOWN"), "o": origin},
            )
    _choose(owner, product_id=kurti["id"], start_date="2026-11-01", method="latest_batch")
    _choose(owner, variant_id=kurti[L], start_date="2026-11-10", method="average_batch")
    _sell(owner, ("CLS3", L, "2026-11-05", 1), ("CLS4", L, "2026-11-25", 1))
    assert (_cost("CLS3"), _cost("CLS4")) == (46000, 46000)


def test_cost_has_transport_and_no_gst(owner, kurti):
    _buy(owner, "2026-11-01", (kurti[L], 10, 46000), transport=5000)
    _choose(owner, product_id=kurti["id"], start_date="2026-11-01", method="latest_batch")
    _sell(owner, ("CLS3", L, "2026-11-05", 2))
    assert _cost("CLS3") == 2 * 46500


def test_same_day_bills_use_the_one_entered_last(owner, kurti):
    _buy(owner, "2026-11-01", (kurti[L], 10, 46000))
    _buy(owner, "2026-11-01", (kurti[L], 10, 42000))
    _choose(owner, product_id=kurti["id"], start_date="2026-11-01", method="latest_batch")
    _sell(owner, SALES[2])
    assert _cost("CLS3") == 42000


def test_one_bill_with_the_sku_at_two_costs_is_not_guessed(owner, kurti):
    _buy(owner, "2026-11-01", (kurti[L], 10, 46000), (kurti[L], 10, 42000))
    _choose(owner, product_id=kurti["id"], start_date="2026-11-01", method="latest_batch")
    _sell(owner, SALES[2])
    assert _cost("CLS3") is None
    p = owner.post("/sku-costs/fill/preview", {"product_id": kurti["id"]}).json()
    assert (p["sales"], p["still_without_cost_by_reason"]) == (0, {"unclear_bill": 1})


# ---------------------------------------------------------------------------------------------------------------
# Choices


def test_a_sku_has_its_own_choice_then_follows_its_product_again(owner, kurti):
    _choose(owner, product_id=kurti["id"], start_date="2026-10-01", method="entered", unit_cost_paise=45000)
    _choose(owner, variant_id=kurti[XXL], start_date="2026-11-01", method="entered", unit_cost_paise=50000)
    _choose(owner, variant_id=kurti[XXL], start_date="2026-11-20", method="follow_product")
    _sell(
        owner,
        ("CLS1", XXL, "2026-10-31", 1),
        ("CLS2", XXL, "2026-11-01", 1),
        ("CLS3", L, "2026-11-01", 1),
        ("CLS4", XXL, "2026-11-20", 1),
    )
    assert [_cost(f"CLS{n}") for n in (1, 2, 3, 4)] == [45000, 50000, 45000, 45000]


def test_choices_that_are_refused(owner, kurti):
    ok = {"product_id": kurti["id"], "start_date": "2026-11-01"}
    tomorrow = (today_ist() + timedelta(days=1)).isoformat()
    for change in (
        {"method": "entered"},
        {"method": "entered", "unit_cost_paise": 0},
        {"method": "latest_batch", "unit_cost_paise": 100},
        {"method": "follow_product"},
        {"method": "latest_batch", "start_date": tomorrow},
        {"method": "latest_batch", "variant_id": kurti[L]},
        {"method": "latest_batch", "product_id": None},
    ):
        _choose(owner, expect=422, **{**ok, **change})
    _choose(owner, expect=404, product_id=str(uuid.uuid4()), start_date="2026-11-01", method="latest_batch")
    _choose(owner, expect=404, variant_id=str(uuid.uuid4()), start_date="2026-11-01", method="latest_batch")
    _choose(owner, **ok, method="latest_batch")
    _choose(owner, expect=409, **ok, method="entered", unit_cost_paise=100)  # replace it instead


def test_a_wrong_choice_is_replaced_with_a_reason_and_kept(owner, kurti):
    c = _choose(owner, product_id=kurti["id"], start_date="2026-11-01", method="entered", unit_cost_paise=54000)
    _sell(owner, SALES[2])
    new = {"start_date": "2026-11-01", "method": "entered", "unit_cost_paise": 45000}
    assert owner.post(f"/sku-costs/{c['id']}/replace", new, idem=True).status_code == 422  # no reason
    r = owner.post(f"/sku-costs/{c['id']}/replace", {**new, "reason": "Typed 540 for 450"}, idem=True)
    assert r.status_code == 201, r.text
    assert owner.post(f"/sku-costs/{c['id']}/replace", {**new, "reason": "Again"}, idem=True).status_code == 409
    got = owner.get(f"/sku-costs/products/{kurti['id']}").json()
    assert [x["unit_cost_paise"] for x in got["choices"]] == [45000]
    assert [(x["unit_cost_paise"], x["replaced_reason"]) for x in got["replaced"]] == [(54000, "Typed 540 for 450")]
    assert got["replaced"][0]["replacement_id"] == got["choices"][0]["id"]
    assert _cost("CLS3") == 54000  # a saved cost never changes by itself (C-14)


def test_a_choice_made_by_mistake_is_removed_with_a_reason_and_kept(owner, kurti):
    first = _choose(owner, product_id=kurti["id"], start_date="2026-10-01", method="entered", unit_cost_paise=45000)
    wrong = _choose(owner, product_id=kurti["id"], start_date="2026-11-01", method="entered", unit_cost_paise=54000)
    _sell(owner, SALES[2])
    url = f"/sku-costs/{wrong['id']}/remove"
    assert owner.post(url, {}, idem=True).status_code == 422  # no reason
    a, b = (owner.post(url, {"reason": "Wrong product"}, idem="one-click") for _ in range(2))
    assert a.status_code == b.status_code == 200 and a.json() == b.json()
    assert owner.post(url, {"reason": "Wrong product"}, idem=True).status_code == 409
    assert _cost("CLS3") == 54000  # a saved cost never changes by itself (C-14)
    _sell(owner, SALES[3])
    assert _cost("CLS4") == 45000  # the choice before it applies again

    assert owner.post(f"/sku-costs/{first['id']}/remove", {"reason": "Wrong product"}, idem=True).status_code == 200
    got = owner.get(f"/sku-costs/products/{kurti['id']}").json()
    assert got["choices"] == [] and [s["missing"] for s in got["skus"]] == ["no_choice", "no_choice"]
    assert [(x["replaced_reason"], x["replacement_id"]) for x in got["replaced"]] == [("Wrong product", None)] * 2
    _sell(owner, ("CLS5", L, "2026-11-25", 1))
    assert _cost("CLS5") is None
    # The same start date can be chosen again
    _choose(owner, product_id=kurti["id"], start_date="2026-11-01", method="latest_batch")


# ---------------------------------------------------------------------------------------------------------------
# Filling sales without a cost (C-11, C-13)


def test_nothing_is_assumed_then_the_owner_fills_after_a_preview(owner, kurti):
    _buy(owner, "2026-11-01", (kurti[L], 10, 46000))
    _sell(owner, *SALES)
    assert [_cost(o[0]) for o in SALES] == [None] * 4
    _choose(owner, product_id=kurti["id"], start_date="2026-10-01", method="latest_batch")
    assert _cost("CLS3") is None  # choosing fills nothing

    p = owner.post("/sku-costs/fill/preview", {"product_id": kurti["id"]}).json()
    assert (p["sales"], p["cost_paise"], p["still_without_cost"]) == (2, 92000, 2)
    assert p["still_without_cost_by_reason"] == {"no_choice": 1, "no_stock": 1}
    assert [(i["source_ref"], i["cost_paise"]) for i in p["items"]] == [
        ("SHOPIFY/CLS3/1", 46000),
        ("SHOPIFY/CLS4/1", 46000),
    ]
    assert _cost("CLS3") is None  # the preview saves nothing
    _fill(owner, product_id=kurti["id"])
    assert [_cost(o[0]) for o in SALES] == [None, None, 46000, 46000]


def test_fill_keeps_to_its_scope_and_refuses_figures_the_owner_did_not_see(owner, kurti):
    _sell(owner, ("CLS1", L, "2026-11-05", 1), ("CLS2", XXL, "2026-11-05", 1), ("CLS3", L, "2026-11-25", 1))
    _choose(owner, product_id=kurti["id"], start_date="2026-10-01", method="entered", unit_cost_paise=45000)
    body = {"variant_id": kurti[L], "to_date": "2026-11-10"}
    r = owner.post("/sku-costs/fill", {**body, "expected_sales": 1, "expected_cost_paise": 44000}, idem=True)
    assert r.status_code == 409 and r.json()["error"]["details"]["cost_paise"] == 45000
    assert _cost("CLS1") is None
    _fill(owner, **body)
    assert [_cost(f"CLS{n}") for n in (1, 2, 3)] == [45000, None, None]


def test_sending_a_fill_twice_saves_once(owner, kurti):
    _sell(owner, SALES[2])
    _choose(owner, product_id=kurti["id"], start_date="2026-10-01", method="entered", unit_cost_paise=45000)
    body = {"expected_sales": 1, "expected_cost_paise": 45000}
    a, b = (owner.post("/sku-costs/fill", body, idem="same-key") for _ in range(2))
    assert a.status_code == b.status_code == 200 and a.json() == b.json()
    assert b.headers["Idempotent-Replayed"] == "true"
    with tx() as conn:
        found = conn.execute(select(audit_events.c.action).where(audit_events.c.action == "sku_cost.filled")).all()
    assert len(found) == 1


def test_held_items_get_their_cost_when_matched(owner, kurti):
    _choose(owner, product_id=kurti["id"], start_date="2026-10-01", method="entered", unit_cost_paise=45000)
    _sell(owner, ("CLS3", "NOT-A-SKU", "2026-11-05", 2))
    held = owner.get("/held-rows").json()["items"][0]
    assert owner.post(f"/held-rows/{held['id']}/map", {"variant_id": kurti[L]}).status_code == 200
    assert _cost("CLS3") == 90000


# ---------------------------------------------------------------------------------------------------------------
# Returns follow their sale (note 4.2, decision D)


def test_returns_entered_before_the_cost_follow_the_fill(owner, kurti):
    _sell(owner, ("CLS3", L, "2026-11-05", 3))
    good, bad = _return(owner, "CLS3", 1, True), _return(owner, "CLS3", 2, False)
    _choose(owner, product_id=kurti["id"], start_date="2026-10-01", method="entered", unit_cost_paise=45000)
    _fill(owner)
    assert _cost("CLS3") == 135000
    g, b = _by_id(good), _by_id(bad)
    assert (g.cogs_paise, g.returns_cost_paise, g.cogs_basis) == (-45000, 0, "sku_cost")
    assert (b.cogs_paise, b.returns_cost_paise, b.cogs_basis) == (0, 90000, "sku_cost")
    # A return entered after the cost comes out the same, and the taxable value is never touched
    _sell(owner, ("CLS4", L, "2026-11-05", 3))
    late = _by_id(_return(owner, "CLS4", 1, True))
    assert (late.cogs_paise, late.cost_choice_id, late.sale_taxable_paise) == (
        g.cogs_paise,
        g.cost_choice_id,
        g.sale_taxable_paise,
    )


def test_returns_of_every_piece_add_up_to_the_sale(owner, kurti, average_on):
    _buy(owner, "2026-11-01", (kurti[L], 1, 10000), (kurti[L], 2, 10001))
    _sell(owner, ("CLS3", L, "2026-11-05", 3))
    ids = [_return(owner, "CLS3", 1, True) for _ in range(3)]
    _choose(owner, product_id=kurti["id"], start_date="2026-11-01", method="average_batch")
    _fill(owner)
    assert _cost("CLS3") == 30002 == -sum(_by_id(i).cogs_paise for i in ids)


# ---------------------------------------------------------------------------------------------------------------
# Changing saved costs (C-14)


def test_saved_costs_change_only_when_asked_and_the_old_figure_is_kept(owner, kurti):
    _buy(owner, "2026-11-01", (kurti[L], 10, 46000))
    _choose(owner, product_id=kurti["id"], start_date="2026-10-01", method="latest_batch")
    _sell(owner, SALES[2], SALES[3])
    back = _return(owner, "CLS4", 1, True)
    _buy(owner, "2026-11-20", (kurti[L], 30, 42000))  # a bill added late
    assert _cost("CLS4") == 46000

    p = _preview_change(owner, product_id=kurti["id"])
    assert (p["sales"], p["old_cost_paise"], p["new_cost_paise"], p["left_without_cost"]) == (1, 46000, 42000, 0)
    assert [(i["source_ref"], i["old_cost_paise"], i["cost_paise"]) for i in p["items"]] == [
        ("SHOPIFY/CLS4/1", 46000, 42000)
    ]
    assert _cost("CLS4") == 46000  # the preview saves nothing
    wrong = {"product_id": kurti["id"], "expected_sales": 1, "expected_new_cost_paise": 1, "reason": "Late bill"}
    assert owner.post("/sku-costs/change", wrong, idem=True).status_code == 409
    no_reason = {"product_id": kurti["id"], "expected_sales": 1, "expected_new_cost_paise": 42000}
    assert owner.post("/sku-costs/change", no_reason, idem=True).status_code == 422

    _change(owner, product_id=kurti["id"])
    assert (_cost("CLS3"), _cost("CLS4"), _by_id(back).cogs_paise) == (46000, 42000, -42000)
    history = owner.get("/sku-costs/changes", params={"product_id": kurti["id"]}).json()["items"]
    assert {(h["source_ref"], h["old_cogs_paise"], h["new_cogs_paise"], h["reason"]) for h in history} == {
        ("SHOPIFY/CLS4/1", 46000, 42000, "Typing mistake"),
        ("RETURN/SHOPIFY/CLS4/1/1", -46000, -42000, "Typing mistake"),
    }
    assert _preview_change(owner, product_id=kurti["id"])["sales"] == 0


def test_a_reversed_purchase_changes_nothing_until_asked(owner, kurti):
    b = _buy(owner, "2026-11-01", (kurti[L], 10, 46000))
    _choose(owner, product_id=kurti["id"], start_date="2026-10-01", method="latest_batch")
    _sell(owner, SALES[2])
    assert owner.post(f"/purchases/{b['id']}/reverse", {"reason": "Wrong bill"}).status_code == 200
    assert _cost("CLS3") == 46000
    p = _change(owner, variant_id=kurti[L])
    assert (p["left_without_cost"], p["items"][0]["cost_paise"], p["items"][0]["missing"]) == (1, None, "no_stock")
    assert _cost("CLS3") is None


def test_the_history_cannot_be_edited_and_outlives_an_undone_import(owner, kurti):
    _buy(owner, "2026-11-01", (kurti[L], 10, 46000))
    _choose(owner, product_id=kurti["id"], start_date="2026-10-01", method="latest_batch")
    job = _sell(owner, SALES[2])
    _buy(owner, "2026-11-02", (kurti[L], 10, 42000))
    _change(owner, product_id=kurti["id"])
    for sql in ("UPDATE sku_cost_changes SET reason = 'x'", "DELETE FROM sku_cost_changes"):
        with pytest.raises(DBAPIError), tx() as conn:
            conn.execute(text(sql))
    assert owner.post(f"/imports/{job}/cancel", {"reason": "Wrong file"}).status_code == 200
    assert _row("CLS3") is None
    assert len(owner.get("/sku-costs/changes").json()["items"]) == 1


def test_store_sales_keep_their_fifo_cost(owner, kurti):
    _buy(owner, "2026-11-01", (kurti[L], 10, 46000))
    invoice(owner, [(kurti[L], 1, None)], location="GODOWN")
    _choose(owner, product_id=kurti["id"], start_date="2026-04-01", method="entered", unit_cost_paise=100)
    assert owner.post("/sku-costs/fill/preview", {}).json()["sales"] == 0
    assert _preview_change(owner, product_id=kurti["id"])["sales"] == 0
    with tx() as conn:
        r = conn.execute(select(sales_ledger)).first()
    assert (r.cogs_paise, r.cogs_basis) == (46000, "fifo_batch")


# ---------------------------------------------------------------------------------------------------------------
# Reading


def test_lists_show_the_choice_in_force_and_what_has_no_cost(owner, kurti):
    other = product(owner, name="Silk set", variants=[{"price": 100, "sku": "SILK"}])
    _sell(owner, SALES[2], SALES[3])
    _choose(owner, product_id=kurti["id"], start_date="2026-10-01", method="entered", unit_cost_paise=45000)
    _choose(owner, product_id=kurti["id"], start_date="2026-12-01", method="latest_batch")
    _choose(owner, variant_id=kurti[XXL], start_date="2026-12-01", method="entered", unit_cost_paise=50000)
    got = owner.get("/sku-costs").json()
    assert got["average_cost_enabled"] is False
    assert [(i["name"], i["sales_without_cost"], (i["choice"] or {}).get("method")) for i in got["items"]] == [
        ("Coord set", 2, "latest_batch"),
        ("Silk set", 0, None),
    ]
    assert [i["id"] for i in owner.get("/sku-costs", params={"without_cost": True}).json()["items"]] == [kurti["id"]]
    assert [i["id"] for i in owner.get("/sku-costs", params={"q": "silk"}).json()["items"]] == [other["id"]]
    one = owner.get(f"/sku-costs/products/{kurti['id']}").json()
    assert [(x["sku"], x["method"], x["own_choice"], x["unit_cost_paise"], x["missing"]) for x in one["skus"]] == [
        (L, "latest_batch", False, None, "no_stock"),
        (XXL, "entered", True, 50000, None),
    ]
    assert [date.fromisoformat(c["start_date"]).month for c in one["choices"]].count(12) == 2


# ---------------------------------------------------------------------------------------------------------------
# For the Product costs screen (docs/phase-1b-screens-product-costs-design.md, P-2, P-3, P-5, P-8)


def test_one_method_for_several_products_leaves_those_with_a_method_alone(owner, kurti):
    silk = product(owner, name="Silk set", variants=[{"price": 100, "sku": "SILK"}])
    wool = product(owner, name="Wool set", variants=[{"price": 100, "sku": "WOOL"}])
    _choose(owner, product_id=silk["id"], start_date="2026-12-01", method="entered", unit_cost_paise=45000)
    _choose(owner, variant_id=kurti[XXL], start_date="2026-12-01", method="entered", unit_cost_paise=50000)
    ids = {"product_ids": [wool["id"], silk["id"], kurti["id"]]}
    left = [{"product_id": silk["id"], "name": "Silk set"}]
    p = owner.post("/sku-costs/several/preview", ids).json()
    # A SKU's own method does not count as the product's (4.2)
    assert p == {"product_ids": [kurti["id"], wool["id"]], "left_alone": left}
    assert owner.get(f"/sku-costs/products/{wool['id']}").json()["choices"] == []  # the preview saved nothing

    body = {**ids, "start_date": "2026-04-01", "method": "latest_batch"}
    a, b = (owner.post("/sku-costs/several", body, idem="one-click") for _ in range(2))
    assert (a.status_code, b.status_code) == (201, 200) and a.json() == b.json() == p
    got = {
        i["name"]: (i["choice"]["method"], i["choice"]["start_date"]) for i in owner.get("/sku-costs").json()["items"]
    }
    assert got == {
        "Coord set": ("latest_batch", "2026-04-01"),
        "Silk set": ("entered", "2026-12-01"),
        "Wool set": ("latest_batch", "2026-04-01"),
    }
    skus = owner.get(f"/sku-costs/products/{kurti['id']}").json()["skus"]
    assert [(x["sku"], x["own_choice"]) for x in skus] == [(L, False), (XXL, True)]
    with tx() as conn:
        n = conn.execute(select(audit_events).where(audit_events.c.action == "sku_cost.chosen")).fetchall()
    assert len(n) == 4


def test_several_products_checks(owner, kurti, monkeypatch):
    monkeypatch.setattr(get_settings(), "average_cost_enabled", False)
    body = {"product_ids": [kurti["id"]], "start_date": "2026-04-01", "method": "latest_batch"}

    def status(**over):
        return owner.post("/sku-costs/several", {**body, **over}, idem=True).status_code

    assert status(method="entered", unit_cost_paise=45000) == 422  # a typed cost is set one at a time (P-2)
    assert status(method="average_batch") == 409  # off until the CA accepts it
    assert status(start_date=(today_ist() + timedelta(days=1)).isoformat()) == 422
    assert status(product_ids=[]) == 422
    assert status(product_ids=[kurti["id"], str(uuid.uuid4())]) == 404
    assert owner.get(f"/sku-costs/products/{kurti['id']}").json()["choices"] == []


def test_fill_covers_only_the_products_asked_for(owner, kurti):
    silk = product(owner, name="Silk set", variants=[{"price": 100, "sku": "SILK"}])
    wool = product(owner, name="Wool set", variants=[{"price": 100, "sku": "WOOL"}])
    _sell(owner, SALES[2], ("S1", "SILK", "2026-11-05", 1), ("W1", "WOOL", "2026-11-05", 1))
    for p, cost in ((kurti, 45000), (silk, 30000), (wool, 20000)):
        _choose(owner, product_id=p["id"], start_date="2026-04-01", method="entered", unit_cost_paise=cost)
    p = _fill(owner, product_ids=[kurti["id"], silk["id"]])
    assert (p["sales"], p["cost_paise"]) == (2, 75000)
    assert [_cost(o) for o in ("CLS3", "S1", "W1")] == [45000, 30000, None]
    assert owner.post("/sku-costs/fill/preview", {"product_ids": []}).status_code == 422  # never "everything"


def test_the_ledger_shows_the_method_and_finds_sales_without_a_cost(owner, kurti):
    _buy(owner, "2026-11-01", (kurti[L], 10, 46000))
    invoice(owner, [(kurti[L], 1, None)], location="GODOWN")
    _choose(owner, product_id=kurti["id"], start_date="2026-11-01", method="latest_batch")
    _sell(owner, *SALES[1:3])  # CLS2 is before the method's start date
    _return(owner, "CLS2", 1, True)
    got = owner.get("/sales-ledger", params={"without_cost": True}).json()
    assert [r["source_ref"] for r in got["items"]] == ["SHOPIFY/CLS2/1"]  # the sale, not its return
    assert got["total_estimate"] == 1  # the number on the menu
    assert owner.get("/sales-ledger").json()["total_estimate"] == 4
    assert owner.get(f"/sales-ledger/{_row('CLS3').id}").json()["cost_method"] == "latest_batch"
    sale = owner.get(f"/sales-ledger/{_row('CLS2').id}").json()
    assert (sale["cost_method"], sale["returns"][0]["cogs_basis"]) == (None, "unknown")
    store = owner.get("/sales-ledger", params={"channel": "store"}).json()["items"][0]
    assert (store["cost_method"], store["cogs_basis"], store["cogs_paise"]) == (None, "fifo_batch", 46000)
