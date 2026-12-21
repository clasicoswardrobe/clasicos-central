"""Versioned GST rate rules (threshold rates) and the GSTIN as audited location data."""
from datetime import timedelta

from sqlalchemy import select

from app.core.fy import today_ist
from app.db import tx
from app.tables import audit_events
from tests.conftest import TEST_GSTIN
from tests.helpers import category, invoice, loc, product, purchase, variant

TODAY = today_ist()


def apparel_rule(api, basis="price_incl_gst", after_discount=True, start=None, **kw):
    body = {"category_id": category(api)["id"], "threshold_paise": 250000, "rate_below": "5", "rate_above": "18",
            "threshold_basis": basis, "threshold_after_discount": after_discount,
            "effective_from": (start or TODAY - timedelta(days=30)).isoformat(), **kw}
    r = api.post("/gst-rates", body)
    assert r.status_code == 201, r.text
    return r.json()


def _rate(api, price, qty=1):
    v = variant(api, price=price)
    purchase(api, [(v["id"], 5, 100)])
    inv = invoice(api, [(v["id"], qty, None)])
    return inv["lines"][0]


def test_threshold_on_price_including_gst(owner):
    rule = apparel_rule(owner)
    at = _rate(owner, 250000)       # exactly Rs 2,500: 'at or below' -> 5%
    above = _rate(owner, 260000)
    assert at["gst_rate"] == "5.00" and above["gst_rate"] == "18.00"
    assert at["gst_rate_rule_id"] == rule["id"] and above["rate_test_value_paise"] == 260000
    assert above["taxable_paise"] == round(260000 * 100 / 118)
    # The test is per piece, not per line
    two = _rate(owner, 200000, qty=2)
    assert two["gst_rate"] == "5.00"


def test_threshold_on_taxable_value(owner):
    apparel_rule(owner, basis="taxable_value")
    assert _rate(owner, 262400)["gst_rate"] == "5.00"     # 2,624 incl. 5% -> 2,499.05 before GST
    hi = _rate(owner, 262600)                             # -> 2,500.95 before GST
    assert hi["gst_rate"] == "18.00" and hi["rate_test_value_paise"] == 250095


def _discounted(owner):
    v = variant(owner, price=260000)
    purchase(owner, [(v["id"], 3, 100)])
    r = owner.post("/invoices", {"location_id": loc(owner), "payment_type": "cash", "lines": [
        {"variant_id": v["id"], "qty": "1", "line_discount_paise": 20000}]}, idem=True)
    assert r.status_code == 201, r.text
    return r.json()["lines"][0]


def test_discount_counts_when_rule_says_after_discount(owner):
    apparel_rule(owner, after_discount=True)
    ln = _discounted(owner)                               # 2,600 - 200 = 2,400 -> 5%
    assert ln["gst_rate"] == "5.00" and ln["rate_test_value_paise"] == 240000


def test_discount_ignored_when_rule_says_before_discount(owner):
    apparel_rule(owner, after_discount=False)
    assert _discounted(owner)["gst_rate"] == "18.00"


def test_hsn_prefix_beats_category_and_product_rate_is_the_fallback(owner):
    apparel_rule(owner)
    owner.post("/gst-rates", {"hsn_prefix": "6204", "rate_below": "12", "effective_from": "2026-01-01"})
    p = product(owner, hsn="62044390", variants=[{"price": 100000}])
    purchase(owner, [(p["variants"][0]["id"], 2, 100)])
    assert invoice(owner, [(p["variants"][0]["id"], 1, None)])["lines"][0]["gst_rate"] == "12.00"
    g = product(owner, cat="gadget", hsn="8518", rate="18.00", variants=[{"price": 100000}])["variants"][0]
    purchase(owner, [(g["id"], 2, 100)])
    ln = invoice(owner, [(g["id"], 1, None)])["lines"][0]
    assert ln["gst_rate"] == "18.00" and ln["gst_rate_rule_id"] is None


def test_new_version_applies_from_its_date_and_old_invoices_keep_their_rate(owner):
    old_rule = apparel_rule(owner, start=TODAY - timedelta(days=60))
    v = variant(owner, price=260000)
    purchase(owner, [(v["id"], 5, 100)])
    old = invoice(owner, [(v["id"], 1, None)])
    assert old["lines"][0]["gst_rate"] == "18.00"
    # Backdating over issued invoices is refused; starting today is fine
    assert owner.post("/gst-rates", {"category_id": category(owner)["id"], "rate_below": "12",
                                     "effective_from": (TODAY - timedelta(days=1)).isoformat()}).status_code == 409
    new_rule = owner.post("/gst-rates", {"category_id": category(owner)["id"], "threshold_paise": 300000,
                                         "rate_below": "5", "rate_above": "18", "threshold_basis": "price_incl_gst",
                                         "threshold_after_discount": True, "effective_from": TODAY.isoformat()}).json()
    new = invoice(owner, [(v["id"], 1, None)])
    assert new["lines"][0]["gst_rate"] == "5.00" and new["lines"][0]["gst_rate_rule_id"] == new_rule["id"]
    again = owner.get(f"/invoices/{old['id']}").json()["lines"][0]
    assert again["gst_rate"] == "18.00" and again["gst_rate_rule_id"] == old_rule["id"]
    # A return against the old invoice reverses GST at the old rate
    cn = owner.post(f"/invoices/{old['id']}/credit-notes", {"lines": [
        {"invoice_line_id": again["id"], "qty": "1", "resellable": True, "reason_code": "other"}]}, idem=True).json()
    assert cn["lines"][0]["gst_rate"] == "18.00" and cn["taxable_paise"] == again["taxable_paise"]
    # Used rules cannot be removed; the list as of a date shows the version in force
    assert owner.c.delete(f"/api/v1/gst-rates/{old_rule['id']}", headers=owner.h).status_code == 409
    as_of_old = owner.get("/gst-rates", params={"as_of": (TODAY - timedelta(days=1)).isoformat()}).json()["items"]
    assert [r["id"] for r in as_of_old] == [old_rule["id"]]
    assert [r["id"] for r in owner.get("/gst-rates", params={"as_of": TODAY.isoformat()}).json()["items"]] == \
        [new_rule["id"]]


def test_unused_rule_can_be_removed_and_rules_are_validated(owner, staff):
    r = apparel_rule(owner, start=TODAY + timedelta(days=10))
    assert owner.c.delete(f"/api/v1/gst-rates/{r['id']}", headers=owner.h).status_code == 200
    cat = category(owner)["id"]
    bad = [
        {"category_id": cat, "threshold_paise": 250000, "rate_below": "5", "rate_above": "18",
         "effective_from": "2027-01-01"},                                        # CA answers missing
        {"category_id": cat, "hsn_prefix": "62", "rate_below": "5", "effective_from": "2027-01-01"},  # two targets
        {"hsn_prefix": "620", "rate_below": "5", "effective_from": "2027-01-01"},                    # odd digits
    ]
    for b in bad:
        assert owner.post("/gst-rates", b).status_code == 422, b
    assert staff.post("/gst-rates", bad[0]).status_code == 403
    assert staff.get("/gst-rates").status_code == 200
    v = variant(owner, price=260000)
    apparel_rule(owner)
    pre = staff.get("/gst-rates/resolve", params={"variant_id": v["id"], "discount_per_unit_paise": 20000}).json()
    assert pre["gst_rate"] == "5.00" and pre["source"] == "category_rule"


# ---- GSTIN on the location

def test_gstin_is_location_data_audited_and_snapshotted(owner, staff):
    store = loc(owner)
    v = variant(owner)
    purchase(owner, [(v["id"], 5, 100)])
    first = invoice(owner, [(v["id"], 1, None)])
    assert first["seller_gstin"] == TEST_GSTIN
    assert owner.patch(f"/locations/{store}", {"gstin": "29ABCDE1234F1Z5"}).status_code == 422   # other state
    assert staff.patch(f"/locations/{store}", {"gstin": "32ZZZZZ9999Z1Z5"}).status_code == 403
    cert = owner.c.post(f"/api/v1/locations/{store}/gst-certificate", headers=owner.h,
                        files={"file": ("reg.pdf", b"%PDF-1.4 certificate", "application/pdf")})
    assert cert.status_code == 201 and cert.json()["gst_certificate_attachment_id"]
    r = owner.patch(f"/locations/{store}", {"gstin": "32ZZZZZ9999Z1Z5"})
    assert r.status_code == 200 and r.json()["gst_certificate_attachment_id"] is None   # re-upload for new number
    with tx() as conn:
        ev = conn.execute(select(audit_events).where(audit_events.c.action == "location.gstin_changed")).first()
    assert ev.details["gstin"] == {"from": TEST_GSTIN, "to": "32ZZZZZ9999Z1Z5"}
    second = invoice(owner, [(v["id"], 1, None)])
    assert second["seller_gstin"] == "32ZZZZZ9999Z1Z5"
    assert owner.get(f"/invoices/{first['id']}").json()["seller_gstin"] == TEST_GSTIN   # old invoice unchanged


def test_no_invoice_without_gstin(owner):
    godown = loc(owner, "GODOWN")
    owner.patch(f"/locations/{godown}", {"gstin": None})
    v = variant(owner)
    purchase(owner, [(v["id"], 2, 100)], location="GODOWN")
    r = owner.post("/invoices", {"location_id": godown, "payment_type": "cash",
                                 "lines": [{"variant_id": v["id"], "qty": "1"}]}, idem=True)
    assert r.status_code == 409 and "GSTIN" in r.json()["error"]["message"]
    assert owner.c.post(f"/api/v1/locations/{godown}/gst-certificate", headers=owner.h,
                        files={"file": ("reg.pdf", b"%PDF-1.4 x", "application/pdf")}).status_code == 409
