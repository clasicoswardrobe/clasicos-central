"""Product page texts (docs/product-page-design.md, R-1): written once by the owner, read by everyone."""

from sqlalchemy import select

from app.db import tx
from app.tables import audit_events


def test_the_owner_writes_the_product_page_texts_and_staff_read_them(owner, staff):
    assert owner.get("/shop-settings").json() == {"shipping": None, "returns": None, "disclaimer": None}
    r = owner.put(
        "/shop-settings",
        {"shipping": "  Ships in 1–3 days.\nDelivery 5–10 days. ", "returns": "Damaged only", "disclaimer": ""},
    )
    assert r.status_code == 200, r.text
    assert r.json() == {
        "shipping": "Ships in 1–3 days.\nDelivery 5–10 days.",
        "returns": "Damaged only",
        "disclaimer": None,
    }
    assert staff.get("/shop-settings").json()["returns"] == "Damaged only"
    assert staff.put("/shop-settings", {"returns": "Any"}).status_code == 403
    # Clearing a text removes it; only real changes are logged
    assert (
        owner.put("/shop-settings", {"shipping": "Ships in 1–3 days.\nDelivery 5–10 days.", "returns": None}).json()[
            "returns"
        ]
        is None
    )
    with tx() as conn:
        logged = [
            r.details["fields"]
            for r in conn.execute(
                select(audit_events.c.details).where(audit_events.c.action == "shop_settings.updated")
            )
        ]
    assert sorted(map(sorted, logged)) == [["returns"], ["returns", "shipping"]]
    assert owner.put("/shop-settings", {"returns": "x" * 2001}).status_code == 422
