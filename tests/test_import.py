"""12.1 item 16 (Shopify import)."""
import io
import json
import zipfile

from tests.helpers import balance

HEADER = ("Handle,Title,Body (HTML),Vendor,Type,Tags,Published,Option1 Name,Option1 Value,Option2 Name,"
          "Option2 Value,Option3 Name,Option3 Value,Variant SKU,Variant Grams,Variant Inventory Qty,Variant Price,"
          "Variant Compare At Price,Image Src\n")
ROWS = [
    "anarkali-blue,Anarkali Blue,<p>Soft <b>cotton</b></p>,Clasicos,Kurti,summer,TRUE,Size,M,Color,Blue,Sleeve,3/4,"
    "ANK-M-BLU,250,4,1299.00,1599.00,https://cdn.shopify.com/s/files/anarkali-1.jpg?v=1",
    "anarkali-blue,,,,,,,,L,,Blue,,3/4,ANK-L-BLU,250,2,1299.00,,",
    "anarkali-blue,,,,,,,,XL,,Blue,,3/4,,250,1,1299.00,,",                 # no SKU -> fails
    "straight-red,Straight Red,,Clasicos,Kurti,,TRUE,Size,S,Color,Red,Sleeve,Full,STR-S-RED,200,0,abc,,",  # bad price
    "earbuds,Earbuds X,,Brand,Gadget,,TRUE,Title,Default Title,,,,,EAR-1,50,3,999,,",
    "mystery,Mystery,,V,Unknown,,TRUE,Title,Default Title,,,,,MYS-1,50,1,100,,",  # unmapped type -> fails
]
TYPE_MAP = json.dumps({"Kurti": "kurti", "Gadget": "gadget"})


def _upload(owner, rows=ROWS, dry_run=True, images=None):
    files = {"file": ("products.csv", (HEADER + "\n".join(rows) + "\n").encode(), "text/csv")}
    if images:
        files["images"] = ("images.zip", images, "application/zip")
    return owner.c.post("/api/v1/imports/shopify-products", headers=owner.h, files=files,
                        data={"dry_run": str(dry_run).lower(), "type_map": TYPE_MAP})


def _zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("anarkali-1.jpg", b"\xff\xd8\xff\xe0fakejpeg")
        z.writestr("EAR-1.png", b"\x89PNGfake")
    return buf.getvalue()


def test_dry_run_reports_failed_rows_and_commit_creates_everything(owner):
    r = _upload(owner, images=_zip())
    assert r.status_code == 201, r.text
    job = r.json()
    assert job["status"] == "dry_run"
    assert (job["rows_total"], job["rows_ok"], job["rows_failed"]) == (6, 3, 3)
    reasons = {e["row"]: e["reason"] for e in job["error_report"]}
    assert "SKU is missing" in reasons[4] and "not a number" in reasons[5] and "not mapped" in reasons[7]
    assert owner.get("/products").json()["items"] == []          # dry run writes nothing
    # Commit refused while rows fail, unless accepted
    assert owner.post(f"/imports/{job['id']}/commit", {}).status_code == 409
    r = owner.post(f"/imports/{job['id']}/commit", {"accept_failed_rows": True})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "completed"
    assert r.json()["result"]["products_created"] == 2 and r.json()["result"]["variants_created"] == 3
    prods = {p["name"]: p for p in owner.get("/products").json()["items"]}
    anark = owner.get(f"/products/{prods['Anarkali Blue']['id']}").json()
    assert anark["description"] == "<p>Soft <b>cotton</b></p>" and anark["hsn_code"] is None  # HTML kept (H-4)
    assert anark["images"] and anark["images"][0]["file_name"] == "anarkali-1.jpg"
    v = {x["sku"]: x for x in anark["variants"]}
    assert v["ANK-M-BLU"]["attributes"]["size"] == "M" and v["ANK-M-BLU"]["attributes"]["colour"] == "Blue"
    assert v["ANK-M-BLU"]["attributes"]["sleeve_length"] == "3/4"
    assert v["ANK-M-BLU"]["selling_price_paise"] == 129900
    assert balance(owner, v["ANK-M-BLU"]["id"], "GODOWN") == "4.000"
    # Opening stock at cost 0 raises a system check
    checks = owner.get("/alerts", params={"type": "system_check"}).json()["items"]
    assert any("cost 0" in a["message"] for a in checks)
    # A committed job cannot be committed again
    assert owner.post(f"/imports/{job['id']}/commit", {"accept_failed_rows": True}).status_code == 409

    # An imported product can be edited from the form, which sends back every value it was given: the Shopify
    # details are kept as they were. A duplicate (a new product) does not take them.
    stored = anark["attributes"]["shopify"]
    body = {k: anark[k] for k in ("category_id", "name", "description", "hsn_code", "gst_rate", "attributes")}
    r = owner.patch(f"/products/{anark['id']}", {**body, "name": "Anarkali Blue (edited)",
                                                   "attributes": {**anark["attributes"], "shopify": {"forged": 1}}})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Anarkali Blue (edited)" and r.json()["attributes"]["shopify"] == stored
    r = owner.post("/products", {**body, "name": "Anarkali copy"})
    assert r.status_code == 201, r.text
    assert "shopify" not in r.json()["attributes"]


def test_rerun_updates_nothing_and_reports_skipped(owner):
    ok_rows = [ROWS[0], ROWS[1], ROWS[4]]
    r = _upload(owner, ok_rows, dry_run=False)
    assert r.status_code == 201 and r.json()["status"] == "completed", r.text
    owner_variant = owner.get("/variants", params={"sku": "ANK-M-BLU"}).json()["items"][0]
    owner.patch(f"/variants/{owner_variant['id']}", {"selling_price_paise": 111100})
    r2 = _upload(owner, ok_rows, dry_run=False)
    job = r2.json()
    assert job["rows_skipped"] == 3 and job["rows_ok"] == 0
    assert job["result"]["variants_created"] == 0
    again = owner.get(f"/variants/{owner_variant['id']}").json()
    assert again["selling_price_paise"] == 111100
    assert balance(owner, owner_variant["id"], "GODOWN") == "4.000"


def test_opening_costs_can_be_entered_later(owner):
    _upload(owner, [ROWS[4]], dry_run=False)
    vid = owner.get("/variants", params={"sku": "EAR-1"}).json()["items"][0]["id"]
    r = owner.post("/stock/opening-costs", {"lines": [{"variant_id": vid, "unit_cost_paise": 45000}]})
    assert r.json()["items"][0]["batches_updated"] == 1 and r.json()["batches_still_at_zero_cost"] == 0
    checks = owner.get("/alerts", params={"type": "system_check"}).json()["items"]
    assert not any("cost 0" in a["message"] for a in checks)          # entering the cost clears the alert
    from app.jobs.tasks import cost_check
    assert cost_check()["zero_cost_variants"] == 0


# ---- the real Shopify export (no SKUs, metafields, 'Linked To' columns)

REAL = open(__file__.replace("test_import.py", "fixtures/shopify_products_export.csv"), "rb").read()


def _upload_real(owner, **data):
    return owner.c.post("/api/v1/imports/shopify-products", headers=owner.h,
                        files={"file": ("products_export.csv", REAL, "text/csv")},
                        data={"default_category": "kurti", **{k: str(v).lower() for k, v in data.items()}})


def test_real_export_without_generation_fails_every_row(owner):
    job = _upload_real(owner).json()
    assert (job["rows_total"], job["rows_failed"]) == (29, 29)
    assert "generate_skus=true" in job["error_report"][0]["reason"]


def test_real_export_generates_skus_and_maps_fields(owner):
    job = _upload_real(owner, generate_skus=True).json()
    assert (job["rows_total"], job["rows_ok"], job["rows_failed"]) == (29, 29, 0), job["error_report"]
    skus = [g["sku"] for g in job["result"]["generated_skus"]]
    assert len(set(skus)) == 29
    assert skus[:2] == ["CLS0186-PINK-M", "CLS0186-PINK-L"]
    assert "CLS0186-DUSKY-PURPLE-3XL" in skus and "CLS0191-WHITE-S" in skus
    assert "CLS0192-M" in skus and "CLS0192-B-S" in skus          # shared code gets a suffix
    assert "CLS0193-M-LAVENDER" in skus                           # option order as in Shopify
    assert any("CLS0192" in w and "CLS0192-B" in w for w in job["result"]["warnings"])
    done = owner.post(f"/imports/{job['id']}/commit", {}).json()
    assert done["result"]["products_created"] == 5 and done["result"]["variants_created"] == 29
    v = owner.get("/variants", params={"sku": "CLS0186-PINK-M"}).json()["items"][0]
    assert v["attributes"]["colour"] == "pink" and v["attributes"]["size"] == "m"
    assert v["attributes"]["sleeve_length"] == "3-4"              # from the Shopify sleeve-length field
    assert v["selling_price_paise"] == 99900 and v["qty_on_hand"] == "20.000"
    p = owner.get(f"/products/{v['product_id']}").json()
    assert p["attributes"]["fabric"] == "cotton" and p["attributes"]["neck"] == "round; v-neck"
    assert p["attributes"]["shopify"]["sku_code"] == "CLS0186"
    total = sum(float(x["qty_on_hand"]) for x in owner.get("/stock", params={"limit": 200}).json()["items"])
    assert total == 20 + 14 + 1 + 16 + 3 + 3 + 4 + 4 + 4 + 8 + 8   # inventory in the file
    # Running the same file again creates nothing: every generated SKU already exists
    again = _upload_real(owner, generate_skus=True, dry_run=False).json()
    assert again["rows_skipped"] == 29 and again["result"]["variants_created"] == 0


def test_cost_per_item_used_as_opening_cost(owner):
    csv_text = REAL.decode("utf-8-sig").replace(",g,,,active,", ",g,,450.00,active,", 1)
    r = owner.c.post("/api/v1/imports/shopify-products", headers=owner.h,
                     files={"file": ("p.csv", csv_text.encode(), "text/csv")},
                     data={"default_category": "kurti", "generate_skus": "true", "dry_run": "false"})
    assert r.json()["status"] == "completed", r.text
    v = owner.get("/variants", params={"sku": "CLS0186-PINK-M"}).json()["items"][0]
    assert v["stock_value_paise"] == 20 * 45000
    assert r.json()["result"]["opening_lines_without_cost"] == r.json()["result"]["opening_stock_lines"] - 1
