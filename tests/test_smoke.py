from tests.helpers import invoice, purchase, variant, balance


def test_health(client):
    assert client.get("/api/v1/health").json() == {"status": "ok", "database": "ok"}


def test_end_to_end(owner):
    v = variant(owner, price=105000)
    purchase(owner, [(v["id"], 10, 50000)])
    assert balance(owner, v["id"]) == "10.000"
    inv = invoice(owner, [(v["id"], 2, None)])
    assert inv["invoice_number"].startswith("INV-")
    assert inv["total_paise"] == 210000
    assert balance(owner, v["id"]) == "8.000"
    pdf = owner.get(f"/invoices/{inv['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
