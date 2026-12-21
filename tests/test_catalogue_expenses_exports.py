"""Catalogue rules, purchases reversal, expenses, daily summary and CA exports."""
import csv
import io

from tests.helpers import balance, category, invoice, loc, product, purchase, supplier, variant


def test_category_patch_rules(owner):
    cat = category(owner)
    p = owner.post("/products", {"category_id": cat["id"], "name": "K1", "attributes": {"fabric": "cotton"}})
    assert p.status_code == 201
    defs = cat["field_definitions"]
    # Removing a used field is refused
    r = owner.patch(f"/categories/{cat['id']}", {"field_definitions": [d for d in defs if d["key"] != "fabric"]})
    assert r.status_code == 409
    # Changing a used field's type is refused
    changed = [{**d, "type": "number"} if d["key"] == "fabric" else d for d in defs]
    assert owner.patch(f"/categories/{cat['id']}", {"field_definitions": changed}).status_code == 409
    # Adding a required field once products exist is refused; optional is fine and bumps the version
    assert owner.patch(f"/categories/{cat['id']}", {"field_definitions": defs + [
        {"key": "work", "label": "Work", "type": "text", "required": True}]}).status_code == 409
    r = owner.patch(f"/categories/{cat['id']}", {"field_definitions": defs + [
        {"key": "work", "label": "Work", "type": "text"}]})
    assert r.status_code == 200 and r.json()["version"] == cat["version"] + 1
    # Relabel is allowed
    relabeled = [{**d, "label": "Fabric type"} if d["key"] == "fabric" else d for d in r.json()["field_definitions"]]
    assert owner.patch(f"/categories/{cat['id']}", {"field_definitions": relabeled}).status_code == 200


def test_attributes_validated_against_category(owner):
    cat = category(owner)
    assert owner.post("/products", {"category_id": cat["id"], "name": "K", "attributes": {"nope": 1}}).status_code == 422
    assert owner.post("/products", {"category_id": cat["id"], "name": "K",
                                    "attributes": {"length": "huge"}}).status_code == 422
    p = owner.post("/products", {"category_id": cat["id"], "name": "K", "hsn_code": "6204", "gst_rate": "5"}).json()
    assert owner.post(f"/products/{p['id']}/variants", {"sku": "A1", "attributes": {"size": "M"},
                                                        "selling_price_paise": 100}).status_code == 422
    ok = {"sku": "A1", "attributes": {"size": "M", "colour": "red", "sleeve_length": "full"}, "selling_price_paise": 100}
    assert owner.post(f"/products/{p['id']}/variants", ok).status_code == 201
    assert owner.post(f"/products/{p['id']}/variants", ok).status_code == 409             # SKU taken
    assert owner.post(f"/products/{p['id']}/variants", {**ok, "sku": "A2"}).status_code == 409  # same combo
    assert owner.patch(f"/products/{p['id']}", {"category_id": category(owner, "gadget")["id"]}).status_code == 409
    assert owner.post("/products", {"category_id": cat["id"], "name": "K", "hsn_code": "620"}).status_code == 422


def test_price_change_writes_history(owner):
    v = variant(owner, price=1000)
    owner.patch(f"/variants/{v['id']}", {"selling_price_paise": 1200})
    hist = owner.get(f"/variants/{v['id']}").json()["price_history"]
    assert [h["price_paise"] for h in hist] == [1200, 1000]


def test_purchase_reversal(owner):
    v = variant(owner)
    p = purchase(owner, [(v["id"], 3, 100)])
    r = owner.post(f"/purchases/{p['id']}/reverse", {"reason": "wrong bill"})
    assert r.status_code == 200 and r.json()["status"] == "reversed"
    assert balance(owner, v["id"]) == "0.000"
    assert owner.post(f"/purchases/{p['id']}/reverse", {"reason": "again"}).status_code == 409
    p2 = purchase(owner, [(v["id"], 3, 100)])
    invoice(owner, [(v["id"], 1, None)])
    r = owner.post(f"/purchases/{p2['id']}/reverse", {"reason": "wrong"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "insufficient_stock"


def test_duplicate_bill_refused(owner):
    v = variant(owner)
    s = supplier(owner)
    purchase(owner, [(v["id"], 1, 100)], sup=s, bill="B-1")
    r = owner.post("/purchases", {"supplier_id": s, "location_id": loc(owner), "bill_number": "B-1",
                                  "bill_date": "2026-12-01", "lines": [{"variant_id": v["id"], "qty": "1",
                                                                        "unit_price_paise": 1}]}, idem=True)
    assert r.status_code == 409


def test_fabric_quantities_in_metres(owner):
    cat = owner.post("/categories", {"code": "fabric", "name": "Fabric", "variant_axes": ["colour"],
                                     "qty_unit": "metre", "hsn_default": "5208", "gst_rate_default": "5"}).json()
    p = owner.post("/products", {"category_id": cat["id"], "name": "Cotton"}).json()
    v = owner.post(f"/products/{p['id']}/variants", {"sku": "FAB-1", "attributes": {"colour": "white"},
                                                     "selling_price_paise": 20000}).json()
    purchase(owner, [(v["id"], "10.500", 9000)])
    inv = invoice(owner, [(v["id"], "2.250", None)])
    assert inv["lines"][0]["qty"] == "2.250" and inv["total_paise"] == 45000
    assert balance(owner, v["id"]) == "8.250"
    # Pieces must be whole
    k = variant(owner)
    purchase(owner, [(k["id"], 2, 100)])
    r = owner.post("/invoices", {"location_id": loc(owner), "payment_type": "cash",
                                 "lines": [{"variant_id": k["id"], "qty": "1.5"}]}, idem=True)
    assert r.status_code == 422


def test_expenses(owner):
    c = owner.post("/expense-categories", {"name": "Rent", "scope": "store", "cost_kind": "shared"}).json()
    inc = owner.post("/expense-categories", {"name": "Scrap sale", "type": "income"}).json()
    ads = owner.post("/expense-categories", {"name": "Meta ads", "scope": "channel", "channel": "shopify",
                                             "is_marketing": True}).json()
    assert ads["is_marketing"] is True
    assert owner.post("/expenses", {"category_id": c["id"], "expense_date": "2026-12-01", "amount_paise": 100},
                      idem=True).status_code == 422          # store scope needs a location
    e = owner.post("/expenses", {"category_id": c["id"], "expense_date": "2025-01-05", "amount_paise": 2000000,
                                 "gst_paise": 360000, "location_id": loc(owner), "vendor_name": "Landlord"}, idem=True)
    assert e.status_code == 201 and e.json()["total_paise"] == 2360000
    owner.post("/expenses", {"category_id": inc["id"], "expense_date": "2026-12-02", "amount_paise": 500}, idem=True)
    eid = e.json()["id"]
    # Old expense: amount change needs a reason
    assert owner.patch(f"/expenses/{eid}", {"amount_paise": 1}).status_code == 409
    r = owner.patch(f"/expenses/{eid}", {"amount_paise": 1900000, "reason": "bill corrected"})
    assert r.status_code == 200 and r.json()["total_paise"] == 2260000
    up = owner.c.post(f"/api/v1/expenses/{eid}/attachments", headers=owner.h,
                      files={"file": ("bill.pdf", b"%PDF-1.4 test bill", "application/pdf")})
    assert up.status_code == 201, up.text
    bad = owner.c.post(f"/api/v1/expenses/{eid}/attachments", headers=owner.h,
                       files={"file": ("x.exe", b"MZ\x90\x00", "application/octet-stream")})
    assert bad.status_code == 422
    got = owner.get(f"/attachments/{up.json()['id']}")
    assert got.content == b"%PDF-1.4 test bill"
    assert len(owner.get("/expenses").json()["items"]) == 2


def test_daily_summary_and_exports(owner, staff):
    a = variant(owner)
    g = product(owner, cat="gadget", hsn="8518", rate="18.00")["variants"][0]
    purchase(owner, [(a["id"], 10, 100), (g["id"], 10, 100)])
    i1 = invoice(staff, [(a["id"], 2, None), (g["id"], 1, None)])
    i2 = invoice(staff, [(a["id"], 1, None)])
    owner.post(f"/invoices/{i2['id']}/cancel", {"reason": "mistake"})
    s = staff.get("/me/daily-summary").json()
    assert s["items_sent"] == "3.000" and s["invoices_created"] == 1
    assert s["total_items_by_category"] == {"kurti": "2.000", "gadget": "1.000"}
    owner.post(f"/invoices/{i1['id']}/credit-notes", {"lines": [{"invoice_line_id": i1["lines"][0]["id"], "qty": "1",
                                                                 "resellable": True, "reason_code": "size_issue"}]},
               idem=True)
    fy = i1["financial_year"]
    rows = list(csv.DictReader(io.StringIO(owner.get("/exports/invoices", params={"fy": fy}).text)))
    assert [r["invoice_number"] for r in rows] == [i1["invoice_number"], i2["invoice_number"]]
    assert rows[1]["status"] == "cancelled" and rows[0]["place_of_supply"] == "32"
    assert float(rows[0]["total"]) * 100 == i1["total_paise"]
    cns = list(csv.DictReader(io.StringIO(owner.get("/exports/credit-notes", params={"fy": fy}).text)))
    assert len(cns) == 1 and cns[0]["invoice_number"] == i1["invoice_number"]
    assert owner.get("/exports/invoices", params={"fy": "2026"}).status_code == 422
