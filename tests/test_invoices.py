"""12.1 items 3 (insufficient stock), 4 (numbering), 6 (tax)."""
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest import mock

import pytest
from sqlalchemy import func, select

from app.core.errors import AppError
from app.db import tx
from app.modules.sales import invoices as inv_mod
from app.modules.sales.invoices import InvoiceIn, create_invoice
from app.tables import invoices, number_series, stock_movements, users
from tests.helpers import balance, invoice, loc, product, purchase, variant


def _series_next(fy=None):
    with tx() as conn:
        return conn.execute(select(number_series.c.next_value).where(number_series.c.series_code == "INV")
                            .order_by(number_series.c.financial_year)).scalars().first()


def test_insufficient_stock_refuses_whole_sale(owner):
    a, b = variant(owner), variant(owner)
    purchase(owner, [(a["id"], 5, 100), (b["id"], 1, 100)])
    before_next = _series_next()
    with tx() as conn:
        moves_before = conn.execute(select(func.count()).select_from(stock_movements)).scalar()
    r = owner.post("/invoices", {"location_id": loc(owner), "payment_type": "cash", "lines": [
        {"variant_id": a["id"], "qty": "2"}, {"variant_id": b["id"], "qty": "3"}]}, idem=True)
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "insufficient_stock"
    assert err["details"] == [{"variant_id": b["id"], "location_id": loc(owner), "sku": b["sku"],
                               "requested": "3.000", "available": "1.000"}]
    with tx() as conn:
        assert conn.execute(select(func.count()).select_from(invoices)).scalar() == 0
        assert conn.execute(select(func.count()).select_from(stock_movements)).scalar() == moves_before
    assert _series_next() == before_next
    assert balance(owner, a["id"]) == "5.000"


def test_numbers_are_consecutive_and_failure_leaves_no_gap(owner):
    v = variant(owner)
    purchase(owner, [(v["id"], 10, 100)])
    n1 = invoice(owner, [(v["id"], 1, None)])["invoice_number"]
    # Fail after the number is taken: the transaction rolls back, so the number is not used.
    with mock.patch.object(inv_mod, "raise_alert", side_effect=RuntimeError("boom")):
        with pytest.raises(RuntimeError):
            invoice(owner, [(v["id"], 1, None)])
    n2 = invoice(owner, [(v["id"], 1, None)])["invoice_number"]
    assert int(n1[-4:]) + 1 == int(n2[-4:])
    assert n1[:-4] == n2[:-4] and n1.startswith("INV-20")


def test_50_parallel_creates_give_unique_consecutive_numbers(owner):
    vs = [variant(owner) for _ in range(5)]
    purchase(owner, [(v["id"], 20, 100) for v in vs])
    with tx() as conn:
        uid = conn.execute(select(users.c.id).where(users.c.username == "owner")).scalar()
    user = SimpleNamespace(id=uid, role="owner", is_owner=True)
    store = loc(owner)
    barrier = threading.Barrier(50)

    def one(i):
        body = InvoiceIn(location_id=store, payment_type="cash",
                         lines=[{"variant_id": vs[i % 5]["id"], "qty": "1"}])
        barrier.wait()
        with tx() as conn:
            return create_invoice(conn, user, body, str(uuid.uuid4()))["invoice_number"]

    with ThreadPoolExecutor(max_workers=50) as ex:
        numbers = list(ex.map(one, range(50)))
    seq = sorted(int(n[-4:]) for n in numbers)
    assert len(set(numbers)) == 50
    assert seq == list(range(seq[0], seq[0] + 50))


def test_two_stores_selling_the_last_piece_exactly_one_succeeds(owner):
    v = variant(owner)
    purchase(owner, [(v["id"], 1, 100)], location="GODOWN")
    with tx() as conn:
        uid = conn.execute(select(users.c.id).where(users.c.username == "owner")).scalar()
    user = SimpleNamespace(id=uid, role="owner", is_owner=True)
    godown = loc(owner, "GODOWN")
    barrier = threading.Barrier(2)

    def one(_):
        body = InvoiceIn(location_id=godown, payment_type="cash", lines=[{"variant_id": v["id"], "qty": "1"}])
        barrier.wait()
        try:
            with tx() as conn:
                create_invoice(conn, user, body, str(uuid.uuid4()))
            return "ok"
        except AppError as e:
            return e.code

    with ThreadPoolExecutor(max_workers=2) as ex:
        results = sorted(ex.map(one, range(2)))
    assert results == ["insufficient_stock", "ok"]
    assert balance(owner, v["id"], "GODOWN") == "0.000"


def test_intra_state_splits_cgst_sgst_with_rounding(owner):
    v = variant(owner, price=1071)  # 5%: taxable 1020, tax 51 -> CGST 26 (half-up), SGST 25
    purchase(owner, [(v["id"], 5, 100)])
    inv = invoice(owner, [(v["id"], 1, None)])
    ln = inv["lines"][0]
    assert (ln["taxable_paise"], ln["cgst_paise"], ln["sgst_paise"], ln["igst_paise"]) == (1020, 26, 25, 0)
    assert inv["place_of_supply_state"] == "32"
    assert inv["total_paise"] == 1071


def test_inter_state_gives_igst(owner):
    v = variant(owner, price=105000)
    purchase(owner, [(v["id"], 5, 100)], location="GODOWN")
    inv = invoice(owner, [(v["id"], 1, None)], location="GODOWN", channel="online_other",
                  place_of_supply_state="29")
    ln = inv["lines"][0]
    assert (ln["taxable_paise"], ln["cgst_paise"], ln["sgst_paise"], ln["igst_paise"]) == (100000, 0, 0, 5000)


def test_delivery_sale_needs_place_of_supply(owner):
    v = variant(owner)
    purchase(owner, [(v["id"], 5, 100)], location="GODOWN")
    r = owner.post("/invoices", {"location_id": loc(owner, "GODOWN"), "payment_type": "cod",
                                 "channel": "online_other", "lines": [{"variant_id": v["id"], "qty": "1"}]}, idem=True)
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"] == "place_of_supply_state"


def test_discounts_applied_before_tax_and_spread_by_value(owner):
    a, b = variant(owner, price=100000), variant(owner, price=50000)
    purchase(owner, [(a["id"], 5, 100), (b["id"], 5, 100)])
    r = owner.post("/invoices", {"location_id": loc(owner), "payment_type": "upi", "discount_paise": 1000, "lines": [
        {"variant_id": a["id"], "qty": "1", "line_discount_paise": 0},
        {"variant_id": b["id"], "qty": "1"}]}, idem=True)
    inv = r.json()
    l1, l2 = inv["lines"]
    assert (l1["invoice_discount_share_paise"], l2["invoice_discount_share_paise"]) == (667, 333)
    assert l1["line_total_paise"] == 100000 - 667
    assert l1["taxable_paise"] == round((100000 - 667) * 100 / 105)
    assert inv["total_paise"] == 149000 and inv["discount_paise"] == 1000 and inv["subtotal_paise"] == 150000
    assert inv["taxable_paise"] + inv["cgst_paise"] + inv["sgst_paise"] + inv["igst_paise"] == inv["total_paise"]


def test_product_without_hsn_cannot_be_invoiced(owner):
    p = product(owner, hsn=None, rate=None)
    v = p["variants"][0]
    purchase(owner, [(v["id"], 2, 100)])
    r = owner.post("/invoices", {"location_id": loc(owner), "payment_type": "cash",
                                 "lines": [{"variant_id": v["id"], "qty": "1"}]}, idem=True)
    assert r.status_code == 409 and r.json()["error"]["details"][0]["sku"] == v["sku"]


def test_zero_price_needs_gift_reason(owner):
    v = variant(owner)
    purchase(owner, [(v["id"], 2, 100)])
    r = owner.post("/invoices", {"location_id": loc(owner), "payment_type": "cash",
                                 "lines": [{"variant_id": v["id"], "qty": "1", "unit_price_paise": 0}]}, idem=True)
    assert r.status_code == 422
    r = owner.post("/invoices", {"location_id": loc(owner), "payment_type": "cash", "lines": [
        {"variant_id": v["id"], "qty": "1", "unit_price_paise": 0, "gift_reason": "festival gift"}]}, idem=True)
    assert r.status_code == 201 and r.json()["total_paise"] == 0


def test_invoice_lines_keep_snapshot_after_product_edit(owner):
    p = product(owner, name="Original name")
    v = p["variants"][0]
    purchase(owner, [(v["id"], 2, 100)])
    inv = invoice(owner, [(v["id"], 1, None)])
    owner.patch(f"/products/{p['id']}", {"name": "New name", "hsn_code": "6211"})
    again = owner.get(f"/invoices/{inv['id']}").json()
    assert again["lines"][0]["product_name_snapshot"] == "Original name"
    assert again["lines"][0]["hsn_code"] == "6204"
