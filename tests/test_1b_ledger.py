"""Phase 1b increment 1: sales ledger from invoices and credit notes.

Spec 11.1 items 1 (ledger equals invoices) and 2 (FIFO and cost), plus cancellation (decision A), the discount
line (B), the backfill (C) and the damaged return (D).
"""

import random
import uuid
from datetime import date

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.exc import DBAPIError

from app.config import get_settings
from app.core.fy import today_ist
from app.db import tx
from app.jobs import tasks
from app.tables import alerts, invoice_lines, sales_ledger
from tests.helpers import invoice, product, purchase, variant

REASON = "size_issue"


def _rows(**where) -> list[dict]:
    q = select(sales_ledger)
    for k, val in where.items():
        q = q.where(sales_ledger.c[k] == val)
    with tx() as conn:
        return [dict(r._mapping) for r in conn.execute(q.order_by(sales_ledger.c.source_ref))]


def _by_ref() -> dict[str, dict]:
    return {r["source_ref"]: r for r in _rows()}


def _credit(owner, inv_id, lines) -> dict:
    r = owner.post(f"/invoices/{inv_id}/credit-notes", {"lines": lines}, idem=True)
    assert r.status_code == 201, r.text
    return r.json()


def _stocked(owner, price=105000, cost=46000, qty=10) -> dict:
    v = variant(owner, price=price)
    purchase(owner, [(v["id"], qty, cost)])
    return v


def test_sale_rows_match_invoice_lines(owner):
    v1 = _stocked(owner, 105000, 46000)
    v2 = _stocked(owner, 52500, 21000)
    inv = invoice(owner, [(v1["id"], 2, None), (v2["id"], 1, None)], discount_paise=5000)
    rows = _by_ref()
    assert set(rows) == {f"{inv['invoice_number']}/1", f"{inv['invoice_number']}/2"}
    for ln in inv["lines"]:
        r = rows[f"{inv['invoice_number']}/{ln['line_no']}"]
        assert r["source"] == "invoice" and r["invoice_line_id"] == uuid.UUID(ln["id"])
        assert str(r["qty"]) == ln["qty"]
        assert r["sale_taxable_paise"] == ln["taxable_paise"]  # net of GST and discounts (D1)
        assert r["cogs_paise"] == ln["cost_paise"]  # FIFO cost of the line (11.1 item 2)
        assert r["cogs_basis"] == "fifo_batch" and r["returns_cost_paise"] == 0
        assert r["sale_date"] == today_ist() and r["channel"] == "store" and not r["return_flag"]
        assert r["sku_snapshot"] == ln["sku_snapshot"]
        assert r["delivery_state_code"] is None  # walk-in sale
    assert sum(r["sale_taxable_paise"] for r in rows.values()) == inv["taxable_paise"]


def test_fifo_cost_across_two_batches(owner):
    v = variant(owner, price=105000)
    purchase(owner, [(v["id"], 1, 46000)])
    purchase(owner, [(v["id"], 5, 42000)])
    inv = invoice(owner, [(v["id"], 3, None)])
    (row,) = _rows(source_ref=f"{inv['invoice_number']}/1")
    assert row["cogs_paise"] == 46000 + 2 * 42000 == inv["lines"][0]["cost_paise"]


def test_delivery_state_only_for_delivery_sales(owner):
    v = _stocked(owner)
    walk_in = invoice(owner, [(v["id"], 1, None)])
    cod = invoice(owner, [(v["id"], 1, None)], payment_type="cod", place_of_supply_state="29")
    online = invoice(
        owner, [(v["id"], 1, None)], channel="online_other", place_of_supply_state="32", payment_type="upi"
    )
    rows = _by_ref()
    assert rows[f"{walk_in['invoice_number']}/1"]["delivery_state_code"] is None
    assert rows[f"{cod['invoice_number']}/1"]["delivery_state_code"] == "29"
    assert rows[f"{online['invoice_number']}/1"]["delivery_state_code"] == "32"
    assert rows[f"{online['invoice_number']}/1"]["channel"] == "online_other"
    assert rows[f"{online['invoice_number']}/1"]["delivery_city"] is None


def test_cancel_writes_reversing_rows(owner):
    v = _stocked(owner)
    inv = invoice(owner, [(v["id"], 2, None)])
    r = owner.post(f"/invoices/{inv['id']}/cancel", {"reason": "customer left"})
    assert r.status_code == 200, r.text
    rows = _by_ref()
    sale, rev = rows[f"{inv['invoice_number']}/1"], rows[f"CANCEL/{inv['invoice_number']}/1"]
    assert rev["sale_date"] == today_ist()
    assert rev["qty"] == -sale["qty"] and rev["sale_taxable_paise"] == -sale["sale_taxable_paise"]
    assert rev["cogs_paise"] == -sale["cogs_paise"] and not rev["return_flag"]
    assert rev["invoice_line_id"] == sale["invoice_line_id"]
    # The original row stays (append-only); the two net to zero.
    assert sum(x["sale_taxable_paise"] for x in rows.values()) == 0


def test_resellable_return_restores_cost(owner):
    v = _stocked(owner, 105000, 46000)
    inv = invoice(owner, [(v["id"], 3, None)])
    line = inv["lines"][0]
    cn = _credit(
        owner, inv["id"], [{"invoice_line_id": line["id"], "qty": "1", "resellable": True, "reason_code": REASON}]
    )
    cnl = cn["lines"][0]
    (row,) = _rows(source_ref=f"{cn['credit_note_number']}/{cnl['id']}")
    assert row["qty"] == -1 and row["sale_taxable_paise"] == -cnl["taxable_paise"]
    assert row["cogs_paise"] == -cnl["cost_paise"] == -46000 and row["returns_cost_paise"] == 0
    assert row["return_flag"] and row["resellable"] is True and row["return_reason_code"] == REASON
    assert row["sale_date"] == today_ist() and str(row["invoice_line_id"]) == line["id"]


def test_damaged_return_is_a_loss_not_a_cost_back(owner):
    v = _stocked(owner, 105000, 46000)
    inv = invoice(owner, [(v["id"], 2, None)])
    cn = _credit(
        owner,
        inv["id"],
        [{"invoice_line_id": inv["lines"][0]["id"], "qty": "1", "resellable": False, "reason_code": "defective"}],
    )
    cnl = cn["lines"][0]
    (row,) = _rows(source_ref=f"{cn['credit_note_number']}/{cnl['id']}")
    assert row["qty"] == -1 and row["sale_taxable_paise"] == -cnl["taxable_paise"]
    assert row["cogs_paise"] == 0  # cost not added back (decision D)
    assert row["returns_cost_paise"] == 46000  # the batch cost, a loss on the return date
    assert row["return_flag"] and row["resellable"] is False and row["return_reason_code"] == "defective"


def test_discount_line_row(owner):
    v = _stocked(owner)
    inv = invoice(owner, [(v["id"], 1, None)])
    cn = _credit(
        owner,
        inv["id"],
        [{"invoice_line_id": inv["lines"][0]["id"], "discount_paise": 10500, "reason_code": "not_as_described"}],
    )
    cnl = cn["lines"][0]
    (row,) = _rows(source_ref=f"{cn['credit_note_number']}/{cnl['id']}")
    assert row["qty"] == 0 and row["sale_taxable_paise"] == -cnl["taxable_paise"] == -10000
    assert row["cogs_paise"] == 0 and row["returns_cost_paise"] == 0
    assert row["return_flag"] is False and row["return_reason_code"] is None and row["resellable"] is None


def test_credit_note_preview_writes_no_rows(owner):
    v = _stocked(owner)
    inv = invoice(owner, [(v["id"], 1, None)])
    r = owner.post(
        f"/invoices/{inv['id']}/credit-notes/preview",
        {"lines": [{"invoice_line_id": inv["lines"][0]["id"], "qty": "1", "resellable": True, "reason_code": REASON}]},
    )
    assert r.status_code == 200, r.text
    assert len(_rows()) == 1


def test_random_invoices_and_credit_notes_add_up(owner):
    """11.1 item 1: for random invoices and credit notes, ledger rows sum to the document totals."""
    rnd = random.Random(1906)
    vs = [_stocked(owner, rnd.choice([52500, 105000, 262500, 315000]), rnd.randint(10000, 90000), 40) for _ in range(4)]
    invs, cns = [], []
    for _ in range(8):
        picks = rnd.sample(vs, rnd.randint(1, 3))
        inv = invoice(
            owner, [(p["id"], rnd.randint(1, 3), None) for p in picks], discount_paise=rnd.choice([0, 0, 1000, 7500])
        )
        invs.append(inv)
        ln = rnd.choice(inv["lines"])
        if rnd.random() < 0.7:
            body = (
                {"invoice_line_id": ln["id"], "qty": "1", "resellable": rnd.random() < 0.6, "reason_code": REASON}
                if rnd.random() < 0.7
                else {"invoice_line_id": ln["id"], "discount_paise": 2000, "reason_code": "other"}
            )
            cns.append(_credit(owner, inv["id"], [body]))
    rows = _rows()
    for inv in invs:
        mine = [r for r in rows if r["source_ref"].startswith(inv["invoice_number"] + "/")]
        assert len(mine) == len(inv["lines"])
        assert sum(r["sale_taxable_paise"] for r in mine) == inv["taxable_paise"]
        assert sum(r["cogs_paise"] for r in mine) == sum(ln["cost_paise"] for ln in inv["lines"])
    for cn in cns:
        mine = [r for r in rows if r["source_ref"].startswith(cn["credit_note_number"] + "/")]
        assert len(mine) == len(cn["lines"])
        assert sum(r["sale_taxable_paise"] for r in mine) == -cn["taxable_paise"]
        for cnl in cn["lines"]:
            (r,) = [r for r in mine if r["source_ref"].endswith(cnl["id"])]
            restored = cnl["kind"] == "return" and cnl["resellable"]
            assert r["cogs_paise"] == (-cnl["cost_paise"] if restored else 0)
    assert tasks.ledger_check() == {"row_problems": 0, "total_problems": 0}


def test_invoice_rows_are_append_only_import_rows_are_not(owner):
    v = _stocked(owner)
    inv = invoice(owner, [(v["id"], 1, None)])
    with pytest.raises(DBAPIError, match="append-only"), tx() as conn:
        conn.execute(update(sales_ledger).values(cogs_paise=1))
    with pytest.raises(DBAPIError, match="append-only"), tx() as conn:
        conn.execute(sales_ledger.delete())
    with tx() as conn:
        conn.execute(
            insert(sales_ledger).values(
                source="import",
                source_ref="CLS1900/1",
                channel="shopify",
                sale_date=date(2026, 12, 1),
                qty=1,
                sale_taxable_paise=100000,
                cogs_basis="unknown",
            )
        )
        n = conn.execute(
            update(sales_ledger)
            .where(sales_ledger.c.source == "import")
            .values(cogs_paise=46000, cogs_basis="sku_cost")
        ).rowcount
    assert n == 1
    assert _rows(source_ref=f"{inv['invoice_number']}/1")[0]["cogs_paise"] == inv["lines"][0]["cost_paise"]


def test_ledger_check_finds_problems_and_clears(owner):
    v = _stocked(owner)
    inv = invoice(owner, [(v["id"], 2, None)])
    assert tasks.ledger_check() == {"row_problems": 0, "total_problems": 0}
    line_id = _rows()[0]["invoice_line_id"]
    with tx() as conn:  # a stray row the documents do not explain
        conn.execute(
            insert(sales_ledger).values(
                source="invoice",
                source_ref=f"{inv['invoice_number']}/9",
                invoice_line_id=line_id,
                channel="store",
                sale_date=today_ist(),
                qty=1,
                sale_taxable_paise=1,
                cogs_basis="fifo_batch",
            )
        )
    assert tasks.ledger_check() == {"row_problems": 1, "total_problems": 1}
    with tx() as conn:
        a = conn.execute(select(alerts).where(alerts.c.alert_key == "ledger_mismatch")).one()
        assert a.alert_type == "system_check" and a.status == "open"
        assert a.payload["rows"] == [{"source_ref": f"{inv['invoice_number']}/9", "problem": "unexpected"}]
        conn.execute(text("ALTER TABLE sales_ledger DISABLE TRIGGER sales_ledger_invoice_rows_append_only"))
        conn.execute(sales_ledger.delete().where(sales_ledger.c.source_ref == f"{inv['invoice_number']}/9"))
        conn.execute(text("ALTER TABLE sales_ledger ENABLE TRIGGER sales_ledger_invoice_rows_append_only"))
    assert tasks.ledger_check() == {"row_problems": 0, "total_problems": 0}
    with tx() as conn:
        assert (
            conn.execute(select(alerts.c.status).where(alerts.c.alert_key == "ledger_mismatch")).scalar() == "cleared"
        )


def test_ledger_check_finds_a_changed_amount(owner):
    v = _stocked(owner)
    inv = invoice(owner, [(v["id"], 1, None)])
    with tx() as conn:  # a line whose ledger row no longer agrees with it
        conn.execute(update(invoice_lines).values(cost_paise=invoice_lines.c.cost_paise + 1))
    out = tasks.ledger_check()
    assert out == {"row_problems": 1, "total_problems": 0}
    with tx() as conn:
        payload = conn.execute(select(alerts.c.payload).where(alerts.c.alert_key == "ledger_mismatch")).scalar()
    assert payload["rows"] == [{"source_ref": f"{inv['invoice_number']}/1", "problem": "differs"}]


def _alembic() -> Config:
    cfg = Config("alembic.ini")
    cfg.attributes["url"] = get_settings().test_database_url
    return cfg


def test_backfill_matches_live_rows(owner):
    """Decision C: data made before migration 0006 gets exactly the rows the live code writes."""
    p = product(owner, variants=[{"price": 105000}, {"price": 315000}])
    a, b = (x["id"] for x in p["variants"])
    purchase(owner, [(a, 10, 46000), (b, 5, 150000)])
    inv1 = invoice(owner, [(a, 2, None), (b, 1, None)], discount_paise=2500)
    inv2 = invoice(owner, [(a, 1, None)], payment_type="cod", place_of_supply_state="29")
    inv3 = invoice(owner, [(b, 1, None)])
    _credit(
        owner,
        inv1["id"],
        [
            {"invoice_line_id": inv1["lines"][0]["id"], "qty": "1", "resellable": True, "reason_code": REASON},
            {"invoice_line_id": inv1["lines"][1]["id"], "qty": "1", "resellable": False, "reason_code": "defective"},
        ],
    )
    _credit(
        owner, inv2["id"], [{"invoice_line_id": inv2["lines"][0]["id"], "discount_paise": 5000, "reason_code": "other"}]
    )
    assert owner.post(f"/invoices/{inv3['id']}/cancel", {"reason": "duplicate bill"}).status_code == 200

    skip = {"id", "created_at", "updated_at"}
    live = sorted(({k: v for k, v in r.items() if k not in skip} for r in _rows()), key=lambda r: r["source_ref"])
    assert len(live) == 4 + 3 + 1  # sale lines, credit-note lines, cancellation

    cfg = _alembic()
    try:
        command.downgrade(cfg, "0005")  # drops sales_ledger, keeps the documents
    finally:
        command.upgrade(cfg, "head")  # recreates it and runs the backfill
    backfilled = sorted(({k: v for k, v in r.items() if k not in skip} for r in _rows()), key=lambda r: r["source_ref"])
    assert backfilled == live
    with tx() as conn:
        assert conn.execute(select(func.count()).select_from(sales_ledger)).scalar() == len(live)
    assert tasks.ledger_check() == {"row_problems": 0, "total_problems": 0}
