"""12.1 item 12: every endpoint checked for owner and staff; staff responses carry no
cost, profit, expense or other-user fields."""

import uuid

from app.core.serialize import PURCHASE_MONEY, STAFF_HIDDEN
from app.main import app
from app.modules.counts import COUNT_SYSTEM
from tests.helpers import invoice, loc, purchase, variant

OWNER_ONLY = {
    ("GET", "/users"),
    ("POST", "/users"),
    ("PATCH", "/users/{user_id}"),
    ("POST", "/users/{user_id}/password"),
    ("POST", "/users/{user_id}/revoke-sessions"),
    ("POST", "/locations"),
    ("PATCH", "/locations/{location_id}"),
    ("POST", "/locations/{location_id}/gst-certificate"),
    ("POST", "/gst-rates"),
    ("DELETE", "/gst-rates/{rule_id}"),
    ("POST", "/categories"),
    ("PUT", "/shop-settings"),
    ("PATCH", "/categories/{category_id}"),
    ("POST", "/products"),
    ("POST", "/products/bulk"),
    ("GET", "/exports/products"),
    ("PATCH", "/products/{product_id}"),
    ("POST", "/products/{product_id}/archive"),
    ("POST", "/products/{product_id}/variants"),
    ("PATCH", "/variants/{variant_id}"),
    ("POST", "/suppliers"),
    ("PATCH", "/suppliers/{supplier_id}"),
    ("POST", "/suppliers/bulk"),
    ("GET", "/exports/suppliers"),
    ("POST", "/purchases"),
    ("POST", "/purchases/{purchase_id}/reverse"),
    ("GET", "/exports/invoice-list"),
    ("POST", "/purchases/payments"),
    ("GET", "/purchases/reorder-lines"),
    ("GET", "/exports/stock"),
    ("POST", "/purchases/{purchase_id}/bill"),
    ("GET", "/exports/purchases"),
    ("GET", "/purchase-drafts"),
    ("POST", "/purchase-drafts"),
    ("GET", "/purchase-drafts/{draft_id}"),
    ("PUT", "/purchase-drafts/{draft_id}"),
    ("DELETE", "/purchase-drafts/{draft_id}"),
    ("POST", "/stock/opening"),
    ("POST", "/stock/opening-costs"),
    ("POST", "/stock/adjustments"),
    ("POST", "/write-offs/{wid}/approve"),
    ("POST", "/write-offs/{wid}/reject"),
    ("POST", "/invoices/{invoice_id}/cancel"),
    ("POST", "/invoices/{invoice_id}/payment"),
    ("POST", "/invoices/{invoice_id}/credit-notes"),
    ("POST", "/invoices/{invoice_id}/credit-notes/preview"),
    ("GET", "/expense-categories"),
    ("POST", "/expense-categories"),
    ("PATCH", "/expense-categories/{cid}"),
    ("POST", "/expenses"),
    ("GET", "/expenses"),
    ("GET", "/expenses/{eid}"),
    ("PATCH", "/expenses/{eid}"),
    ("POST", "/expenses/{eid}/attachments"),
    ("GET", "/attachments/{aid}"),
    ("GET", "/alerts"),
    ("POST", "/alerts/{alert_id}/seen"),
    ("POST", "/imports/shopify-products"),
    ("GET", "/imports/{job_id}"),
    ("POST", "/imports/{job_id}/commit"),
    # Phase 1b, increment 2
    ("POST", "/imports"),
    ("GET", "/imports"),
    ("GET", "/imports/{job_id}/errors"),
    ("POST", "/imports/{job_id}/cancel"),
    # Phase 1b, increment 3
    ("GET", "/held-rows"),
    ("POST", "/held-rows/{held_id}/map"),
    ("GET", "/sales-ledger"),
    ("POST", "/sales-ledger/{row_id}/returns"),
    ("POST", "/sales-ledger/{row_id}/returns/preview"),
    ("GET", "/sales-ledger/{row_id}"),
    # Phase 1b, increment 4
    ("GET", "/sku-costs"),
    ("POST", "/sku-costs"),
    ("POST", "/sku-costs/several"),
    ("POST", "/sku-costs/several/preview"),
    ("POST", "/sku-costs/{choice_id}/replace"),
    ("POST", "/sku-costs/{choice_id}/remove"),
    ("POST", "/sku-costs/fill/preview"),
    ("POST", "/sku-costs/fill"),
    ("POST", "/sku-costs/change/preview"),
    ("POST", "/sku-costs/change"),
    ("GET", "/sku-costs/changes"),
    ("GET", "/sku-costs/products/{product_id}"),
    ("GET", "/gst-filings"),
    ("POST", "/gst-filings"),
    ("GET", "/gst-filings/{period}"),
    ("PATCH", "/gst-filings/{period}"),
    ("POST", "/gst-filings/{period}/documents"),
    ("POST", "/gst-filings/{period}/documents/{document_id}/replace"),
    ("GET", "/exports/invoices"),
    ("GET", "/exports/credit-notes"),
    ("GET", "/admin/backups"),
}
STAFF_ALLOWED = {
    ("GET", "/health"),
    ("POST", "/auth/login"),
    ("POST", "/auth/logout"),
    ("GET", "/shop-settings"),
    ("GET", "/me"),
    ("POST", "/me/password"),
    ("GET", "/me/daily-summary"),
    ("GET", "/locations"),
    ("GET", "/gst-rates"),
    ("GET", "/gst-rates/resolve"),
    ("GET", "/categories"),
    ("GET", "/categories/{category_id}"),
    ("GET", "/products"),
    ("GET", "/products/summary"),
    ("GET", "/products/{product_id}"),
    ("GET", "/variants"),
    ("GET", "/variants/{variant_id}"),
    ("GET", "/suppliers"),
    ("GET", "/suppliers/summary"),
    ("GET", "/purchases"),
    ("GET", "/purchases/summary"),
    ("GET", "/purchases/{purchase_id}"),
    ("GET", "/stock"),
    ("GET", "/stock/summary"),
    ("GET", "/images/{attachment_id}"),
    ("GET", "/stock/movements"),
    ("POST", "/stock/damaged"),
    ("POST", "/write-offs"),
    ("GET", "/write-offs"),
    ("GET", "/write-offs/{wid}"),
    ("POST", "/counts"),
    ("GET", "/counts"),
    ("GET", "/counts/{count_id}"),
    ("PUT", "/counts/{count_id}/lines"),
    ("POST", "/counts/{count_id}/submit"),
    ("GET", "/customers"),
    ("GET", "/customers/summary"),
    ("POST", "/customers"),
    ("GET", "/customers/{customer_id}"),
    ("PATCH", "/customers/{customer_id}"),
    ("POST", "/invoices"),
    ("GET", "/invoices"),
    ("GET", "/invoices/summary"),
    ("GET", "/invoices/print"),
    ("GET", "/invoices/{invoice_id}"),
    ("GET", "/invoices/{invoice_id}/pdf"),
    ("POST", "/invoices/{invoice_id}/dispatch"),
    ("GET", "/credit-notes"),
    ("GET", "/credit-notes/{cn_id}"),
    ("GET", "/credit-notes/{cn_id}/pdf"),
    # Phase 2
    ("GET", "/home"),
    ("GET", "/search"),
    ("GET", "/variants/lookup"),
    ("POST", "/invoices/preview"),
    ("GET", "/counts/{count_id}/next-lines"),
    ("POST", "/client-events"),
}


def _routes():
    for path, ops in app.openapi()["paths"].items():
        for m in ops:
            yield m.upper(), path[len("/api/v1") :]


def test_every_route_is_classified():
    routes = set(_routes())
    assert routes - OWNER_ONLY - STAFF_ALLOWED == set(), "classify new routes in test_roles.py"
    assert (OWNER_ONLY | STAFF_ALLOWED) - routes == set()


def _fill(path):
    import re

    return re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)


def test_staff_gets_403_on_every_owner_route(staff, owner):
    for method, path in sorted(OWNER_ONLY):
        r = staff.c.request(method, "/api/v1" + _fill(path), headers={**staff.h, "Idempotency-Key": "k"}, json={})
        assert r.status_code == 403, f"{method} {path} gave {r.status_code}"
        assert r.json()["error"]["code"] == "forbidden"


def test_staff_routes_are_not_forbidden(staff):
    for method, path in sorted(STAFF_ALLOWED - {("POST", "/auth/logout"), ("POST", "/auth/login")}):
        r = staff.c.request(
            method, "/api/v1" + _fill(path), headers={**staff.h, "Idempotency-Key": str(uuid.uuid4())}, json={}
        )
        assert r.status_code != 403, f"{method} {path} forbade staff"
        assert r.status_code < 500, f"{method} {path} crashed: {r.text}"


def test_owner_routes_never_crash_on_unknown_ids(owner):
    for method, path in sorted(OWNER_ONLY | STAFF_ALLOWED):
        if path in ("/auth/logout", "/me/password"):
            continue
        r = owner.c.request(
            method, "/api/v1" + _fill(path), headers={**owner.h, "Idempotency-Key": str(uuid.uuid4())}, json={}
        )
        assert r.status_code < 500, f"{method} {path} crashed: {r.text}"


def test_unauthenticated_is_401(client):
    for method, path in sorted(OWNER_ONLY | STAFF_ALLOWED):
        if path in ("/health", "/auth/login"):
            continue
        r = client.request(method, "/api/v1" + _fill(path), json={})
        assert r.status_code == 401, f"{method} {path} gave {r.status_code}"


def _keys(obj, out=None):
    out = set() if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(k)
            _keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _keys(v, out)
    return out


def test_staff_responses_have_no_cost_fields(owner, staff, staff2):
    v = variant(owner, min="2")
    p = purchase(owner, [(v["id"], 5, 40000)])
    inv = invoice(staff, [(v["id"], 1, None)])
    other = invoice(staff2, [(v["id"], 1, None)])
    cn = owner.post(
        f"/invoices/{inv['id']}/credit-notes",
        {"lines": [{"invoice_line_id": inv["lines"][0]["id"], "qty": "1", "resellable": True, "reason_code": "other"}]},
        idem=True,
    ).json()
    staff.post("/write-offs", {"variant_id": v["id"], "location_id": loc(owner), "qty": "1", "reason": "lost"})
    c = staff.post("/counts", {"location_id": loc(owner), "period": "2026-11"}).json()
    # Owner sees costs
    assert "cost_paise" in owner.get(f"/invoices/{inv['id']}").json()["lines"][0]
    assert "stock_value_paise" in owner.get("/stock").json()["items"][0]
    responses = {
        "invoice create": inv,
        "invoice": staff.get(f"/invoices/{inv['id']}").json(),
        "invoices": staff.get("/invoices").json(),
        "stock": staff.get("/stock").json(),
        "movements": staff.get("/stock/movements").json(),
        "variants": staff.get("/variants").json(),
        "variant": staff.get(f"/variants/{v['id']}").json(),
        "product": staff.get(f"/products/{v['product_id']}").json(),
        "write-offs": staff.get("/write-offs").json(),
        "count": staff.get(f"/counts/{c['id']}").json(),
        "credit note": staff.get(f"/credit-notes/{cn['id']}").json(),
        "summary": staff.get("/me/daily-summary").json(),
        "home": staff.get("/home").json(),
        "search": staff.get("/search", params={"q": v["sku"][:4], "location_id": loc(owner)}).json(),
        "lookup": staff.get("/variants/lookup", params={"code": v["sku"], "location_id": loc(owner)}).json(),
        "preview": staff.post(
            "/invoices/preview",
            {"location_id": loc(owner), "payment_type": "cash", "lines": [{"variant_id": v["id"], "qty": "1"}]},
        ).json(),
    }
    for name, body in responses.items():
        leaked = _keys(body) & STAFF_HIDDEN
        assert not leaked, f"{name} leaked {leaked}"
        assert "error" not in body, f"{name}: {body}"
    # Counts: staff count blind, even when they ask for the system figure
    staff.put(f"/counts/{c['id']}/lines", [{"variant_id": v["id"], "counted_qty": "1"}])
    for name, body in {
        "count": staff.get(f"/counts/{c['id']}").json(),
        "next-lines": staff.get(f"/counts/{c['id']}/next-lines", params={"include_system_qty": "true"}).json(),
    }.items():
        assert "error" not in body and body.get("lines", body.get("items")), f"{name}: {body}"
        leaked = _keys(body) & set(COUNT_SYSTEM)
        assert not leaked, f"{name} leaked {leaked}"
    assert "sales_paise" not in responses["home"]["today"] and "owner_only" not in responses["home"]
    inv_summary = staff.get("/invoices/summary").json()
    assert inv_summary["all"] >= 1 and not _keys(inv_summary) & {
        "total_paise",
        "collected_paise",
        "cod_pending_paise",
        "cancelled_paise",
    }
    for path in ("/stock/summary", "/stock"):
        leaked = _keys(staff.get(path).json()) & STAFF_HIDDEN
        assert not leaked, f"{path} leaked {leaked}"
    for path in ("/purchases", "/purchases/summary", f"/purchases/{p['id']}"):
        leaked = _keys(staff.get(path).json()) & (
            STAFF_HIDDEN | PURCHASE_MONEY | {"previous_total_paise", "unpaid_paise"}
        )
        assert not leaked, f"{path} leaked {leaked}"
    # Other users' data: staff list shows only their own invoices; summary only their own
    ids = {i["id"] for i in staff.get("/invoices").json()["items"]}
    assert inv["id"] in ids and other["id"] not in ids
    staff2_id = staff2.get("/me").json()["id"]
    assert staff.get("/me/daily-summary", params={"user_id": staff2_id}).status_code == 403
    assert owner.get("/me/daily-summary", params={"user_id": staff2_id}).json()["items_sent"] == "1.000"


def test_staff_can_edit_only_own_customers(owner, staff, staff2):
    c = staff2.post("/customers", {"name": "Asha", "phone": "9876543210"}).json()
    assert staff.patch(f"/customers/{c['id']}", {"name": "X"}).status_code == 403
    assert staff2.patch(f"/customers/{c['id']}", {"name": "Asha K"}).status_code == 200
    assert owner.patch(f"/customers/{c['id']}", {"name": "Asha M"}).status_code == 200
