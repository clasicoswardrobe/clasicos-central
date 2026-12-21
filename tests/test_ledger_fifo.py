"""12.1 items 1 (ledger) and 2 (FIFO)."""
import random

from sqlalchemy import select, text

from app.db import tx
from app.jobs.tasks import balance_check
from app.tables import alerts, stock_movements
from tests.helpers import balance, invoice, loc, purchase, variant


def ledger_consistent() -> bool:
    return balance_check()["mismatches"] == 0


def test_fifo_takes_oldest_batch_and_cost_follows(owner):
    v = variant(owner)
    purchase(owner, [(v["id"], 2, 40000)])   # older, cost 400
    purchase(owner, [(v["id"], 3, 60000)])   # newer, cost 600
    inv = invoice(owner, [(v["id"], 3, None)])
    line = inv["lines"][0]
    # 2 from the old batch at 400 + 1 from the new batch at 600
    assert line["cost_paise"] == 2 * 40000 + 60000
    assert balance(owner, v["id"]) == "2.000"
    # Return restores the batches the sale took from, at their own cost
    cn = owner.post(f"/invoices/{inv['id']}/credit-notes", {"lines": [
        {"invoice_line_id": line["id"], "qty": "3", "resellable": True, "reason_code": "size_issue"}]}, idem=True)
    assert cn.status_code == 201, cn.text
    assert cn.json()["lines"][0]["cost_paise"] == line["cost_paise"]
    # Next sale again takes the oldest batch first (cost 400)
    inv2 = invoice(owner, [(v["id"], 1, None)])
    assert inv2["lines"][0]["cost_paise"] == 40000
    assert ledger_consistent()


def test_movements_are_append_only(owner):
    v = variant(owner)
    purchase(owner, [(v["id"], 1, 100)])
    import pytest
    from sqlalchemy.exc import DBAPIError
    with pytest.raises(DBAPIError):
        with tx() as conn:
            conn.execute(text("UPDATE stock_movements SET qty_delta = 5"))
    with pytest.raises(DBAPIError):
        with tx() as conn:
            conn.execute(text("DELETE FROM stock_movements"))


def test_random_sequence_keeps_ledger_equal_to_balances(owner):
    rng = random.Random(1234)
    vs = [variant(owner, price=50000 + i * 1000) for i in range(3)]
    store = loc(owner, "STORE-1")
    invoices = []
    count_period = iter([f"2025-{m:02d}" for m in range(1, 13)])
    for step in range(60):
        v = rng.choice(vs)["id"]
        op = rng.choice(["purchase", "purchase", "sale", "sale", "return", "writeoff", "count", "damaged", "cancel"])
        on_hand = int(float(balance(owner, v)))
        if op == "purchase":
            purchase(owner, [(v, rng.randint(1, 5), rng.randint(100, 900) * 100)], transport=rng.randint(0, 5000))
        elif op == "sale" and on_hand:
            invoices.append(invoice(owner, [(v, rng.randint(1, on_hand), None)]))
        elif op == "return" and invoices:
            inv = owner.get(f"/invoices/{rng.choice(invoices)['id']}").json()
            if inv["status"] == "issued":
                ln = inv["lines"][0]
                owner.post(f"/invoices/{inv['id']}/credit-notes", {"lines": [{
                    "invoice_line_id": ln["id"], "qty": "1", "resellable": rng.random() < 0.6,
                    "reason_code": "size_issue"}]}, idem=True)  # may 409 if fully returned
        elif op == "writeoff" and on_hand:
            w = owner.post("/write-offs", {"variant_id": v, "location_id": store, "qty": "1", "reason": "lost"}).json()
            owner.post(f"/write-offs/{w['id']}/approve", {})
        elif op == "count":
            c = owner.post("/counts", {"location_id": store, "period": next(count_period)}).json()
            counted = max(0, on_hand + rng.randint(-2, 2))
            owner.put(f"/counts/{c['id']}/lines", [{"variant_id": v, "counted_qty": str(counted)}])
            r = owner.post(f"/counts/{c['id']}/submit", {"lines": [{"variant_id": v, "reason": "miscount"}]}, idem=True)
            assert r.status_code == 200, r.text
        elif op == "damaged" and on_hand:
            r = owner.post("/stock/damaged", {"variant_id": v, "location_id": store, "qty": "1", "reason": "torn"})
            assert r.status_code == 201, r.text
        elif op == "cancel" and invoices:
            inv = rng.choice(invoices)
            owner.post(f"/invoices/{inv['id']}/cancel", {"reason": "customer cancelled"})
        assert ledger_consistent(), f"ledger mismatch after step {step} ({op})"
    with tx() as conn:
        assert conn.execute(select(alerts).where(alerts.c.alert_key == "balance_mismatch")).first() is None
        n = conn.execute(select(stock_movements)).fetchall()
    assert len(n) > 20


def test_balance_check_detects_tampering(owner):
    v = variant(owner)
    purchase(owner, [(v["id"], 3, 100)])
    with tx() as conn:
        conn.execute(text("UPDATE stock_balances SET qty_on_hand = 99"))
    assert balance_check()["mismatches"] == 1
    a = owner.get("/alerts", params={"type": "system_check"}).json()["items"]
    assert any(x["alert_key"] == "balance_mismatch" for x in a)


def test_landed_cost_shares_transport_by_line_value(owner):
    v1, v2 = variant(owner), variant(owner)
    p = purchase(owner, [(v1["id"], 10, 10000), (v2["id"], 5, 20000)], transport=3000, other=1000)
    # line values 100000 and 100000: charges 4000 split 2000/2000
    by_v = {ln["variant_id"]: ln for ln in p["lines"]}
    assert by_v[v1["id"]]["landed_unit_cost_paise"] == 10200   # (100000 + 2000) / 10
    assert by_v[v2["id"]]["landed_unit_cost_paise"] == 20400   # (100000 + 2000) / 5
    assert p["total_paise"] == 200000 + 4000 + 10000           # goods + charges + 5% GST
