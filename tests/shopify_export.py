"""Made-up Shopify orders exports in the real export's layout (79 columns, the order's details on its first row).

All names, emails, phones and addresses here are invented. ``tests/fixtures/shopify_orders_export.csv`` is written
from ``standard_export()``; rebuild it with ``uv run python -m tests.shopify_export``.
"""

import csv
import io
from pathlib import Path

HEADER = [
    "Name",
    "Email",
    "Financial Status",
    "Paid at",
    "Fulfillment Status",
    "Fulfilled at",
    "Accepts Marketing",
    "Currency",
    "Subtotal",
    "Shipping",
    "Taxes",
    "Total",
    "Discount Code",
    "Discount Amount",
    "Shipping Method",
    "Created at",
    "Lineitem quantity",
    "Lineitem name",
    "Lineitem price",
    "Lineitem compare at price",
    "Lineitem sku",
    "Lineitem requires shipping",
    "Lineitem taxable",
    "Lineitem fulfillment status",
    "Billing Name",
    "Billing Street",
    "Billing Address1",
    "Billing Address2",
    "Billing Company",
    "Billing City",
    "Billing Zip",
    "Billing Province",
    "Billing Country",
    "Billing Phone",
    "Shipping Name",
    "Shipping Street",
    "Shipping Address1",
    "Shipping Address2",
    "Shipping Company",
    "Shipping City",
    "Shipping Zip",
    "Shipping Province",
    "Shipping Country",
    "Shipping Phone",
    "Notes",
    "Note Attributes",
    "Cancelled at",
    "Payment Method",
    "Payment Reference",
    "Refunded Amount",
    "Vendor",
    "Outstanding Balance",
    "Employee",
    "Location",
    "Device ID",
    "Id",
    "Tags",
    "Risk Level",
    "Source",
    "Lineitem discount",
    "Tax 1 Name",
    "Tax 1 Value",
    "Tax 2 Name",
    "Tax 2 Value",
    "Tax 3 Name",
    "Tax 3 Value",
    "Tax 4 Name",
    "Tax 4 Value",
    "Tax 5 Name",
    "Tax 5 Value",
    "Phone",
    "Receipt Number",
    "Duties",
    "Billing Province Name",
    "Shipping Province Name",
    "Payment ID",
    "Payment Terms Name",
    "Next Payment Due At",
    "Payment References",
]
assert len(HEADER) == 79

# Invented personal details. Tests check that none of these is ever stored.
PERSONAL = {
    "Email": "priya.test@example.com",
    "Billing Name": "Priya Testcustomer",
    "Billing Street": "12 Test Lane",
    "Billing Address1": "12 Test Lane",
    "Billing Zip": "695001",
    "Billing Phone": "+919000012345",
    "Shipping Name": "Priya Testcustomer",
    "Shipping Street": "12 Test Lane",
    "Shipping Address1": "12 Test Lane",
    "Shipping Zip": "695001",
    "Shipping Phone": "+919000012345",
    "Payment Reference": "pay_TESTREF0001",
    "Payment ID": "pay_TESTREF0001",
    "Payment References": "pay_TESTREF0001",
    "Notes": "Please call before delivery",
}

STATES = {"Kerala": "KL", "Tamil Nadu": "TN", "Karnataka": "KA"}


def item(line_name, price="699.00", qty=1, sku="", status="fulfilled", line_disc="0.00"):
    return {"line_name": line_name, "price": price, "qty": qty, "sku": sku, "status": status, "line_disc": line_disc}


def order(
    name,
    items,
    *,
    created="2026-11-01 10:15:00 +0530",
    fulfilled="2026-11-04 13:56:55 +0530",
    discount="0.00",
    shipping="0.00",
    taxes="0.00",
    refunded="0.00",
    currency="INR",
    country="IN",
    state="Kerala",
    city="Thiruvananthapuram",
    subtotal=None,
    cancelled="",
    financial="paid",
) -> list[dict]:
    """One order's rows, the order columns on the first row only, as Shopify writes them."""
    from decimal import Decimal

    gross = sum(Decimal(i["price"]) * i["qty"] for i in items)
    sub = subtotal if subtotal is not None else f"{gross - Decimal(discount):.2f}"
    shipped = [i for i in items if i["status"] == "fulfilled"]
    rows = []
    for n, i in enumerate(items):
        r = dict.fromkeys(HEADER, "")
        r.update(
            {
                "Name": name,
                "Created at": created,
                "Lineitem quantity": str(i["qty"]),
                "Lineitem name": i["line_name"],
                "Lineitem price": i["price"],
                "Lineitem sku": i["sku"],
                "Lineitem requires shipping": "true",
                "Lineitem taxable": "false",
                "Lineitem fulfillment status": i["status"],
                "Vendor": "Clasicos",
                "Lineitem discount": i["line_disc"],
                "Email": PERSONAL["Email"],
            }
        )
        if n == 0:
            r.update(PERSONAL)
            r.update(
                {
                    "Financial Status": financial,
                    "Paid at": created,
                    "Fulfillment Status": "fulfilled"
                    if len(shipped) == len(items)
                    else ("partial" if shipped else "unfulfilled"),
                    "Fulfilled at": fulfilled if shipped else "",
                    "Accepts Marketing": "no",
                    "Currency": currency,
                    "Subtotal": sub,
                    "Shipping": shipping,
                    "Taxes": taxes,
                    "Total": f"{Decimal(sub) + Decimal(shipping) + Decimal(taxes):.2f}",
                    "Discount Amount": discount,
                    "Shipping Method": "Standard",
                    "Billing City": city,
                    "Billing Province": STATES.get(state, ""),
                    "Billing Country": country,
                    "Shipping City": city,
                    "Shipping Province": STATES.get(state, ""),
                    "Shipping Country": country,
                    "Cancelled at": cancelled,
                    "Payment Method": "01 Cards, UPI, NB, Wallets by Razorpay",
                    "Refunded Amount": refunded,
                    "Outstanding Balance": "0.00",
                    "Id": "1899000000" + "".join(ch for ch in name if ch.isdigit()),
                    "Risk Level": "Low",
                    "Source": "web",
                    "Tax 1 Name": "IGST 18%",
                    "Tax 1 Value": taxes,
                    "Billing Province Name": state,
                    "Shipping Province Name": state,
                }
            )
        rows.append(r)
    return rows


def to_csv(*orders: list[dict]) -> bytes:
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=HEADER, lineterminator="\n")
    w.writeheader()
    for o in orders:
        w.writerows(o)
    return out.getvalue().encode("utf-8")


LAVENDER_L = "Kantha cotton coord set - CLS0170 - lavender / L"
LAVENDER_XXL = "Kantha cotton coord set - CLS0170 - lavender / XXL"
BLUE_XXL = "Kantha cotton coord set - CLS0170 - Royal blue / XXL"
NET_COTTA = "Net Cotta Kurti with Yoke Heavy Embroidery - White / M"


def standard_export() -> bytes:
    """The fixture: a one-item order, a two-item order with an order discount, an order cancelled before shipping,
    an item whose name has no product code, and a partly shipped order."""
    return to_csv(
        order("CLS2001", [item(LAVENDER_L)]),
        order(
            "CLS2002",
            [item(LAVENDER_XXL), item(BLUE_XXL)],
            discount="139.80",
            state="Tamil Nadu",
            city="Kottaiyur",
            created="2026-11-04 09:08:41 +0530",
            fulfilled="2026-11-05 14:30:58 +0530",
        ),
        order(
            "CLS2003",
            [item("Test product - TS01 - S", price="1.00", status="pending")],
            cancelled="2026-11-08 22:32:34 +0530",
            refunded="1.00",
            financial="refunded",
        ),
        order(
            "CLS2004",
            [item(NET_COTTA, price="550.00")],
            created="2026-11-06 08:00:00 +0530",
            fulfilled="2026-11-07 11:00:00 +0530",
        ),
        order(
            "CLS2005",
            [item(LAVENDER_L), item(BLUE_XXL, status="pending")],
            created="2026-11-09 08:00:00 +0530",
            fulfilled="2026-11-10 11:00:00 +0530",
        ),
    )


FIXTURE = Path(__file__).parent / "fixtures" / "shopify_orders_export.csv"

if __name__ == "__main__":
    FIXTURE.write_bytes(standard_export())
    print(f"wrote {FIXTURE}")
