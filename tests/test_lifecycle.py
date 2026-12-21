"""12.1 items 5 (cancellation), 7 (credit notes), 8 (COD)."""
from sqlalchemy import select

from app.db import tx
from app.tables import batches, stock_movements
from tests.helpers import balance, invoice, loc, purchase, variant


def _cn(api, inv_id, lines, expect=201):
    r = api.post(f"/invoices/{inv_id}/credit-notes", {"lines": lines}, idem=True)
    assert r.status_code == expect, r.text
    return r.json()


def test_cancel_keeps_number_restores_batches_and_only_once(owner):
    v = variant(owner)
    purchase(owner, [(v["id"], 2, 40000)])
    purchase(owner, [(v["id"], 2, 60000)])
    inv = invoice(owner, [(v["id"], 3, None)])
    r = owner.post(f"/invoices/{inv['id']}/cancel", {"reason": "customer cancelled at counter"})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["status"] == "cancelled" and c["invoice_number"] == inv["invoice_number"]
    assert balance(owner, v["id"]) == "4.000"
    with tx() as conn:
        rem = sorted(conn.execute(select(batches.c.unit_cost_paise, batches.c.qty_remaining)
                                  .where(batches.c.variant_id == v["id"])).all())
        rev = conn.execute(select(stock_movements).where(stock_movements.c.movement_type == "cancel_reversal")).fetchall()
    assert [(c, str(q)) for c, q in rem] == [(40000, "2.000"), (60000, "2.000")]
    assert len(rev) == 2
    again = owner.post(f"/invoices/{inv['id']}/cancel", {"reason": "again"})
    assert again.status_code == 409
    # Cancelled invoices cannot be paid or returned
    assert owner.post(f"/invoices/{inv['id']}/payment", {"payment_status": "cod_remitted"}).status_code == 409
    _cn(owner, inv["id"], [{"invoice_line_id": inv["lines"][0]["id"], "qty": "1", "resellable": True,
                            "reason_code": "other"}], expect=409)
    # The next invoice gets the next number; the cancelled one is never reused
    nxt = invoice(owner, [(v["id"], 1, None)])
    assert int(nxt["invoice_number"][-4:]) == int(inv["invoice_number"][-4:]) + 1


def test_credit_note_limits_routing_and_tax_reversal(owner):
    v = variant(owner, price=1071)
    purchase(owner, [(v["id"], 5, 500)])
    inv = invoice(owner, [(v["id"], 3, None)])
    ln = inv["lines"][0]
    # Return 1 resellable, then 1 damaged, then try 2 more (only 1 left)
    a = _cn(owner, inv["id"], [{"invoice_line_id": ln["id"], "qty": "1", "resellable": True, "reason_code": "size_issue"}])
    assert a["credit_note_number"].startswith("CN-")
    assert balance(owner, v["id"]) == "3.000"
    b = _cn(owner, inv["id"], [{"invoice_line_id": ln["id"], "qty": "1", "resellable": False,
                                "reason_code": "defective"}])
    assert balance(owner, v["id"]) == "3.000"
    assert balance(owner, v["id"], "DAMAGED") == "1.000"
    over = owner.post(f"/invoices/{inv['id']}/credit-notes", {"lines": [
        {"invoice_line_id": ln["id"], "qty": "2", "resellable": True, "reason_code": "other"}]}, idem=True)
    assert over.status_code == 409 and over.json()["error"]["details"][0]["already_returned"] == "2.000"
    c = _cn(owner, inv["id"], [{"invoice_line_id": ln["id"], "qty": "1", "resellable": True, "reason_code": "other"}])
    # Full return reverses the line's GST exactly
    total = {k: sum(x[k] for x in (a, b, c)) for k in ("taxable_paise", "cgst_paise", "sgst_paise", "igst_paise",
                                                         "total_paise")}
    assert total == {k: ln[k if k != "total_paise" else "line_total_paise"] for k in total}
    assert int(b["credit_note_number"][-4:]) == int(a["credit_note_number"][-4:]) + 1
    # Damaged return was placed at the original batch cost
    with tx() as conn:
        dmg = conn.execute(select(batches).where(batches.c.origin == "return_damaged")).first()
    assert dmg.unit_cost_paise == 500
    detail = owner.get(f"/invoices/{inv['id']}").json()
    assert detail["credited_paise"] == ln["line_total_paise"]


def test_after_sale_discount_credit_note_moves_no_stock(owner):
    v = variant(owner, price=105000)
    purchase(owner, [(v["id"], 2, 500)])
    inv = invoice(owner, [(v["id"], 1, None)])
    cn = _cn(owner, inv["id"], [{"invoice_line_id": inv["lines"][0]["id"], "discount_paise": 10500,
                                 "reason_code": "other", "reason_text": "goodwill discount"}])
    assert cn["total_paise"] == 10500 and cn["taxable_paise"] == 10000
    assert balance(owner, v["id"]) == "1.000"


def test_cod_flow(owner, staff):
    v = variant(owner)
    purchase(owner, [(v["id"], 5, 500)], location="GODOWN")
    inv = invoice(owner, [(v["id"], 2, None)], location="GODOWN", payment_type="cod", channel="online_other",
                  place_of_supply_state="32")
    assert inv["payment_status"] == "cod_pending" and inv["amount_due_paise"] == inv["total_paise"]
    assert staff.post(f"/invoices/{inv['id']}/dispatch", {}).status_code == 200
    assert staff.post(f"/invoices/{inv['id']}/payment", {"payment_status": "cod_remitted"}).status_code == 403
    # Return before remittance reduces the amount due; status stays cod_pending
    cn = _cn(owner, inv["id"], [{"invoice_line_id": inv["lines"][0]["id"], "qty": "1", "resellable": True,
                                 "reason_code": "delivery_failed"}])
    after = owner.get(f"/invoices/{inv['id']}").json()
    assert after["payment_status"] == "cod_pending"
    assert after["amount_due_paise"] == inv["total_paise"] - cn["total_paise"]
    r = owner.post(f"/invoices/{inv['id']}/payment", {"payment_status": "cod_remitted"})
    assert r.status_code == 200 and r.json()["payment_status"] == "cod_remitted"
    assert owner.post(f"/invoices/{inv['id']}/payment", {"payment_status": "cod_remitted"}).status_code == 409


def test_paid_cannot_change(owner):
    v = variant(owner)
    purchase(owner, [(v["id"], 2, 500)])
    inv = invoice(owner, [(v["id"], 1, None)])
    assert inv["payment_status"] == "paid"
    assert owner.post(f"/invoices/{inv['id']}/payment", {"payment_status": "cod_remitted"}).status_code == 409
    bad = owner.post("/invoices", {"location_id": loc(owner), "payment_type": "cash", "payment_status": "cod_pending",
                                   "lines": [{"variant_id": v["id"], "qty": "1"}]}, idem=True)
    assert bad.status_code == 422
