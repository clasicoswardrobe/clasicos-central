"""12.1 item 11 (alerts)."""
from tests.helpers import invoice, loc, purchase, variant


def _alerts(api, **params):
    return api.get("/alerts", params={"status": "open", **params}).json()["items"]


def test_new_order_alert(owner):
    v = variant(owner)
    purchase(owner, [(v["id"], 3, 100)])
    inv = invoice(owner, [(v["id"], 1, None)])
    a = _alerts(owner, type="new_order")
    assert len(a) == 1 and a[0]["payload"]["invoice_number"] == inv["invoice_number"]
    assert a[0]["payload"]["value_paise"] == inv["total_paise"]
    r = owner.post(f"/alerts/{a[0]['id']}/seen")
    assert r.status_code == 200 and r.json()["status"] == "seen"
    assert _alerts(owner, type="new_order") == []


def test_low_and_out_of_stock_raised_once_and_cleared(owner):
    v = variant(owner, min="3")
    purchase(owner, [(v["id"], 5, 100)])
    assert _alerts(owner, type="low_stock") == []
    invoice(owner, [(v["id"], 3, None)])      # 2 left < 3
    invoice(owner, [(v["id"], 1, None)])      # 1 left: same alert updated, not a second one
    low = _alerts(owner, type="low_stock")
    assert len(low) == 1 and low[0]["payload"]["qty_on_hand"] == "1.000"
    invoice(owner, [(v["id"], 1, None)])      # 0 left
    out = _alerts(owner, type="out_of_stock")
    assert len(out) == 1
    purchase(owner, [(v["id"], 5, 100)])      # restock to 5 >= 3
    assert _alerts(owner, type="out_of_stock") == [] and _alerts(owner, type="low_stock") == []
    cleared = owner.get("/alerts", params={"status": "cleared"}).json()["items"]
    assert {a["alert_type"] for a in cleared} >= {"low_stock", "out_of_stock"}


def test_seen_stock_alert_is_not_raised_again_until_recovery(owner):
    v = variant(owner, min="5")
    purchase(owner, [(v["id"], 4, 100)])
    low = _alerts(owner, type="low_stock")
    assert len(low) == 1
    owner.post(f"/alerts/{low[0]['id']}/seen")
    invoice(owner, [(v["id"], 1, None)])
    assert _alerts(owner, type="low_stock") == []


def test_no_low_stock_alert_without_minimum(owner):
    v = variant(owner)
    purchase(owner, [(v["id"], 2, 100)])
    invoice(owner, [(v["id"], 1, None)])
    assert _alerts(owner, type="low_stock") == []


def test_staff_cannot_read_alerts(staff):
    assert staff.get("/alerts").status_code == 403
