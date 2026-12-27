"""Phase 1b increment 2: the import framework.

Spec 11.1 item 3 (an import is never counted twice) and item 14 (no personal data kept), plus the chunked commit
and its recovery, undo, and CSV reading. Design note: docs/phase-1b-increment-2-design.md (P1 to P13).

The framework has no real parser yet (Shopify orders come in increment 3), so these tests register a small dummy
parser for the 'shopify_orders' type while they run. It writes real sales ledger rows (source 'import').
"""

import json
import uuid
from datetime import date

import pytest
from sqlalchemy import delete, func, select

from app.config import get_settings
from app.core.fy import today_ist
from app.db import tx
from app.modules import storage
from app.modules.finance import importing
from app.tables import audit_events, import_jobs, sales_ledger

HEADER = "Order,Date,SKU,Qty,Amount,City,State,Email,Phone,Billing Name"
PERSONAL = ("asha@example.com", "9876543210", "Asha Menon")
FAIL_KEYS: set[str] = set()  # the dummy parser's write raises on these keys (a failing chunk)


# ---------------------------------------------------------------------------------------------------------------
# The dummy parser


def _parse(conn, rows, options):
    for row, d in rows:
        try:
            if ":" in d["Date"]:
                day = importing.parse_datetime_ist(d["Date"])[0]
            else:
                day = importing.parse_date(d["Date"])
        except importing.CellError as e:
            yield importing.RowError(row, str(e), "Date")
            continue
        if not d["Amount"].lstrip("-").isdigit():
            yield importing.RowError(row, f"'{d['Amount']}' is not an amount in paise.", "Amount")
            continue
        key = f"TEST/{d['Order']}"
        if d["SKU"] == "HOLD":
            yield importing.Held(row, key, "no product for this line", day)
            continue
        yield importing.Record(row, key, day, {"amount": int(d["Amount"]), "qty": d["Qty"] or "1", "city": d["City"]})


def _existing(conn, keys):
    q = select(sales_ledger.c.source_ref, sales_ledger.c.import_job_id).where(
        sales_ledger.c.source == "import", sales_ledger.c.source_ref.in_(keys)
    )
    return {r.source_ref: r.import_job_id for r in conn.execute(q)}


def _write(conn, records, job):
    if FAIL_KEYS & {r.key for r in records}:
        raise RuntimeError("test failure in this chunk")
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    stmt = (
        pg_insert(sales_ledger)
        .values(
            [
                {
                    "source": "import",
                    "source_ref": r.key,
                    "channel": "shopify",
                    "sale_date": r.business_date,
                    "qty": r.data["qty"],
                    "sale_taxable_paise": r.data["amount"],
                    "cogs_basis": "unknown",
                    "delivery_city": r.data["city"],
                    "import_job_id": job.id,
                    "created_by": job.created_by,
                }
                for r in records
            ]
        )
        .on_conflict_do_nothing(constraint="uq_sales_ledger_source_source_ref")
        .returning(sales_ledger.c.id)
    )
    return len(conn.execute(stmt).fetchall())


def _undo(conn, job_id, limit):
    ids = select(sales_ledger.c.id).where(sales_ledger.c.import_job_id == job_id).limit(limit).scalar_subquery()
    gone = conn.execute(
        delete(sales_ledger).where(sales_ledger.c.id.in_(ids)).returning(sales_ledger.c.sale_taxable_paise)
    ).fetchall()
    return {"rows": len(gone), "sale_taxable_paise": sum(r[0] for r in gone)}


DUMMY = importing.Parser(
    type="shopify_orders",
    channel="shopify",
    keep=("Order", "Date", "SKU", "Qty", "Amount", "City", "State"),
    required=("Order", "Date", "Amount"),
    parse=_parse,
    existing=_existing,
    write=_write,
    undo=_undo,
)


@pytest.fixture(autouse=True)
def dummy_parser(monkeypatch):
    monkeypatch.setattr(importing, "PARSERS", {"shopify_orders": DUMMY})
    monkeypatch.setattr(importing, "CHUNK_ROWS", 2)
    FAIL_KEYS.clear()
    yield
    FAIL_KEYS.clear()


# ---------------------------------------------------------------------------------------------------------------
# Helpers


def _row(order, amount=10000, day="21/12/2026", sku="SKU-1", city="Kochi"):
    return f"{order},{day},{sku},1,{amount},{city},KL,{PERSONAL[0]},{PERSONAL[1]},{PERSONAL[2]}"


def _csv(rows, header=HEADER) -> bytes:
    return (header + "\n" + "\n".join(rows) + "\n").encode()


def _upload(owner, data: bytes, key=None, import_type="shopify_orders", options=None):
    h = {**owner.h, "Idempotency-Key": key or str(uuid.uuid4())}
    return owner.c.post(
        "/api/v1/imports",
        headers=h,
        files={"file": ("orders.csv", data, "text/csv")},
        data={"type": import_type, "options": json.dumps(options or {})},
    )


def _commit(owner, job_id, key=None, accept=False):
    return owner.post(f"/imports/{job_id}/commit", {"accept_failed_rows": accept}, idem=key or True)


def _ledger() -> dict[str, dict]:
    with tx() as conn:
        q = select(sales_ledger).where(sales_ledger.c.source == "import")
        return {r.source_ref: dict(r._mapping) for r in conn.execute(q)}


def _job(job_id) -> dict:
    with tx() as conn:
        return dict(conn.execute(select(import_jobs).where(import_jobs.c.id == job_id)).first()._mapping)


def _preview(owner, rows) -> dict:
    r = _upload(owner, _csv(rows))
    assert r.status_code == 201, r.text
    return r.json()


FIVE = [_row(f"CLS{n}", 10000 * n) for n in range(1, 6)]


# ---------------------------------------------------------------------------------------------------------------
# Preview and commit


def test_preview_counts_rows_and_saves_nothing(owner):
    rows = [*FIVE[:3], _row("CLS9", "abc"), _row("CLS8", sku="HOLD"), "", _row("CLS7", day="2026-12-23")]
    job = _preview(owner, rows)
    assert job["status"] == "dry_run" and job["type"] == "shopify_orders" and job["channel"] == "shopify"
    assert (job["rows_total"], job["rows_ok"], job["rows_failed"], job["rows_held"], job["rows_skipped"]) == (
        6,
        4,
        1,
        1,
        1,
    )
    assert (job["period_start"], job["period_end"]) == ("2026-12-21", "2026-12-23")
    assert job["delete_after"] == today_ist().replace(year=today_ist().year + 6).isoformat()
    assert _ledger() == {}

    errors = owner.get(f"/imports/{job['id']}/errors").json()
    assert errors["total"] == 1
    assert errors["items"] == [{"row": 5, "column": "Amount", "message": "'abc' is not an amount in paise."}]


def test_commit_writes_rows_in_chunks(owner):
    job = _preview(owner, FIVE)
    r = _commit(owner, job["id"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "completed" and out["rows_ok"] == 5 and out["chunks_committed"] == 3  # 2 + 2 + 1
    led = _ledger()
    assert sorted(led) == [f"TEST/CLS{n}" for n in range(1, 6)]
    assert {v["import_job_id"] for v in led.values()} == {uuid.UUID(job["id"])}
    assert sum(v["sale_taxable_paise"] for v in led.values()) == 150000


def test_failed_rows_block_commit_unless_accepted(owner):
    job = _preview(owner, [*FIVE[:2], _row("CLS9", "abc")])
    r = _commit(owner, job["id"])
    assert r.status_code == 409 and r.json()["error"]["details"] == {"rows_failed": 1}
    assert _ledger() == {}
    r = _commit(owner, job["id"], accept=True)
    assert r.status_code == 200, r.text
    assert sorted(_ledger()) == ["TEST/CLS1", "TEST/CLS2"]


def test_commit_needs_an_idempotency_key(owner):
    job = _preview(owner, FIVE[:1])
    r = owner.post(f"/imports/{job['id']}/commit", {})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "Idempotency-Key"


def test_type_without_a_parser_is_refused(owner):
    r = _upload(owner, _csv(FIVE), import_type="razorpay")
    assert r.status_code == 422 and "not available yet" in r.json()["error"]["message"]


def test_list_includes_every_type_newest_first(owner):
    a = _preview(owner, FIVE[:1])
    b = _preview(owner, FIVE[1:2])
    items = owner.get("/imports").json()["items"]
    assert [i["id"] for i in items] == [b["id"], a["id"]]
    assert "error_report" not in items[0]
    assert owner.get("/imports", params={"status": "completed"}).json()["items"] == []
    assert owner.get("/imports", params={"type": "shopify_products"}).json()["items"] == []


# ---------------------------------------------------------------------------------------------------------------
# Spec 11.1 item 3: never counted twice (P3)


def test_retried_upload_returns_the_first_job(owner):
    data = _csv(FIVE)
    first = _upload(owner, data, key="upload-1")
    again = _upload(owner, data, key="upload-1")
    assert first.status_code == 201 and again.status_code == 200
    assert again.headers["Idempotent-Replayed"] == "true" and again.json()["id"] == first.json()["id"]
    with tx() as conn:
        assert conn.execute(select(func.count()).select_from(import_jobs)).scalar() == 1


def test_retried_commit_returns_the_first_answer(owner):
    job = _preview(owner, FIVE)
    first = _commit(owner, job["id"], key="commit-1")
    again = _commit(owner, job["id"], key="commit-1")
    assert first.status_code == 200 and again.status_code == 200
    assert again.headers["Idempotent-Replayed"] == "true" and again.json() == first.json()
    assert len(_ledger()) == 5
    other = _commit(owner, job["id"], key="commit-2")
    assert other.status_code == 409 and "completed" in other.json()["error"]["message"]


def test_same_file_again_is_refused(owner):
    data = _csv(FIVE)
    job = _upload(owner, data).json()
    assert _upload(owner, data).status_code == 201  # a second preview of a file not yet imported is fine
    assert _commit(owner, job["id"]).status_code == 200
    r = _upload(owner, data)
    assert r.status_code == 409 and r.json()["error"]["message"].startswith("This file was already imported on ")
    assert r.json()["error"]["details"] == {"import_id": job["id"]}


def test_second_preview_of_an_imported_file_cannot_be_committed(owner):
    data = _csv(FIVE)
    a = _upload(owner, data).json()
    b = _upload(owner, data).json()
    assert _commit(owner, a["id"]).status_code == 200
    r = _commit(owner, b["id"])
    assert r.status_code == 409 and r.json()["error"]["details"] == {"import_id": a["id"]}


def test_rows_already_imported_are_duplicates_not_errors(owner):
    assert _commit(owner, _preview(owner, FIVE[:3])["id"]).status_code == 200
    job = _preview(owner, FIVE[1:])  # CLS2 and CLS3 again, CLS4 and CLS5 new
    assert (job["rows_ok"], job["rows_duplicate"], job["rows_failed"]) == (2, 2, 0)
    out = _commit(owner, job["id"]).json()
    assert (out["rows_ok"], out["rows_duplicate"]) == (2, 2)
    led = _ledger()
    assert len(led) == 5 and str(led["TEST/CLS2"]["import_job_id"]) != job["id"]


def test_same_row_twice_in_one_file_is_an_error(owner):
    job = _preview(owner, [FIVE[0], FIVE[1], FIVE[0]])
    assert (job["rows_ok"], job["rows_failed"]) == (2, 1)
    item = owner.get(f"/imports/{job['id']}/errors").json()["items"][0]
    assert item["row"] == 4 and "also row 2" in item["message"]


# ---------------------------------------------------------------------------------------------------------------
# A chunk fails (P2)


def test_failed_chunk_keeps_earlier_chunks_and_commit_carries_on(owner):
    job = _preview(owner, FIVE)
    FAIL_KEYS.add("TEST/CLS3")  # the second chunk (CLS3, CLS4) fails
    r = _commit(owner, job["id"])
    assert r.status_code == 409 and "stopped at chunk 2 of 3" in r.json()["error"]["message"]
    j = _job(job["id"])
    assert (j["status"], j["chunks_committed"], j["rows_ok"]) == ("failed", 1, 2)
    assert j["summary"]["last_error"] == "RuntimeError: test failure in this chunk"
    assert sorted(_ledger()) == ["TEST/CLS1", "TEST/CLS2"]  # chunk 2 rolled back completely

    FAIL_KEYS.clear()
    out = _commit(owner, job["id"]).json()
    assert (out["status"], out["rows_ok"], out["rows_duplicate"]) == ("completed", 5, 0)
    assert "last_error" not in out["summary"]
    assert len(_ledger()) == 5


# ---------------------------------------------------------------------------------------------------------------
# Undo (P4)


def test_undo_removes_everything_the_import_saved(owner):
    other = _preview(owner, [_row("OTHER1")])
    assert _commit(owner, other["id"]).status_code == 200
    job = _preview(owner, FIVE)
    assert _commit(owner, job["id"]).status_code == 200

    r = owner.post(f"/imports/{job['id']}/cancel", {"reason": "wrong file"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "cancelled" and out["cancel_reason"] == "wrong file" and out["cancelled_at"]
    assert out["summary"]["removed"] == {"rows": 5, "sale_taxable_paise": 150000}
    assert sorted(_ledger()) == ["TEST/OTHER1"]  # another import's rows stay
    with tx() as conn:
        ev = conn.execute(select(audit_events).where(audit_events.c.action == "import.cancelled")).first()
    assert ev.details["reason"] == "wrong file" and ev.details["removed"]["rows"] == 5

    assert owner.post(f"/imports/{job['id']}/cancel", {"reason": "again"}).status_code == 409
    assert _commit(owner, job["id"]).status_code == 409


def test_undone_file_can_be_imported_again(owner):
    data = _csv(FIVE)
    job = _upload(owner, data).json()
    assert _commit(owner, job["id"]).status_code == 200
    assert owner.post(f"/imports/{job['id']}/cancel", {"reason": "redo"}).status_code == 200
    again = _upload(owner, data)
    assert again.status_code == 201 and again.json()["rows_ok"] == 5
    assert _commit(owner, again.json()["id"]).status_code == 200
    assert len(_ledger()) == 5


def test_undo_a_stopped_import_and_a_preview(owner):
    job = _preview(owner, FIVE)
    FAIL_KEYS.add("TEST/CLS5")
    assert _commit(owner, job["id"]).status_code == 409
    assert len(_ledger()) == 4
    out = owner.post(f"/imports/{job['id']}/cancel", {"reason": "stopped"}).json()
    assert out["status"] == "cancelled" and out["summary"]["removed"]["rows"] == 4 and _ledger() == {}

    preview = _preview(owner, FIVE[:1])
    out = owner.post(f"/imports/{preview['id']}/cancel", {"reason": "not needed"}).json()
    assert out["status"] == "cancelled" and out["summary"]["removed"] == {"rows": 0}


def test_undo_needs_a_reason(owner):
    job = _preview(owner, FIVE[:1])
    assert owner.post(f"/imports/{job['id']}/cancel", {"reason": "  "}).status_code == 422
    assert owner.post(f"/imports/{job['id']}/cancel", {}).status_code == 422


# ---------------------------------------------------------------------------------------------------------------
# Spec 11.1 item 14: no personal data kept (P5)


def test_personal_columns_never_stored(owner):
    job = _preview(owner, [*FIVE, _row("CLS9", "abc")])
    assert _commit(owner, job["id"], accept=True).status_code == 200
    with tx() as conn:
        _, stored = storage.load(conn, _job(job["id"])["file_attachment_id"])
        job_row = json.dumps(_job(job["id"]), default=str)
        ledger_rows = json.dumps(list(_ledger().values()), default=str)
        audits = json.dumps([dict(r._mapping) for r in conn.execute(select(audit_events))], default=str)
    header = stored.decode().splitlines()[0]
    assert header == "_row,_problem,Order,Date,SKU,Qty,Amount,City,State"
    for value in PERSONAL:
        for where in (stored.decode(), job_row, ledger_rows, audits, json.dumps(owner.get("/imports").json())):
            assert value not in where
    assert "Kochi" in stored.decode()  # city kept for the location reports


def test_hash_is_of_the_file_as_uploaded(owner):
    import hashlib

    data = _csv(FIVE)
    job = _preview(owner, FIVE)
    assert _job(job["id"])["source_sha256"] == hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------------------------------------------
# Reading the file (P9)


def test_byte_order_mark_and_header_spacing_are_accepted(owner):
    data = b"\xef\xbb\xbf" + _csv(FIVE[:2], header=" order , DATE,Sku,Qty,AMOUNT,City,State,Email,Phone,Billing Name")
    r = _upload(owner, data)
    assert r.status_code == 201, r.text
    assert r.json()["rows_ok"] == 2


def test_other_encodings_are_refused(owner):
    data = (HEADER + "\n" + _row("CLS1", city="Kōchi") + "\n").encode("utf-16")
    r = _upload(owner, data)
    assert r.status_code == 422 and "UTF-8" in r.json()["error"]["message"]


def test_missing_required_column_is_refused(owner):
    r = _upload(owner, b"Order,Date\nCLS1,21/12/2026\n")
    assert r.status_code == 422 and r.json()["error"]["message"] == "The file is missing these columns: Amount."


def test_row_with_wrong_number_of_cells_is_a_row_error(owner):
    job = _preview(owner, [FIVE[0], "CLS2,21/12/2026,SKU-1,1,5000"])
    assert (job["rows_ok"], job["rows_failed"]) == (1, 1)
    item = owner.get(f"/imports/{job['id']}/errors").json()["items"][0]
    assert item["row"] == 3 and item["message"] == "The row has 5 cells; the header has 10."


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("03/04/2026", date(2026, 4, 3)),  # 3 April, never 4 March
        ("3/4/2026", date(2026, 4, 3)),
        ("2026-04-03", date(2026, 4, 3)),
        ("2026-12-21 23:45:00 +0000", date(2026, 12, 22)),  # 05:15 on the 22nd in IST (decision 39)
        ("2026-12-21T10:15:00+05:30", date(2026, 12, 21)),
    ],
)
def test_dates_that_are_read(value, expected):
    if ":" in value:
        assert importing.parse_datetime_ist(value)[0] == expected
    else:
        assert importing.parse_date(value) == expected


@pytest.mark.parametrize(
    "value", ["04/13/2026", "2026/04/03", "3 April 2026", "31/02/2026", "2026-12-21 10:15:00", "yesterday"]
)
def test_dates_that_are_refused(value):
    reader = importing.parse_datetime_ist if ":" in value else importing.parse_date
    with pytest.raises(importing.CellError):
        reader(value)


def test_date_time_without_offset_read_as_ist_only_when_declared():
    day, at = importing.parse_datetime_ist("2026-12-21 23:45:00", assume_ist=True)
    assert day == date(2026, 12, 21) and at.utcoffset().total_seconds() == 19800


def test_file_over_the_limit_is_refused(owner, monkeypatch):
    monkeypatch.setattr(get_settings(), "import_max_bytes", 100)
    r = _upload(owner, _csv(FIVE))
    assert r.status_code == 422 and "larger than" in r.json()["error"]["message"]
