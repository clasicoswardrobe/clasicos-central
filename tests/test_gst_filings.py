"""GST filings (docs/gst-filings-design.md, G-1 to G-8): monthly entries, the late-fee expense, documents that are
replaced but never deleted, and the challan number passing the card-number guard."""

import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError

from app.core.fy import financial_year, today_ist
from app.db import tx
from app.tables import audit_events, expense_categories, expenses, gst_filing_documents, gst_filings

PDF = b"%PDF-1.4 made-up return\n"


def _months():
    """Last month (the one filed this month) and this month, as (period text, first day)."""
    this = today_ist().replace(day=1)
    last = (this - timedelta(days=1)).replace(day=1)
    return (last.strftime("%Y-%m"), last), (this.strftime("%Y-%m"), this)


def _body(period, **kw):
    filed = today_ist()
    return {
        "period": period,
        "gstr1_filed_on": filed.isoformat(),
        "gstr1_arn": "aa3212260123456",
        "gstr3b_filed_on": filed.isoformat(),
        "gstr3b_arn": "AA3212260654321",
        "tax_paid_paise": 150000,
        "paid_on": filed.isoformat(),
        "challan_number": "26123200012345",
        **kw,
    }


def _create(owner, body, expect=201):
    r = owner.post("/gst-filings", body, idem=True)
    assert r.status_code == expect, r.text
    return r.json()


def _upload(owner, period, kind="gstr3b", data=PDF, name="gstr3b.pdf", ctype="application/pdf", key=None):
    return owner.c.post(
        f"/api/v1/gst-filings/{period}/documents",
        headers={**owner.h, "Idempotency-Key": key or str(uuid.uuid4())},
        data={"kind": kind},
        files={"file": (name, data, ctype)},
    )


def _replace(owner, period, doc_id, reason="Wrong month's PDF", data=PDF + b"v2"):
    return owner.c.post(
        f"/api/v1/gst-filings/{period}/documents/{doc_id}/replace",
        headers={**owner.h, "Idempotency-Key": str(uuid.uuid4())},
        data={"reason": reason},
        files={"file": ("gstr3b-fixed.pdf", data, "application/pdf")},
    )


def _late_fee_expenses():
    with tx() as conn:
        return conn.execute(
            select(expenses, expense_categories.c.name, expense_categories.c.system_code)
            .join(expense_categories, expense_categories.c.id == expenses.c.category_id)
            .where(expense_categories.c.system_code == "gst_late_fee")
        ).all()


def test_a_month_is_recorded_once_and_the_year_shows_its_status(owner):
    (last, _), _this = _months()
    f = _create(owner, _body(last, cgst_paise=75000, sgst_paise=75000))
    assert f["status"] == "filed" and f["period"] == last
    assert f["gstr1_arn"] == "AA3212260123456"  # tidied to capitals
    assert f["late_fee_expense_id"] is None and f["documents"] == []

    again = _create(owner, _body(last), expect=409)
    assert "already recorded" in again["error"]["message"]

    y = owner.get("/gst-filings", params={"fy": financial_year(date.fromisoformat(last + "-01"))}).json()
    assert len(y["months"]) == 12 and y["months"][0]["period"].endswith("-04")
    m = next(x for x in y["months"] if x["period"] == last)
    assert m["status"] == "filed" and m["tax_paid_paise"] == 150000 and m["documents_count"] == 0
    assert all(x["status"] == "not_recorded" for x in y["months"] if x["period"] != last)
    assert owner.get(f"/gst-filings/{last}").json()["filing"]["id"] == f["id"]


def test_saving_twice_saves_once(owner):
    (last, _), _ = _months()
    key = str(uuid.uuid4())
    a = owner.post("/gst-filings", _body(last), idem=key)
    b = owner.post("/gst-filings", _body(last), idem=key)
    assert a.status_code == 201 and b.status_code == 200 and a.json()["id"] == b.json()["id"]


def test_partly_filed_and_entered_but_not_filed(owner):
    (last, _), (this, _) = _months()
    p = _create(owner, _body(last, gstr3b_filed_on=None, gstr3b_arn=None))
    assert p["status"] == "partly_filed"
    n = _create(owner, {"period": this})
    assert n["status"] == "not_filed" and n["tax_paid_paise"] == 0


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"cgst_paise": 70000, "sgst_paise": 70000}, "cgst_paise"),  # split does not add up
        ({"paid_on": None}, "paid_on"),  # tax paid with no payment date
        ({"gstr1_filed_on": None}, "gstr1_filed_on"),  # an ARN with no filed date
        ({"gstr3b_filed_on": (today_ist() + timedelta(days=1)).isoformat()}, "gstr3b_filed_on"),  # after today
    ],
)
def test_entries_that_do_not_hang_together_are_refused(owner, change, field):
    (last, _), _ = _months()
    r = owner.post("/gst-filings", _body(last, **change), idem=True)
    assert r.status_code == 422, r.text
    assert r.json()["error"]["details"][0]["field"] == field


def test_dates_before_the_month_and_months_not_started_are_refused(owner):
    (last, start), _ = _months()
    early = (start - timedelta(days=1)).isoformat()
    r = owner.post("/gst-filings", _body(last, paid_on=early), idem=True)
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "paid_on"
    nxt = (today_ist().replace(day=28) + timedelta(days=5)).strftime("%Y-%m")
    r = owner.post("/gst-filings", {"period": nxt}, idem=True)
    assert r.status_code == 422 and "not started" in r.json()["error"]["message"]


def test_late_fee_becomes_an_expense_in_the_tagged_category_and_follows_changes(owner):
    (last, _), _ = _months()
    # The owner's own category, made before the tag existed, is found by its name and tagged (G-4).
    r = owner.post("/expense-categories", {"name": "GST late fee and interest"})
    assert r.status_code == 201, r.text
    mine = r.json()["id"]

    f = _create(owner, _body(last, late_fee_paise=5000))
    rows = _late_fee_expenses()
    assert len(rows) == 1
    e = rows[0]
    assert str(e.category_id) == mine and e.system_code == "gst_late_fee"
    assert e.amount_paise == 5000 and e.total_paise == 5000 and e.gst_paise == 0 and e.scope == "business"
    assert e.expense_date == today_ist() and str(e.id) == f["late_fee_expense_id"]
    assert date.fromisoformat(last + "-01").strftime("%B %Y") in e.notes

    # Renaming the category does not break the link.
    assert owner.patch(f"/expense-categories/{mine}", {"name": "Late fees (GST)"}).status_code == 200

    body = {k: x for k, x in _body(last, late_fee_paise=7500).items() if k != "period"}
    assert owner.patch(f"/gst-filings/{last}", body).status_code == 422  # a reason is required
    r = owner.patch(f"/gst-filings/{last}", {**body, "reason": "Interest was higher"})
    assert r.status_code == 200, r.text
    rows = _late_fee_expenses()
    assert len(rows) == 1 and rows[0].amount_paise == 7500 and rows[0].total_paise == 7500
    with tx() as conn:
        actions = [a.action for a in conn.execute(select(audit_events))]
        upd = conn.execute(select(audit_events.c.details).where(audit_events.c.action == "expense.updated")).scalar()
    assert "expense.created_from_gst_filing" in actions and "gst_filing.updated" in actions
    assert "Interest was higher" in upd["reason"]

    r = owner.patch(f"/gst-filings/{last}", {**body, "late_fee_paise": 0, "reason": "No fee after all"})
    assert r.status_code == 409 and "Correct it in Expenses" in r.json()["error"]["message"]


def test_late_fee_category_is_made_when_there_is_none(owner):
    (last, _), _ = _months()
    _create(owner, _body(last, late_fee_paise=2000))
    rows = _late_fee_expenses()
    assert len(rows) == 1 and rows[0].name == "GST late fee and interest" and rows[0].amount_paise == 2000


def test_a_late_fee_added_later_creates_the_expense(owner):
    (last, _), _ = _months()
    _create(owner, _body(last))
    assert _late_fee_expenses() == []
    body = {k: x for k, x in _body(last, late_fee_paise=3000).items() if k != "period"}
    r = owner.patch(f"/gst-filings/{last}", {**body, "reason": "Late fee charged"})
    assert r.status_code == 200 and r.json()["late_fee_expense_id"] is not None
    assert [e.amount_paise for e in _late_fee_expenses()] == [3000]


def test_documents_are_labelled_replaced_with_a_reason_and_kept(owner):
    (last, _), _ = _months()
    _create(owner, _body(last))
    r = _upload(owner, last, kind="gstr3b")
    assert r.status_code == 201, r.text
    doc = r.json()["documents"][0]
    assert doc["kind"] == "gstr3b" and doc["file_name"] == "gstr3b.pdf" and doc["replaced_by_id"] is None
    assert (
        _upload(owner, last, kind="challan", name="challan.png", data=b"\x89PNG made up", ctype="image/png").status_code
        == 201
    )

    assert _upload(owner, last, kind="gstr9").status_code == 422
    assert _upload(owner, last, data=b"plain text", name="a.txt", ctype="text/plain").status_code == 422

    r = _replace(owner, last, doc["id"], reason=" ")
    assert r.status_code == 422
    r = _replace(owner, last, doc["id"])
    assert r.status_code == 201, r.text
    docs = r.json()["documents"]
    old = next(d for d in docs if d["id"] == doc["id"])
    new = next(d for d in docs if d["id"] == old["replaced_by_id"])
    assert old["replaced_reason"] == "Wrong month's PDF" and new["kind"] == "gstr3b" and new["replaced_by_id"] is None
    assert _replace(owner, last, doc["id"]).status_code == 409  # already replaced

    # The old file can still be downloaded, unchanged.
    got = owner.get(f"/attachments/{old['attachment_id']}")
    assert got.status_code == 200 and got.content == PDF
    m = next(
        x
        for x in owner.get("/gst-filings", params={"fy": financial_year(date.fromisoformat(last + "-01"))}).json()[
            "months"
        ]
        if x["period"] == last
    )
    assert m["documents_count"] == 2  # current files only


def test_document_needs_a_recorded_month(owner):
    (last, _), _ = _months()
    assert _upload(owner, last).status_code == 404


def test_nothing_is_deleted(owner):
    (last, _), _ = _months()
    f = _create(owner, _body(last))
    _upload(owner, last)
    for table in (gst_filing_documents, gst_filings):
        with pytest.raises(DBAPIError), tx() as conn:
            conn.execute(delete(table).where(text("true")))
    assert owner.get(f"/gst-filings/{last}").json()["filing"]["id"] == f["id"]


def test_challan_number_passes_the_card_guard_but_cards_do_not(owner):
    (last, _), _ = _months()
    # 14 digits that pass the Luhn test, as a CPIN can by chance.
    assert _create(owner, _body(last, challan_number="40000000000002"))["challan_number"] == "40000000000002"
    r = owner.post("/gst-filings", _body(last, notes="paid by card 4111111111111111"), idem=True)
    assert r.status_code == 422 and "card" in r.json()["error"]["message"].lower()
    r = owner.post("/gst-filings", _body(last, challan_number="4111111111111111"), idem=True)
    assert r.status_code == 422  # not the CPIN or CIN format, so still checked
