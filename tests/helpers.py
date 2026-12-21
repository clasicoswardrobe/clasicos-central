import uuid


def loc(api, code="STORE-1") -> str:
    return next(l["id"] for l in api.get("/locations").json()["items"] if l["code"] == code)


def category(api, code="kurti") -> dict:
    return next(c for c in api.get("/categories").json()["items"] if c["code"] == code)


def product(api, name="Blue kurti", hsn="6204", rate="5.00", cat="kurti", variants=None) -> dict:
    r = api.post("/products", {"category_id": category(api, cat)["id"], "name": name, "hsn_code": hsn, "gst_rate": rate})
    assert r.status_code == 201, r.text
    p = r.json()
    out = []
    for i, vv in enumerate(variants or [{"price": 105000}]):
        attrs = vv.get("attributes") or ({"size": f"S{i}", "colour": "blue", "sleeve_length": "3/4"}
                                          if cat == "kurti" else {"colour": f"c{i}"})
        r = api.post(f"/products/{p['id']}/variants", {
            "sku": vv.get("sku") or f"SKU-{uuid.uuid4().hex[:8]}", "attributes": attrs,
            "selling_price_paise": vv["price"], "minimum_level": vv.get("min")})
        assert r.status_code == 201, r.text
        out.append(r.json())
    p["variants"] = out
    return p


def variant(api, price=105000, **kw) -> dict:
    return product(api, variants=[{"price": price, **kw}])["variants"][0]


def supplier(api, name="Supplier A") -> str:
    r = api.post("/suppliers", {"name": name, "gstin": "32AAAAA0000A1Z5"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def purchase(api, lines, location="STORE-1", transport=0, other=0, sup=None, bill=None) -> dict:
    r = api.post("/purchases", {
        "supplier_id": sup or supplier(api), "location_id": loc(api, location),
        "bill_number": bill or f"B-{uuid.uuid4().hex[:6]}", "bill_date": "2026-12-01",
        "transport_paise": transport, "other_charges_paise": other,
        "lines": [{"variant_id": v, "qty": str(q), "unit_price_paise": c, "gst_rate": "5"} for v, q, c in lines],
    }, idem=True)
    assert r.status_code == 201, r.text
    return r.json()


def invoice(api, lines, location="STORE-1", expect=201, **extra) -> dict:
    body = {"location_id": loc(api, location), "payment_type": "cash",
            "lines": [{"variant_id": v, "qty": str(q), **({"unit_price_paise": p} if p is not None else {})}
                      for v, q, p in lines], **extra}
    r = api.post("/invoices", body, idem=True)
    assert r.status_code == expect, r.text
    return r.json()


def balance(api, variant_id, location="STORE-1") -> str:
    items = api.get("/stock", params={"location_id": loc(api, location), "variant_id": variant_id}).json()["items"]
    return items[0]["qty_on_hand"] if items else "0"
