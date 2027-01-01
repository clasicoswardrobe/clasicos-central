"""Phase 2 API additions (phase-2-api-spec.md section 4) and the Phase 1a fixes they rely on."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.db import tx
from app.tables import invoices, number_series, stock_movements
from tests.conftest import PASSWORD
from tests.helpers import invoice, loc, product, purchase, variant
from tests.test_gst_rates_gstin import apparel_rule


def _body(api, v, qty="1", **extra):
    return {"location_id": loc(api), "payment_type": "cash", "lines": [{"variant_id": v, "qty": qty, **extra}]}


# ---------------------------------------------------------------- invoice preview

def test_preview_matches_saved_invoice_and_writes_nothing(owner):
    apparel_rule(owner)
    a, b = variant(owner, price=260000), variant(owner, price=105000)
    purchase(owner, [(a["id"], 3, 100), (b["id"], 3, 100)])
    body = {"location_id": loc(owner), "payment_type": "cod", "place_of_supply_state": "29", "discount_paise": 3333,
            "lines": [{"variant_id": a["id"], "qty": "1", "line_discount_paise": 20000},
                      {"variant_id": b["id"], "qty": "2"}]}
    with tx() as conn:
        before = (conn.execute(select(func.count()).select_from(stock_movements)).scalar(),
                  conn.execute(select(func.sum(number_series.c.next_value))).scalar())
    pv = owner.post("/invoices/preview", body)
    assert pv.status_code == 200, pv.text
    p = pv.json()
    with tx() as conn:
        after = (conn.execute(select(func.count()).select_from(stock_movements)).scalar(),
                 conn.execute(select(func.sum(number_series.c.next_value))).scalar())
    assert before == after, "preview must not move stock or take a number"
    assert p["tax_type"] == "inter_state" and p["can_save"] is True
    saved = owner.post("/invoices", body, idem=True).json()
    for k in ("subtotal_paise", "discount_paise", "taxable_paise", "cgst_paise", "sgst_paise", "igst_paise",
              "total_paise"):
        assert p[k] == saved[k], k
    for pl, sl in zip(p["lines"], saved["lines"]):
        assert (pl["gst_rate"], pl["taxable_paise"], pl["igst_paise"]) == (sl["gst_rate"], sl["taxable_paise"],
                                                                            sl["igst_paise"])


def test_preview_warns_on_slab_change_and_short_stock(owner):
    apparel_rule(owner)
    v = variant(owner, price=260000)  # 18% at its list price
    purchase(owner, [(v["id"], 1, 100)])
    p = owner.post("/invoices/preview", _body(owner, v["id"], qty="2", line_discount_paise=40000)).json()
    codes = {w["code"] for w in p["warnings"]}
    # Rs 2,600 less Rs 200 per piece is Rs 2,400: under the threshold, so 5% instead of 18%
    assert codes == {"gst_rate_slab_changed", "stock_short"}
    assert p["lines"][0]["gst_rate"] == "5.00" and p["lines"][0]["slab"] == "below"
    short = next(w for w in p["warnings"] if w["code"] == "stock_short")["details"][0]
    assert (short["requested"], short["available"]) == ("2.000", "1.000")
    assert p["can_save"] is False


def test_preview_reports_missing_hsn_as_a_warning(owner):
    from tests.helpers import category  # the variant() helper always sets an HSN
    prod = owner.post("/products", {"category_id": category(owner)["id"], "name": "No HSN"}).json()
    v = owner.post(f"/products/{prod['id']}/variants", {"sku": "NOHSN-1", "selling_price_paise": 50000,
                   "attributes": {"size": "M", "colour": "red", "sleeve_length": "3/4"}}).json()
    purchase(owner, [(v["id"], 1, 100)])
    p = owner.post("/invoices/preview", _body(owner, v["id"])).json()
    assert [w["code"] for w in p["warnings"]] == ["missing_hsn_code"] and p["can_save"] is False


# ---------------------------------------------------------------- staff pricing

def test_staff_cannot_discount_or_change_price(owner, staff):
    v = variant(owner, price=105000)
    purchase(owner, [(v["id"], 5, 100)])
    for extra, line in (({"discount_paise": 100}, {}), ({}, {"line_discount_paise": 100}),
                        ({}, {"unit_price_paise": 99000}), ({}, {"unit_price_paise": 0, "gift_reason": "friend"})):
        body = {**_body(owner, v["id"], **line), **extra}
        for path, idem in (("/invoices", True), ("/invoices/preview", False)):
            r = staff.post(path, body, idem=idem)
            assert r.status_code == 403, (path, extra, line, r.text)
    # The list price sent explicitly is fine
    assert staff.post("/invoices", _body(owner, v["id"], unit_price_paise=105000), idem=True).status_code == 201
    assert owner.post("/invoices", _body(owner, v["id"], line_discount_paise=100), idem=True).status_code == 201


# ---------------------------------------------------------------- lookup, search, home

def test_variant_lookup(owner, staff):
    v = variant(owner, price=105000, sku="LOOK-Me-1")
    purchase(owner, [(v["id"], 4, 100)])
    r = staff.get("/variants/lookup", params={"code": " look-me-1 ", "location_id": loc(owner)})
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["sku"], j["available_qty"], j["gst_rate"], j["hsn_code"]) == ("LOOK-Me-1", "4.000", "5.00", "6204")
    assert staff.get("/variants/lookup", params={"code": "NOPE", "location_id": loc(owner)}).status_code == 404
    owner.post(f"/products/{v['product_id']}/archive")
    assert staff.get("/variants/lookup", params={"code": "LOOK-Me-1", "location_id": loc(owner)}).status_code == 409


def test_search_masks_phones_and_scopes_invoices(owner, staff, staff2):
    v = variant(owner, price=105000, sku="SRCH-1")
    purchase(owner, [(v["id"], 5, 100)])
    cust = staff2.post("/customers", {"name": "Searchable Meera", "phone": "9876543210"}).json()
    mine = invoice(staff, [(v["id"], 1, None)])
    theirs = invoice(staff2, [(v["id"], 1, None)])
    r = staff.get("/search", params={"q": "INV", "types": "invoices", "limit": 20}).json()
    ids = {i["id"] for i in r["invoices"]}
    assert mine["id"] in ids and theirs["id"] not in ids
    r = staff.get("/search", params={"q": "9876543210", "types": "customers"}).json()
    c = r["customers"][0]
    assert c["id"] == cust["id"] and c["phone_masked"] == "+91 ••••• •3210" and "phone" not in c
    r = staff.get("/search", params={"q": "srch", "location_id": loc(owner)}).json()
    assert r["variants"][0]["qty_on_hand"] == "3.000"
    assert staff.get("/search", params={"q": "s"}).status_code == 422
    assert staff.get("/search", params={"q": "ab", "types": "secrets"}).status_code == 422


def test_customer_contact_shown_only_to_owner_and_creator(owner, staff, staff2):
    c = staff2.post("/customers", {"name": "Asha", "phone": "9876543210", "email": "a@example.com"}).json()
    assert c["phone"] == "+919876543210"                      # creator, on create
    assert staff2.get(f"/customers/{c['id']}").json()["phone"] == "+919876543210"
    assert owner.get(f"/customers/{c['id']}").json()["email"] == "a@example.com"
    other = staff.get(f"/customers/{c['id']}").json()
    assert "phone" not in other and "email" not in other and other["contact_masked"] is True
    listed = owner.get("/customers").json()["items"][0]       # lists are masked for everyone
    assert "phone" not in listed and listed["phone_masked"].endswith("3210")


def test_home_for_owner_and_staff(owner, staff, staff2):
    v = variant(owner, price=105000)
    purchase(owner, [(v["id"], 5, 100)])
    invoice(staff, [(v["id"], 2, None)])
    invoice(staff2, [(v["id"], 1, None)])
    invoice(owner, [(v["id"], 1, None)], payment_type="cod", place_of_supply_state="32")
    o = owner.get("/home")
    assert o.headers["cache-control"] == "private, max-age=30"
    o = o.json()
    assert o["today"]["invoices_created"] == 3 and o["today"]["items_sent"] == "4.000"
    assert o["today"]["sales_paise"] == 4 * 105000
    assert o["owner_only"]["cod_pending_count"] == 1 and o["owner_only"]["cod_pending_paise"] == 105000
    assert o["owner_only"]["open_alerts"] >= 3  # new_order alerts
    oo = o["owner_only"]
    assert len(oo["sales_by_hour"]) == 24 and sum(h["sales_paise"] for h in oo["sales_by_hour"]) == 4 * 105000
    assert len(oo["sales_by_day"]) == 30 and oo["sales_by_day"][-1] == {"date": o["today"]["date"], "sales_paise": 4 * 105000}
    assert oo["yesterday_sales_paise"] == 0 and oo["expenses_today_count"] == 0 and oo["expenses_today_paise"] == 0
    assert oo["store_sales_paise"] + oo["online_sales_paise"] == 4 * 105000
    assert oo["expense_categories_today"] == [] and oo["daily_expense_budget_paise"] == 1_000_000
    cod = oo["cod_orders"]
    assert len(cod) == 1 and cod[0]["due_paise"] == 105000 and cod[0]["dispatched_at"] is None and "invoice_number" in cod[0]
    top = oo["top_items_today"]
    assert top[0]["variant_id"] == v["id"] and top[0]["qty"] == "4.000" and top[0]["sales_paise"] == 4 * 105000
    s = staff.get("/home").json()
    assert s == {"today": {"date": o["today"]["date"], "invoices_created": 1, "items_sent": "2.000"}}


# ---------------------------------------------------------------- counts, alerts, lists

def test_next_lines_in_sku_order(owner, staff):
    vs = [variant(owner, sku=f"CNT-{i}") for i in (3, 1, 2)]
    purchase(owner, [(v["id"], 2, 100) for v in vs])
    c = staff.post("/counts", {"location_id": loc(owner), "period": "2026-10"}).json()
    staff.put(f"/counts/{c['id']}/lines", [{"variant_id": vs[1]["id"], "counted_qty": "2"}])
    p1 = staff.get(f"/counts/{c['id']}/next-lines", params={"limit": 2}).json()
    assert [i["sku"] for i in p1["items"]] == ["CNT-1", "CNT-2"] and p1["items"][0]["counted_qty"] == "2.000"
    assert (p1["total"], p1["counted"]) == (3, 1)
    p2 = staff.get(f"/counts/{c['id']}/next-lines", params={"limit": 2, "after": p1["next_after"]}).json()
    assert [i["sku"] for i in p2["items"]] == ["CNT-3"] and p2["next_after"] is None
    o = owner.get(f"/counts/{c['id']}/next-lines", params={"include_system_qty": "true"}).json()
    assert o["items"][0]["system_qty"] == "2.000"
    assert "system_qty" not in owner.get(f"/counts/{c['id']}/next-lines").json()["items"][0]


def test_alerts_since(owner):
    v = variant(owner, price=105000)
    purchase(owner, [(v["id"], 5, 100)])
    first = owner.get("/alerts").json()
    since = first["server_time"]
    assert datetime.fromisoformat(since) <= datetime.now(timezone.utc) + timedelta(seconds=5)
    assert owner.get("/alerts", params={"since": since}).json()["items"] == []
    inv = invoice(owner, [(v["id"], 1, None)])
    new = owner.get("/alerts", params={"since": since}).json()["items"]
    assert [a["payload"]["invoice_id"] for a in new] == [inv["id"]]
    owner.post(f"/alerts/{new[0]['id']}/seen")
    seen = owner.get("/alerts", params={"since": since}).json()["items"]
    assert seen[0]["status"] == "seen"  # the poll sees it leave the open list


def test_list_total_estimate_and_filters(owner):
    v = variant(owner, price=105000, sku="EST-1")
    purchase(owner, [(v["id"], 5, 100)])
    for _ in range(3):
        invoice(owner, [(v["id"], 1, None)])
    r = owner.get("/invoices", params={"limit": 2}).json()
    assert (r["total_estimate"], r["total_is_capped"], len(r["items"])) == (3, False, 2)
    assert "total_estimate" not in owner.get("/invoices", params={"cursor": r["next_cursor"]}).json()
    assert owner.get("/stock", params={"q": "est-"}).json()["total_estimate"] == 1
    assert owner.get("/invoices", params={"q": "INV-"}).json()["total_estimate"] == 3
    assert owner.get("/locations").json()["total_estimate"] == 3


def test_field_paths_use_brackets(owner):
    r = owner.post("/invoices/preview", {"location_id": loc(owner), "payment_type": "cash",
                                         "lines": [{"qty": "1"}]})
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"] == "lines[0].variant_id"


# ---------------------------------------------------------------- cookie sign-in, draft key, server time

def test_cookie_sign_in_csrf_and_draft_key():
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app, base_url="https://testserver")  # the cookie is Secure
    r = client.post("/api/v1/auth/login", json={"username": "staff1", "password": PASSWORD})
    cookie = r.headers["set-cookie"]
    assert "cc_session=" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie and "Secure" in cookie
    me = client.get("/api/v1/me")  # no Authorization header: the cookie signs in
    assert me.status_code == 200 and len(me.headers["x-server-time"]) >= 20
    key = me.json()["draft_key"]
    assert client.get("/api/v1/me").json()["draft_key"] == key
    # A write with the cookie needs the CSRF header
    assert client.post("/api/v1/customers", json={"name": "X", "phone": "9876543211"}).status_code == 403
    assert client.post("/api/v1/customers", json={"name": "X", "phone": "9876543211"},
                       headers={"X-CSRF": "1"}).status_code == 201
    out = client.post("/api/v1/auth/logout", headers={"X-CSRF": "1"})
    assert out.status_code == 200 and 'cc_session=""' in out.headers["set-cookie"]
    assert client.get("/api/v1/me").status_code == 401
    # Signing in again gives a new draft key: drafts from the old session can no longer be read
    client.post("/api/v1/auth/login", json={"username": "staff1", "password": PASSWORD})
    assert client.get("/api/v1/me").json()["draft_key"] != key


def test_client_events_take_no_personal_fields(staff):
    ok = staff.post("/client-events", {"events": [{"type": "error", "route": "/invoices/:id", "code": "conflict"}]})
    assert ok.status_code == 204
    bad = staff.post("/client-events", {"events": [{"type": "error", "route": "/invoices", "phone": "9876543210"}]})
    assert bad.status_code == 422
    assert staff.post("/client-events", {"events": [{"type": "page_view", "route": "/x?phone=1"}]}).status_code == 422


def test_write_off_detail_shows_loss_before_approval(owner, staff, staff2):
    v = variant(owner, price=105000)
    purchase(owner, [(v["id"], 1, 30000)])
    purchase(owner, [(v["id"], 2, 50000)])
    w = staff.post("/write-offs", {"variant_id": v["id"], "location_id": loc(owner), "qty": "2",
                                   "reason": "lost"}).json()
    d = owner.get(f"/write-offs/{w['id']}").json()
    assert d["estimated_cost_paise"] == 30000 + 50000 and d["sku"] == v["sku"]  # oldest batch first
    assert owner.post(f"/write-offs/{w['id']}/approve", {}).json()["cost_paise"] == d["estimated_cost_paise"]
    assert "estimated_cost_paise" not in staff.get(f"/write-offs/{w['id']}").json()
    assert staff2.get(f"/write-offs/{w['id']}").status_code == 404  # not their request


def test_credit_note_preview_matches_and_writes_nothing(owner):
    v = variant(owner, price=105000)
    purchase(owner, [(v["id"], 3, 100)])
    inv = invoice(owner, [(v["id"], 3, None)], discount_paise=1001)
    body = {"lines": [{"invoice_line_id": inv["lines"][0]["id"], "qty": "2", "resellable": True,
                       "reason_code": "size_issue"}]}
    with tx() as conn:
        before = (conn.execute(select(func.count()).select_from(stock_movements)).scalar(),
                  conn.execute(select(func.sum(number_series.c.next_value))).scalar())
    pv = owner.post(f"/invoices/{inv['id']}/credit-notes/preview", body)
    assert pv.status_code == 200, pv.text
    with tx() as conn:
        after = (conn.execute(select(func.count()).select_from(stock_movements)).scalar(),
                 conn.execute(select(func.sum(number_series.c.next_value))).scalar())
    assert before == after and pv.json()["credit_note_number"] is None
    cn = owner.post(f"/invoices/{inv['id']}/credit-notes", body, idem=True).json()
    assert pv.json()["total_paise"] == cn["total_paise"] and pv.json()["taxable_paise"] == cn["taxable_paise"]


def test_products_list_counts_variants_and_variant_detail_has_unit(owner, staff):
    p = product(owner, name="Counted kurti", variants=[{"price": 100, "sku": "CNT-1"}, {"price": 100, "sku": "CNT-2"}])
    v = p["variants"][0]
    items = staff.get("/products", params={"q": "Counted"}).json()["items"]
    assert [p["variant_count"] for p in items] == [2]
    assert staff.get(f"/variants/{v['id']}").json()["qty_unit"] == "piece"


def test_customer_directory_figures_segments_and_summary(owner, staff):
    v = variant(owner, price=50000)
    purchase(owner, [(v["id"], 10, 100)])
    buyer = owner.post("/customers", {"name": "Buyer", "phone": "9000000001", "state_code": "33",
                                      "marketing_consent": "yes"}).json()
    owner.post("/customers", {"name": "Browser", "phone": "9000000002", "state_code": "32"})
    invoice(staff, [(v["id"], 2, None)], customer_id=buyer["id"])
    gone = invoice(owner, [(v["id"], 1, None)], customer_id=buyer["id"])
    assert owner.post(f"/invoices/{gone['id']}/cancel", {"reason": "test"}).status_code == 200

    rows = {c["name"]: c for c in owner.get("/customers").json()["items"]}
    assert rows["Buyer"]["orders_count"] == 1 and rows["Buyer"]["total_spent_paise"] == 100000  # cancelled left out
    assert rows["Buyer"]["last_purchase_at"] is not None
    assert rows["Browser"]["orders_count"] == 0 and rows["Browser"]["last_purchase_at"] is None

    names = lambda **p: [c["name"] for c in owner.get("/customers", params=p).json()["items"]]  # noqa: E731
    assert names(segment="active") == ["Buyer"]
    assert names(segment="opted_in") == ["Buyer"]
    assert sorted(names(segment="new")) == ["Browser", "Buyer"]
    assert names(state_code="32") == ["Browser"]

    summary = owner.get("/customers/summary").json()
    assert summary["total"] == 2 and summary["active"] == 1 and summary["new"] == 2 and summary["opted_in"] == 1
    assert summary["avg_spent_paise"] == 100000

    staff_row = staff.get("/customers").json()["items"][0]
    assert "total_spent_paise" not in staff_row and "orders_count" in staff_row
    assert "avg_spent_paise" not in staff.get("/customers/summary").json()


def test_vip_tier_follows_net_spend(owner, staff):
    v = variant(owner, price=600000)  # ₹6,000 each; VIP from ₹10,000
    purchase(owner, [(v["id"], 5, 100)])
    c = owner.post("/customers", {"name": "Big", "phone": "9000000011"}).json()
    invoice(owner, [(v["id"], 1, None)], customer_id=c["id"])
    assert owner.get(f"/customers/{c['id']}").json()["tier"] == "regular"
    assert owner.get("/customers", params={"segment": "vip"}).json()["items"] == []
    invoice(owner, [(v["id"], 1, None)], customer_id=c["id"])
    assert owner.get(f"/customers/{c['id']}").json()["tier"] == "vip"
    assert [r["name"] for r in owner.get("/customers", params={"segment": "vip"}).json()["items"]] == ["Big"]
    s = staff.get("/customers/summary").json()
    assert s["vip"] == 1 and "vip_spend_paise" in s  # staff see who is VIP, not what they spent
    row = staff.get("/customers").json()["items"][0]
    assert row["tier"] == "vip" and "total_spent_paise" not in row



def test_purchase_list_details_and_summary(owner, staff):
    a = variant(owner, price=10000)
    b = variant(owner, price=20000)
    p1 = purchase(owner, [(a["id"], 4, 1000), (b["id"], 2, 3000)])
    p2 = purchase(owner, [(a["id"], 1, 1000)])
    assert owner.post(f"/purchases/{p2['id']}/reverse", {"reason": "wrong bill"}).status_code == 200
    rows = {r["id"]: r for r in owner.get("/purchases").json()["items"]}
    assert rows[p1["id"]]["lines_count"] == 2 and rows[p1["id"]]["items_qty"] == "6.000"
    assert rows[p1["id"]]["location_code"] == "STORE-1" and rows[p1["id"]]["categories"]
    assert [r["id"] for r in owner.get("/purchases", params={"status": "reversed"}).json()["items"]] == [p2["id"]]
    s = owner.get("/purchases/summary").json()
    assert s["bills"] == 1 and s["reversed"] == 1 and s["items_qty"] == "6.000"
    assert s["total_paise"] == p1["total_paise"] and s["top_supplier"]["bills"] == 1
    st = staff.get("/purchases/summary").json()
    assert st["bills"] == 1 and "total_paise" not in st and "total_paise" not in st["top_supplier"]



def _pbody(owner, v, bill, **extra):
    from tests.helpers import loc, supplier
    return {"supplier_id": supplier(owner), "location_id": loc(owner, "STORE-1"), "bill_number": bill,
            "bill_date": "2026-12-01", "lines": [{"variant_id": v["id"], "qty": "2", "unit_price_paise": 5000, "gst_rate": "5"}],
            **extra}


def test_purchase_payment_states_and_mark_paid(owner, staff):
    v = variant(owner, price=10000)
    paid = owner.post("/purchases", _pbody(owner, v, "P-1", payment_mode="upi"), idem=True).json()
    assert paid["payment_status"] == "paid" and paid["payment_mode"] == "upi" and paid["paid_on"] == "2026-12-01"
    owed = owner.post("/purchases", _pbody(owner, v, "P-2", payment_status="unpaid", due_date="2026-12-10"), idem=True).json()
    assert owed["payment_status"] == "unpaid" and owed["due_date"] == "2026-12-10" and owed["payment_mode"] is None
    bad = owner.post("/purchases", _pbody(owner, v, "P-3", payment_status="unpaid", payment_mode="cash"), idem=True)
    assert bad.status_code == 422
    early = owner.post("/purchases", _pbody(owner, v, "P-4", payment_status="unpaid", due_date="2026-11-01"), idem=True)
    assert early.status_code == 422 and early.json()["error"]["details"][0]["field"] == "due_date"

    assert [r["bill_number"] for r in owner.get("/purchases", params={"payment": "unpaid"}).json()["items"]] == ["P-2"]
    assert [r["bill_number"] for r in owner.get("/purchases", params={"payment": "overdue"}).json()["items"]] == ["P-2"]
    s = owner.get("/purchases/summary").json()
    assert s["unpaid_count"] == 1 and s["unpaid_paise"] == owed["total_paise"] and s["overdue_count"] == 1
    assert "unpaid_paise" not in staff.get("/purchases/summary").json()

    assert staff.post("/purchases/payments", {"purchase_ids": [owed["id"]], "payment_mode": "cash"}).status_code == 403
    again = owner.post("/purchases/payments", {"purchase_ids": [owed["id"], paid["id"]], "payment_mode": "bank_transfer"})
    assert again.status_code == 409 and again.json()["error"]["details"]["bill_numbers"] == ["P-1"]
    ok = owner.post("/purchases/payments", {"purchase_ids": [owed["id"]], "payment_mode": "bank_transfer", "paid_on": "2026-12-05"})
    assert ok.status_code == 200 and ok.json()["paid"] == 1
    now = owner.get(f"/purchases/{owed['id']}").json()
    assert now["payment_status"] == "paid" and now["payment_mode"] == "bank_transfer" and now["paid_on"] == "2026-12-05"
    assert owner.get("/purchases/summary").json()["unpaid_count"] == 0


def test_purchase_bill_upload_and_export(owner, staff):
    v = variant(owner, price=10000)
    p1 = owner.post("/purchases", _pbody(owner, v, "E-1", payment_mode="cash"), idem=True).json()
    p2 = owner.post("/purchases", _pbody(owner, v, "E-2", payment_status="unpaid"), idem=True).json()
    up = owner.c.post(f"/api/v1/purchases/{p1['id']}/bill", headers=owner.h,
                      files={"file": ("bill.pdf", b"%PDF-1.4 supplier bill", "application/pdf")})
    assert up.status_code == 201
    row = next(r for r in owner.get("/purchases").json()["items"] if r["id"] == p1["id"])
    assert row["bill_attachment_id"] == up.json()["id"] and row["bill_file_name"] == "bill.pdf"
    assert owner.get(f"/attachments/{row['bill_attachment_id']}").content == b"%PDF-1.4 supplier bill"
    assert staff.get(f"/attachments/{row['bill_attachment_id']}").status_code == 403

    csv_all = owner.get("/exports/purchases")
    assert csv_all.status_code == 200 and csv_all.headers["content-type"].startswith("text/csv")
    lines = csv_all.text.strip().splitlines()
    assert lines[0].startswith("Bill date,Bill number,Supplier") and len(lines) == 3
    assert "E-1" in lines[1] and "Cash" not in lines[0] and ",Paid,cash," in lines[1] and lines[1].endswith(",Yes")
    picked = owner.get("/exports/purchases", params={"ids": [p2["id"]]}).text.strip().splitlines()
    assert len(picked) == 2 and "E-2" in picked[1] and ",Unpaid," in picked[1]
    assert staff.get("/exports/purchases").status_code == 403


def test_purchase_drafts_on_the_server(owner, staff):
    v = variant(owner, price=10000)
    body = _pbody(owner, v, "D-1", payment_mode="cash")
    d = owner.post("/purchase-drafts", {"supplier_id": body["supplier_id"], "bill_number": "D-1",
                                        "total_paise": 10500, "lines_count": 1, "data": {"form": body}})
    assert d.status_code == 201 and d.json()["supplier_name"]
    did = d.json()["id"]
    assert owner.put(f"/purchase-drafts/{did}", {"bill_number": "D-1", "lines_count": 2, "data": {"form": body}}).json()["lines_count"] == 2
    listed = owner.get("/purchase-drafts").json()["items"]
    assert [x["id"] for x in listed] == [did] and "data" not in listed[0]
    assert owner.get(f"/purchase-drafts/{did}").json()["data"]["form"]["bill_number"] == "D-1"
    assert staff.get("/purchase-drafts").status_code == 403
    # Recording the purchase from the draft removes the draft
    assert owner.post("/purchases", {**body, "draft_id": did}, idem=True).status_code == 201
    assert owner.get("/purchase-drafts").json()["items"] == []
    assert owner.c.delete(f"/api/v1/purchase-drafts/{did}", headers=owner.h).status_code == 204



def test_stock_levels_summary_export_and_reorder(owner, staff):
    from tests.helpers import loc
    store = loc(owner, "STORE-1")
    low = variant(owner, price=10000)
    ok = variant(owner, price=10000)
    gone = variant(owner, price=10000)
    for x in (low, ok, gone):
        assert owner.patch(f"/variants/{x['id']}", {"minimum_level": "3"}).status_code == 200
    p = purchase(owner, [(low["id"], 2, 1000), (ok["id"], 5, 2000), (gone["id"], 1, 3000)])
    invoice(owner, [(gone["id"], 1, None)])

    def skus(**params):
        return sorted(r["sku"] for r in owner.get("/stock", params={"location_id": store, **params}).json()["items"])
    assert skus(level="low") == [low["sku"]]
    assert skus(level="out") == [gone["sku"]]
    assert skus(level="in") == [ok["sku"]]
    row = owner.get("/stock", params={"location_id": store, "variant_id": ok["id"]}).json()["items"][0]
    assert row["category_name"] and "image_attachment_id" in row

    s = owner.get("/stock/summary", params={"location_id": store}).json()
    assert (s["skus"], s["low"], s["out"], s["in"]) == (3, 1, 1, 1)
    assert s["units"] == "7.000" and s["stock_value_paise"] == 2 * 1000 + 5 * 2000
    assert s["movements_today"] >= 4
    assert "stock_value_paise" not in staff.get("/stock/summary", params={"location_id": store}).json()

    csv = owner.get("/exports/stock", params={"location_id": store, "variant_ids": [low["id"]]})
    lines = csv.text.strip().splitlines()
    assert lines[0].startswith("SKU,Product,Category") and len(lines) == 2 and ",Low," in lines[1]
    assert staff.get("/exports/stock").status_code == 403

    r = owner.get("/purchases/reorder-lines", params={"variant_ids": [low["id"], gone["id"]], "location_id": store}).json()["items"]
    assert [x["variant_id"] for x in r] == [low["id"], gone["id"]]
    assert r[0]["suggested_qty"] == "4.000" and r[1]["suggested_qty"] == "6.000"  # twice the minimum, less what's left
    assert r[0]["last_unit_price_paise"] == 1000 and r[0]["last_supplier_id"] == p["supplier_id"]
    assert staff.get("/purchases/reorder-lines", params={"variant_ids": [low["id"]]}).status_code == 403
    # Product photos are open to staff; other attachments are not
    assert staff.get(f"/images/{p['id']}").status_code == 404


def test_product_list_summary_bulk_and_export(owner, staff):
    import uuid
    from tests.helpers import product
    code = f"ZX{uuid.uuid4().hex[:5].upper()}"
    p = product(owner, name=f"Catalogue test {code}", variants=[
        {"price": 50000, "sku": f"{code}-RED-XL", "attributes": {"size": "xl", "colour": "red", "sleeve_length": "full"}},
        {"price": 70000, "sku": f"{code}-RED-S", "attributes": {"size": "s", "colour": "red", "sleeve_length": "full"}},
        {"price": 60000, "sku": f"{code}-BLUE-M", "attributes": {"size": "m", "colour": "blue", "sleeve_length": "full"}},
    ])
    bare = product(owner, name=f"No HSN {code}", hsn=None)
    owner.patch(f"/products/{bare['id']}", {"hsn_code": None})

    row = next(r for r in owner.get("/products", params={"q": code}).json()["items"] if r["id"] == p["id"])
    assert (row["variant_count"], row["price_min_paise"], row["price_max_paise"]) == (3, 50000, 70000)
    assert row["style_code"] == code and row["category_name"] and row["stock_qty"] == "0.000"
    sizes = next(o for o in row["options"] if o["axis"] == "size")
    assert sizes["values"] == ["s", "m", "xl"]  # wearing order, not alphabetical
    assert next(o for o in row["options"] if o["axis"] == "colour")["values"] == ["blue", "red"]

    s = owner.get("/products/summary").json()
    assert s["missing_hsn"] >= 1 and s["active_variants"] >= 3 and s["avg_price_paise"] > 0
    assert any(h["hsn_code"] == "6204" for h in s["hsn_codes"])
    assert staff.get("/products/summary").status_code == 200

    # Bulk: set the missing HSN, then archive both
    assert staff.post("/products/bulk", {"ids": [bare["id"]], "hsn_code": "6204"}).status_code == 403
    assert owner.post("/products/bulk", {"ids": [bare["id"]]}).status_code == 422
    r = owner.post("/products/bulk", {"ids": [bare["id"]], "hsn_code": "6204", "gst_rate": "5"})
    assert r.status_code == 200 and r.json()["updated"] == 1
    assert owner.get(f"/products/{bare['id']}").json()["hsn_code"] == "6204"
    assert owner.post("/products/bulk", {"ids": [p["id"], str(uuid.uuid4())], "status": "archived"}).status_code == 404

    csv = owner.get("/exports/products", params={"ids": [p["id"]]})
    lines = csv.text.strip().splitlines()
    assert lines[0].startswith("Product,Style code,Category") and len(lines) == 2
    assert f"{code}-BLUE-M" in lines[1] and "500.00" in lines[1] and "700.00" in lines[1]
    assert lines[0].endswith(",Stock,Description (HTML)")
    assert staff.get("/exports/products").status_code == 403

    assert owner.post("/products/bulk", {"ids": [p["id"], bare["id"]], "status": "archived"}).status_code == 200
    got = owner.get(f"/products/{p['id']}").json()
    assert got["status"] == "archived" and all(v["status"] == "archived" for v in got["variants"])
    # An archived product lists the variants it had, with its code
    row = next(r for r in owner.get("/products", params={"status": "archived", "q": code}).json()["items"] if r["id"] == p["id"])
    assert row["variant_count"] == 3 and row["style_code"] == code and len(row["options"]) == 3
    # A product with no variants at all still lists
    from tests.helpers import category
    empty = owner.post("/products", {"category_id": category(owner)["id"], "name": f"Empty {code}"}).json()
    row = next(r for r in owner.get("/products", params={"q": f"Empty {code}"}).json()["items"] if r["id"] == empty["id"])
    assert row["options"] == [] and row["skus"] == [] and row["variant_count"] == 0 and row["price_min_paise"] is None


def test_invoice_list_tabs_summary_print_and_export(owner, staff):
    from app.core.fy import today_ist
    from tests.helpers import invoice, purchase, variant
    v = variant(owner, price=10000)
    purchase(owner, [(v["id"], 10, 5000)])
    since = today_ist().isoformat()
    paid = invoice(owner, [(v["id"], 1, None)], payment_type="upi")
    cancelled = invoice(owner, [(v["id"], 1, None)])
    assert owner.post(f"/invoices/{cancelled['id']}/cancel", {"reason": "Wrong size"}).status_code == 200

    def tab(state, **kw):
        return {i["id"] for i in owner.get("/invoices", params={"from": since, "state": state, **kw}).json()["items"]}
    assert paid["id"] in tab("paid") and cancelled["id"] not in tab("paid")
    assert cancelled["id"] in tab("cancelled") and paid["id"] not in tab("cancelled")
    assert paid["id"] not in tab("cod_pending")
    upi = {i["id"] for i in owner.get("/invoices", params={"from": since, "payment_type": "upi"}).json()["items"]}
    assert paid["id"] in upi and cancelled["id"] not in upi

    s = owner.get("/invoices/summary", params={"from": since}).json()
    assert s["all"] == s["issued"] + s["cancelled"] and s["paid"] >= 1 and s["cancelled"] >= 1
    assert s["collected_paise"] >= paid["total_paise"] and s["cancelled_paise"] >= cancelled["total_paise"]
    assert s["total_paise"] >= s["collected_paise"] + s["cod_pending_paise"]
    assert "total_paise" not in staff.get("/invoices/summary").json()

    pdf = owner.get("/invoices/print", params={"ids": [paid["id"], cancelled["id"]]})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and pdf.content.count(b"/Type /Page\n") + pdf.content.count(b"/Type /Page ") >= 2
    assert owner.get("/invoices/print", params={"ids": [paid["id"]], "download": "true"}).headers["content-disposition"].startswith("attachment")
    assert staff.get("/invoices/print", params={"ids": [paid["id"]]}).status_code == 200

    csv = owner.get("/exports/invoice-list", params={"ids": [paid["id"]]})
    lines = csv.text.strip().splitlines()
    assert lines[0].startswith("Invoice,Date,Time,Customer") and len(lines) == 2 and paid["invoice_number"] in lines[1]
    assert ",upi,paid,issued," in lines[1]
    assert staff.get("/exports/invoice-list").status_code == 403


def test_supplier_directory_figures_filters_bulk_and_export(owner, staff):
    v = variant(owner, price=10000)
    sup = owner.post("/suppliers", {"name": "Kochi Fabrics", "gstin": "32AAACT1234F1Z9", "phone": "9000000301",
                                    "contact_name": " Meera ", "email": "Orders@Kochi.example", "city": "Kochi"}).json()
    assert sup["state_code"] == "32" and sup["contact_name"] == "Meera" and sup["email"] == "orders@kochi.example"
    idle = owner.post("/suppliers", {"name": "Idle Traders"}).json()
    body = {"supplier_id": sup["id"], "location_id": __import__("tests.helpers", fromlist=["loc"]).loc(owner, "STORE-1"),
            "bill_date": "2026-12-01", "lines": [{"variant_id": v["id"], "qty": "2", "unit_price_paise": 5000, "gst_rate": "0"}]}
    owner.post("/purchases", {**body, "bill_number": "K-1"}, idem=True)
    owed = owner.post("/purchases", {**body, "bill_number": "K-2", "payment_status": "unpaid", "due_date": "2026-12-02"},
                      idem=True).json()

    rows = {r["id"]: r for r in owner.get("/suppliers").json()["items"]}
    k = rows[sup["id"]]
    assert k["bills_count"] == 2 and k["total_purchases_paise"] == 20000 and k["last_purchase_date"] == "2026-12-01"
    assert k["payable_paise"] == owed["total_paise"] and k["unpaid_bills"] == 1 and k["payable_state"] == "overdue"
    assert k["categories"] and k["phone"] == "+919000000301"
    assert rows[idle["id"]]["payable_state"] == "settled" and rows[idle["id"]]["bills_count"] == 0

    def names(**params):
        return [r["name"] for r in owner.get("/suppliers", params=params).json()["items"]]
    assert "Kochi Fabrics" in names(q="meera") and "Kochi Fabrics" in names(q="0301") and "Kochi Fabrics" in names(q="kochi")
    assert names(payable="pending") == ["Kochi Fabrics"] and names(payable="overdue") == ["Kochi Fabrics"]
    assert "Kochi Fabrics" not in names(payable="settled")
    assert "Kochi Fabrics" in names(category_id=k["categories"][0]["id"]) and "Idle Traders" not in names(category_id=k["categories"][0]["id"])
    assert "Idle Traders" not in names(state_code="32")

    s = owner.get("/suppliers/summary").json()
    assert s["pending"] == 1 and s["payable_total_paise"] == owed["total_paise"] and s["overdue_bills"] == 1
    assert s["top_category"]["share"] > 0 and "32" in s["states"]

    staff_row = next(r for r in staff.get("/suppliers").json()["items"] if r["id"] == sup["id"])
    assert "payable_paise" not in staff_row and "total_purchases_paise" not in staff_row and staff_row["unpaid_bills"] == 1
    st = staff.get("/suppliers/summary").json()
    assert "payable_total_paise" not in st and "top_category" not in st and st["pending"] == 1

    assert staff.post("/suppliers/bulk", {"ids": [idle["id"]], "active": False}).status_code == 403
    assert owner.post("/suppliers/bulk", {"ids": [idle["id"], str(__import__("uuid").uuid4())], "active": False}).status_code == 404
    assert owner.post("/suppliers/bulk", {"ids": [idle["id"]], "active": False}).json()["updated"] == 1
    assert names(status="inactive") == ["Idle Traders"]

    csv_ = owner.get("/exports/suppliers", params={"ids": [sup["id"]]})
    assert csv_.status_code == 200 and csv_.text.splitlines()[0].startswith("Supplier,Contact,Phone")
    assert len(csv_.text.splitlines()) == 2 and "Kochi Fabrics" in csv_.text
    assert staff.get("/exports/suppliers").status_code == 403
