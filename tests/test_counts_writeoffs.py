"""12.1 items 9 (counts) and 10 (write-offs)."""
from tests.helpers import balance, loc, purchase, variant


def test_count_flow(owner, staff):
    a, b, c = variant(owner), variant(owner), variant(owner)
    purchase(owner, [(a["id"], 10, 100), (b["id"], 5, 100), (c["id"], 3, 100)])
    store = loc(owner)
    r = staff.post("/counts", {"location_id": store, "period": "2026-12"})
    assert r.status_code == 201
    cid = r.json()["id"]
    # Opening again returns the same count, not a new one
    again = staff.post("/counts", {"location_id": store, "period": "2026-12"})
    assert again.status_code == 200 and again.json()["id"] == cid
    staff.put(f"/counts/{cid}/lines", [{"variant_id": a["id"], "counted_qty": "9"},
                                       {"variant_id": b["id"], "counted_qty": "5"}])
    staff.put(f"/counts/{cid}/lines", [{"variant_id": a["id"], "counted_qty": "8"},   # last value wins
                                       {"variant_id": c["id"], "counted_qty": "4"}])
    # Submit refused while a gap has no reason
    r = staff.post(f"/counts/{cid}/submit", {"lines": [{"variant_id": a["id"], "reason": "lost"}]}, idem=True)
    assert r.status_code == 422
    details = r.json()["error"]["details"]
    assert [d["variant_id"] for d in details] == [c["id"]]
    assert "gap_qty" not in details[0] and "1" not in details[0]["message"]  # staff count blind
    r = staff.post(f"/counts/{cid}/submit", {"lines": [{"variant_id": a["id"], "reason": "lost"},
                                                      {"variant_id": c["id"], "reason": "found"}]}, idem=True)
    assert r.status_code == 200, r.text
    assert {x["variant_id"] for x in r.json()["adjustments"]} == {a["id"], c["id"]}
    lines = {ln["variant_id"]: ln for ln in owner.get(f"/counts/{cid}").json()["lines"]}
    assert (lines[a["id"]]["gap_qty"], lines[c["id"]]["gap_qty"]) == ("-2.000", "1.000")
    assert (balance(owner, a["id"]), balance(owner, b["id"]), balance(owner, c["id"])) == ("8.000", "5.000", "4.000")
    # No edit and no second submit after submit
    assert staff.put(f"/counts/{cid}/lines", [{"variant_id": a["id"], "counted_qty": "1"}]).status_code == 409
    assert staff.post(f"/counts/{cid}/submit", {"lines": []}, idem=True).status_code == 409
    audits = owner.get("/alerts")  # owner endpoint still fine; audit checked below
    assert audits.status_code == 200
    from sqlalchemy import select
    from app.db import tx
    from app.tables import audit_events
    with tx() as conn:
        assert conn.execute(select(audit_events).where(audit_events.c.action == "count.submitted")).first()


def test_write_off_flow(owner, staff):
    v = variant(owner)
    purchase(owner, [(v["id"], 2, 30000)])
    purchase(owner, [(v["id"], 2, 50000)])
    store = loc(owner)
    w = staff.post("/write-offs", {"variant_id": v["id"], "location_id": store, "qty": "3", "reason": "damaged"})
    assert w.status_code == 201 and w.json()["status"] == "pending"
    assert balance(owner, v["id"]) == "4.000"                       # pending changes nothing
    assert staff.post(f"/write-offs/{w.json()['id']}/approve", {}).status_code == 403
    r = owner.post(f"/write-offs/{w.json()['id']}/approve", {})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert r.json()["cost_paise"] == 2 * 30000 + 50000             # FIFO cost
    assert balance(owner, v["id"]) == "1.000"
    assert owner.post(f"/write-offs/{w.json()['id']}/approve", {}).status_code == 409
    w2 = staff.post("/write-offs", {"variant_id": v["id"], "location_id": store, "qty": "1", "reason": "lost"}).json()
    assert owner.post(f"/write-offs/{w2['id']}/reject", {}).status_code == 422      # note required
    r = owner.post(f"/write-offs/{w2['id']}/reject", {"decision_note": "found it on the shelf"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert balance(owner, v["id"]) == "1.000"
    # Approval refused if stock fell below the requested quantity since the request
    w3 = staff.post("/write-offs", {"variant_id": v["id"], "location_id": store, "qty": "2", "reason": "lost"}).json()
    r = owner.post(f"/write-offs/{w3['id']}/approve", {})
    assert r.status_code == 409 and r.json()["error"]["code"] == "insufficient_stock"
    # Staff do not see the write-off cost
    lst = staff.get("/write-offs").json()["items"]
    assert lst and all("cost_paise" not in x for x in lst)


def test_damaged_mark_moves_stock_at_cost(owner, staff):
    v = variant(owner)
    purchase(owner, [(v["id"], 3, 25000)])
    r = staff.post("/stock/damaged", {"variant_id": v["id"], "location_id": loc(owner), "qty": "1", "reason": "torn"})
    assert r.status_code == 201
    assert balance(owner, v["id"]) == "2.000" and balance(owner, v["id"], "DAMAGED") == "1.000"
    assert staff.post("/stock/damaged", {"variant_id": v["id"], "location_id": loc(owner), "qty": "1",
                                         "reason": ""}).status_code == 422
    # Damaged stock is never sellable
    r = owner.post("/invoices", {"location_id": loc(owner, "DAMAGED"), "payment_type": "cash",
                                 "lines": [{"variant_id": v["id"], "qty": "1"}]}, idem=True)
    assert r.status_code == 422
