"""Load dummy data into the DEMO database through the running API.

    docker compose exec api python -m app.demo_data

Everything goes through the HTTP API, so the data passes the same validation, stock
ledger and numbering as real use. Refuses to run unless the database name ends in
'_demo'. All names, phone numbers and GSTINs here are made up; the GST rate rule is a
placeholder until the CA confirms the real one.
"""
import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.engine import make_url

from app.config import get_settings
from app.core.fy import today_ist
from app.core.security import hash_password
from app.db import tx
from app.tables import suppliers, users

BASE = os.environ.get("DEMO_API", "http://localhost:8000/api/v1")
OWNER_PASSWORD = "demo-owner-2026"
STAFF_PASSWORD = "demo-staff-2026"
DEMO_GSTIN = "32AABCD1234E1Z5"   # made-up, valid format, Kerala (32)
CSV_PATH = os.environ.get("DEMO_CSV", "/app/demo/shopify_products_export.csv")


class Api:
    def __init__(self, token: str | None = None):
        self.token = token

    def call(self, method: str, path: str, body=None, idem: bool = False, raw: bytes | None = None,
             content_type: str = "application/json", ok=(200, 201)):
        headers = {"Content-Type": content_type}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if idem:
            headers["Idempotency-Key"] = str(uuid.uuid4())
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            msg = e.read().decode()
            if e.code in ok:
                return json.loads(msg)
            raise SystemExit(f"{method} {path} failed ({e.code}): {msg}")

    get = lambda self, p, **kw: self.call("GET", p, **kw)  # noqa: E731
    post = lambda self, p, b=None, **kw: self.call("POST", p, b, **kw)  # noqa: E731
    patch = lambda self, p, b=None, **kw: self.call("PATCH", p, b, **kw)  # noqa: E731
    put = lambda self, p, b=None, **kw: self.call("PUT", p, b, **kw)  # noqa: E731


def demo_bill_pdf(lines: list[str]) -> bytes:
    """A one-page PDF with a few lines of text, standing in for a scanned supplier bill."""
    text = "BT /F1 14 Tf 72 760 Td 18 TL " + " ".join(f"({ln.replace('(', '[').replace(')', ']')}) '" for ln in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(text)} >>\nstream\n{text}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{off:010d} 00000 n \n".encode() for off in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def login(username: str, password: str) -> Api:
    return Api(Api().post("/auth/login", {"username": username, "password": password})["token"])


def multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    out = b""
    for k, v in fields.items():
        out += f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    for k, (name, data, ctype) in files.items():
        out += (f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\n'
                f"Content-Type: {ctype}\r\n\r\n").encode() + data + b"\r\n"
    return out + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def main() -> None:
    db = make_url(get_settings().database_url).database or ""
    if not db.endswith("_demo"):
        sys.exit(f"Refusing to load demo data into '{db}': the database name must end in _demo.")
    with tx() as conn:
        if conn.execute(select(suppliers.c.id).where(suppliers.c.name == "Demo Textiles")).first():
            print("Demo data is already loaded.")
            return
        # Demo sign-in: fixed owner password, no forced change.
        conn.execute(update(users).where(users.c.role == "owner").values(
            password_hash=hash_password(OWNER_PASSWORD), must_change_password=False))
        owner_name = conn.execute(select(users.c.username).where(users.c.role == "owner")).scalar_one()

    o = login(owner_name, OWNER_PASSWORD)
    locs = {l["code"]: l["id"] for l in o.get("/locations")["items"]}
    store, godown = locs["STORE-1"], locs["GODOWN"]
    cats = {c["code"]: c for c in o.get("/categories")["items"]}

    # Settings the owner would enter: GSTIN on selling locations, HSN defaults, a placeholder rate rule.
    for lid in (store, godown):
        o.patch(f"/locations/{lid}", {"gstin": DEMO_GSTIN})
    o.patch(f"/categories/{cats['kurti']['id']}", {"hsn_default": "6204", "gst_rate_default": "5"})
    o.patch(f"/categories/{cats['gadget']['id']}", {"hsn_default": "8518", "gst_rate_default": "18"})
    start = (today_ist() - timedelta(days=30)).isoformat()
    o.post("/gst-rates", {"category_id": cats["kurti"]["id"], "threshold_paise": 250000, "rate_below": "5",
                          "rate_above": "18", "threshold_basis": "price_incl_gst", "threshold_after_discount": True,
                          "effective_from": start, "notes": "DEMO placeholder - not confirmed by the CA"})
    o.post("/gst-rates", {"category_id": cats["gadget"]["id"], "rate_below": "18", "effective_from": start,
                          "notes": "DEMO placeholder"})

    # Staff users
    for uname, full in (("asha", "Asha (store staff)"), ("vinod", "Vinod (store staff)")):
        o.post("/users", {"username": uname, "full_name": full, "role": "staff", "password": STAFF_PASSWORD})
    with tx() as conn:
        conn.execute(update(users).where(users.c.role == "staff").values(must_change_password=False))

    # Catalogue: the real Shopify export, with generated SKUs
    with open(CSV_PATH, "rb") as f:
        body, ctype = multipart({"default_category": "kurti", "generate_skus": "true", "dry_run": "false"},
                                {"file": ("products_export.csv", f.read(), "text/csv")})
    job = o.call("POST", "/imports/shopify-products", raw=body, content_type=ctype)
    print(f"Imported {job['result']['variants_created']} variants from the Shopify export.")
    variants = {v["sku"]: v for v in o.get("/variants?limit=200")["items"]}
    # Opening cost (the export has none): about 45% of the selling price
    o.post("/stock/opening-costs", {"lines": [
        {"variant_id": v["id"], "unit_cost_paise": v["selling_price_paise"] * 45 // 100} for v in variants.values()]})
    # Minimum levels for low-stock alerts on the best sellers
    for sku in ("CLS0186-PINK-M", "CLS0186-PINK-L", "CLS0191-WHITE-M"):
        o.patch(f"/variants/{variants[sku]['id']}", {"minimum_level": "5"})

    # A gadget and a premium kurti added by hand (above and below the Rs 2,500 line)
    gp = o.post("/products", {"category_id": cats["gadget"]["id"], "name": "Wireless earbuds (demo)",
                              "attributes": {"brand": "DemoSound", "warranty_months": 12}})
    earbuds = o.post(f"/products/{gp['id']}/variants", {"sku": "GAD-EARBUDS-BLK", "attributes": {"colour": "black"},
                                                        "selling_price_paise": 349900})
    kp = o.post("/products", {"category_id": cats["kurti"]["id"], "name": "Silk festive kurti (demo)",
                              "attributes": {"fabric": "silk", "length": "calf"}})
    silk = o.post(f"/products/{kp['id']}/variants", {"sku": "DEMO-SILK-M", "selling_price_paise": 289900,
                                                     "attributes": {"size": "m", "colour": "maroon", "sleeve_length": "full"}})

    # Purchases into the store
    sup = o.post("/suppliers", {"name": "Demo Textiles", "gstin": "32AAACT1234F1Z9", "phone": "9000000101",
                                     "contact_name": "Meera (demo)", "email": "orders@textiles.example", "city": "Kochi"})
    sup2 = o.post("/suppliers", {"name": "Demo Gadgets Wholesale", "gstin": "29AAACG4321H1Z2",
                                      "contact_name": "Arjun (demo)", "city": "Bengaluru"})
    dt = o.post("/purchases", {"supplier_id": sup["id"], "location_id": store, "bill_number": "DT-1001",
                          "bill_date": (today_ist() - timedelta(days=10)).isoformat(), "transport_paise": 50000,
                          "payment_mode": "bank_transfer",
                          "lines": [
                              {"variant_id": variants["CLS0186-PINK-M"]["id"], "qty": "8", "unit_price_paise": 42000, "gst_rate": "5"},
                              {"variant_id": variants["CLS0192-B-M"]["id"], "qty": "6", "unit_price_paise": 21000, "gst_rate": "5"},
                              {"variant_id": variants["CLS0191-WHITE-M"]["id"], "qty": "6", "unit_price_paise": 26000, "gst_rate": "5"},
                              {"variant_id": silk["id"], "qty": "4", "unit_price_paise": 140000, "gst_rate": "5"}]},
           idem=True)
    # Bought on credit: due in 10 days
    o.post("/purchases", {"supplier_id": sup2["id"], "location_id": store, "bill_number": "DG-77",
                          "bill_date": (today_ist() - timedelta(days=5)).isoformat(),
                          "payment_status": "unpaid", "due_date": (today_ist() + timedelta(days=10)).isoformat(),
                          "lines": [{"variant_id": earbuds["id"], "qty": "5", "unit_price_paise": 180000, "gst_rate": "18"}]},
           idem=True)

    body, ctype = multipart({}, {"file": ("DT-1001.pdf", demo_bill_pdf(
        ["Demo Textiles - Tax invoice DT-1001 (demo)", "Kurtis and salwar sets, 24 pieces", "Total Rs 12,869.00"]),
        "application/pdf")})
    o.call("POST", f"/purchases/{dt['id']}/bill", raw=body, content_type=ctype)
    # An unfinished purchase saved as a draft, to finish later on any device
    o.post("/purchase-drafts", {"supplier_id": sup["id"], "location_id": store, "bill_number": "DT-1002",
                                "bill_date": today_ist().isoformat(), "total_paise": 320000, "lines_count": 1,
                                "data": {"supplier": sup["id"], "location": store, "bill": "DT-1002",
                                         "date": today_ist().isoformat(), "transport": None, "other": None,
                                         "gstTotal": None, "notes": "", "pay": "unpaid", "mode": "", "paidOn": "", "due": "",
                                         "lines": [{"variant_id": silk["id"], "sku": "DEMO-SILK-M", "name": "Silk festive kurti (demo)",
                                                    "qty": "2", "price": 160000, "gst": "5"}]}})

    # Customers (made-up numbers)
    c1 = o.post("/customers", {"name": "Meera Nair (demo)", "phone": "9000000001", "state_code": "32",
                               "address": "Demo Street 1, Kochi", "marketing_consent": "yes"})
    c2 = o.post("/customers", {"name": "Priya Rao (demo)", "phone": "9000000002", "state_code": "29",
                               "address": "Demo Road 22, Bengaluru", "email": "priya.demo@example.com"})
    o.post("/customers", {"name": "Lakshmi K (demo)", "phone": "9000000003", "state_code": "33"})

    # Sales by staff and owner
    asha = login("asha", STAFF_PASSWORD)
    vinod = login("vinod", STAFF_PASSWORD)
    def line(sku: str, q: int) -> dict:
        return {"variant_id": variants[sku]["id"], "qty": str(q)}
    inv1 = asha.post("/invoices", {"location_id": store, "payment_type": "upi", "customer_id": c1["id"],
                                   "lines": [line("CLS0186-PINK-M", 2), line("CLS0192-B-M", 1)]}, idem=True)
    asha.post("/invoices", {"location_id": store, "payment_type": "cash",
                            "lines": [line("CLS0191-WHITE-M", 1)]}, idem=True)
    # Discounts are owner-only (Phase 2, 14.1)
    o.post("/invoices", {"location_id": store, "payment_type": "card", "discount_paise": 10000,
                             "coupon_code": "DIWALI100", "lines": [line("CLS0186-PINK-M", 1), line("CLS0192-B-M", 2)]},
               idem=True)
    vinod.post("/invoices", {"location_id": store, "payment_type": "cash",
                             "lines": [{"variant_id": silk["id"], "qty": "1"},            # Rs 2,899: 18% slab
                                       {"variant_id": earbuds["id"], "qty": "1"}]}, idem=True)
    # Online COD order to Karnataka (IGST), shipped from the godown
    cod = o.post("/invoices", {"location_id": godown, "channel": "online_other", "payment_type": "cod",
                               "customer_id": c2["id"], "place_of_supply_state": "29", "channel_order_ref": "WEB-5001",
                               "lines": [line("CLS0193-M-LIGHT-BURGUNDY", 1), line("CLS0186-PINK-L", 2)]}, idem=True)
    o.post(f"/invoices/{cod['id']}/dispatch", {})
    # Priya also buys three earbuds in store: her net spend passes ₹10,000, so she shows as VIP
    o.post("/invoices", {"location_id": store, "payment_type": "card", "customer_id": c2["id"],
                         "lines": [{"variant_id": earbuds["id"], "qty": "3"}]}, idem=True)
    # A cancelled sale and a return
    wrong = asha.post("/invoices", {"location_id": store, "payment_type": "cash",
                                    "lines": [line("CLS0186-PINK-M", 1)]}, idem=True)
    o.post(f"/invoices/{wrong['id']}/cancel", {"reason": "Billed the wrong size (demo)"})
    pink_line = next(l for l in inv1["lines"] if l["sku_snapshot"] == "CLS0186-PINK-M")
    o.post(f"/invoices/{inv1['id']}/credit-notes", {"lines": [
        {"invoice_line_id": pink_line["id"], "qty": "1", "resellable": True, "reason_code": "size_issue",
         "reason_text": "Customer needed L (demo)"}]}, idem=True)

    # Stock housekeeping: a damaged piece, a pending write-off, an open count
    asha.post("/stock/damaged", {"variant_id": variants["CLS0191-WHITE-M"]["id"], "location_id": store, "qty": "1",
                                 "reason": "Stain on sleeve (demo)"})
    asha.post("/write-offs", {"variant_id": variants["CLS0192-B-M"]["id"], "location_id": store, "qty": "1",
                              "reason": "lost", "reason_text": "Missing after weekend (demo)"})
    count = asha.post("/counts", {"location_id": store, "period": today_ist().strftime("%Y-%m")})
    asha.put(f"/counts/{count['id']}/lines", [{"variant_id": variants["CLS0186-PINK-M"]["id"], "counted_qty": "4"}])

    # Expenses
    rent = o.post("/expense-categories", {"name": "Store rent", "scope": "store", "cost_kind": "shared"})
    ads = o.post("/expense-categories", {"name": "Instagram ads", "scope": "channel", "channel": "online_other",
                                         "is_marketing": True})
    o.post("/expense-categories", {"name": "Scrap sale", "type": "income"})
    o.post("/expenses", {"category_id": rent["id"], "expense_date": today_ist().replace(day=1).isoformat(),
                         "amount_paise": 2500000, "gst_paise": 450000, "location_id": store,
                         "vendor_name": "Demo Landlord"}, idem=True)
    o.post("/expenses", {"category_id": ads["id"], "expense_date": today_ist().isoformat(), "amount_paise": 300000,
                         "gst_paise": 54000, "vendor_name": "Meta (demo)"}, idem=True)

    print("Demo data loaded.")
    print(f"  owner : {owner_name} / {OWNER_PASSWORD}")
    print(f"  staff : asha / {STAFF_PASSWORD}   vinod / {STAFF_PASSWORD}")


if __name__ == "__main__":
    main()
