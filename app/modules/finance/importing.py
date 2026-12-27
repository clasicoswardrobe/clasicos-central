"""Phase 1b import framework (spec 4.2, 6.1, 8.2, 5.14; design note docs/phase-1b-increment-2-design.md).

Flow: upload (always a dry run, P11) -> read the preview and the error report -> commit -> optionally cancel (undo).

* Reading (P9): UTF-8 with or without a byte-order mark, anything else refused; comma-separated; blank lines
  skipped; a row with the wrong number of cells is a row error. Header names are matched with spaces trimmed and
  case ignored. Dates are DD/MM/YYYY or YYYY-MM-DD; a date-time needs an offset and is read as an IST date
  (decision 39).
* Personal data (P5): each parser declares a keep list. Every other column is dropped before the file is stored, so
  the stored copy, the database and the error report never hold it. The hash of the file as uploaded is kept.
* Repeats (P3): a request retried with the same Idempotency-Key returns the first answer; a file already imported
  (same type, same hash, a completed import) is refused; a row whose key is already in the database is a duplicate,
  counted and not written again.
* Commit (P2): the stored file is read and checked against the database again, then written in chunks of
  ``CHUNK_ROWS`` rows, one transaction each. If a chunk fails, earlier chunks stay, the job is 'failed', and commit
  again carries on (rows this job already wrote are recognised by their keys).
* Cancel (P4): removes what the import wrote, in chunks, and records who, when, why and how many rows.

A parser knows its target tables; this module does not.
"""

import csv
import hashlib
import io
import re
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, func, insert, select, text, update

from app.config import get_settings
from app.core import idempotency
from app.core.audit import audit
from app.core.errors import AppError, conflict, not_found, validation
from app.core.fy import IST, today_ist
from app.core.serialize import jsonable, respond
from app.db import get_engine, tx
from app.modules import storage
from app.tables import import_jobs

CHUNK_ROWS = 1000  # rows per commit transaction (build plan); tests lower it
ROW_COL = "_row"  # columns the framework adds to the stored, cleaned file
PROBLEM_COL = "_problem"


# ---------------------------------------------------------------------------------------------------------------
# What a parser returns, and what it supplies


@dataclass(frozen=True)
class Record:
    """A row ready to write. ``key`` is unique for the row across every import of this type (P3, guard 3)."""

    row: int
    key: str
    business_date: date | None
    data: dict


@dataclass(frozen=True)
class RowError:
    row: int
    message: str
    column: str | None = None


@dataclass(frozen=True)
class Held:
    """A row that cannot be written until the owner acts on it. The parser stores it; ``data`` is what it needs to
    write the row later. Held rows take part in the duplicate check like records."""

    row: int
    key: str
    reason: str
    business_date: date | None = None
    data: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Skipped:
    """A row the parser leaves out on purpose (for example an item not yet shipped). Not an error; not saved."""

    row: int
    reason: str


Result = Record | RowError | Held | Skipped


@dataclass(frozen=True)
class Parser:
    type: str
    channel: str | None
    keep: tuple[str, ...]  # the only columns kept from the file (P5)
    required: tuple[str, ...]  # columns that must be in the header; each must also be in ``keep``
    # parse(conn, rows, options): rows are (spreadsheet row number, {column in ``keep``: stripped value})
    parse: Callable[[Connection, Iterable[tuple[int, dict[str, str]]], dict], Iterator[Result]]
    # existing(conn, keys): {key: id of the import job that wrote it (a record or a held row), or None if elsewhere}
    existing: Callable[[Connection, list[str]], dict[str, UUID | None]]
    # write(conn, items, job): writes one chunk of records and held rows, skipping keys already present;
    # returns how many it wrote
    write: Callable[[Connection, list[Record | Held], Any], int]
    # undo(conn, job_id, limit): removes up to ``limit`` rows written by the job; returns {"rows": n, ...totals}.
    # It raises a conflict when something else now depends on the job's rows.
    undo: Callable[[Connection, UUID, int], dict[str, int]]
    # refresh(conn, records): optional; called at commit with records another import already saved, so the parser
    # can bring their review flags up to date (for example a refund shown in a later export). Returns rows changed.
    refresh: Callable[[Connection, list[Record]], int] | None = None


PARSERS: dict[str, Parser] = {}


def register(parser: Parser) -> Parser:
    missing = [c for c in parser.required if c not in parser.keep]
    if missing:
        raise ValueError(f"{parser.type}: required columns not in the keep list: {missing}")
    PARSERS[parser.type] = parser
    return parser


def get_parser(import_type: str) -> Parser:
    p = PARSERS.get(import_type)
    if p is None:
        raise validation(f"Importing {import_type} is not available yet.", "type")
    return p


# ---------------------------------------------------------------------------------------------------------------
# Cell readers for parsers (P9)

_DMY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")


class CellError(ValueError):
    """Raised by a cell reader; a parser turns it into a RowError for that column."""


def parse_date(value: str) -> date:
    """DD/MM/YYYY (never MM/DD) or YYYY-MM-DD."""
    s = value.strip()
    m = _DMY.match(s)
    try:
        if m:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if _ISO_DATE.match(s):
            return date.fromisoformat(s)
    except ValueError:
        raise CellError(f"'{s}' is not a real date.") from None
    raise CellError(f"'{s}' is not a date in DD/MM/YYYY or YYYY-MM-DD form.")


def parse_datetime_ist(value: str, assume_ist: bool = False) -> tuple[date, datetime]:
    """A date-time with an offset, as (IST business date, full time in IST) (decision 39).

    With no offset it is a row error, unless the parser declares the column as IST (``assume_ist``)."""
    s = value.strip()
    if not _ISO_DATETIME.match(s):
        raise CellError(f"'{s}' is not a date and time such as 2026-12-21 10:15:00 +0530.")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        raise CellError(f"'{s}' is not a date and time such as 2026-12-21 10:15:00 +0530.") from None
    if dt.tzinfo is None:
        if not assume_ist:
            raise CellError(f"'{s}' has no time zone offset, such as +0530.")
        dt = dt.replace(tzinfo=IST)
    dt = dt.astimezone(IST)
    return dt.date(), dt


# ---------------------------------------------------------------------------------------------------------------
# Reading and cleaning the file (P5, P9)


def _norm(name: str) -> str:
    return " ".join(name.split()).casefold()


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise validation("The file is not UTF-8 text. Save it as 'CSV UTF-8' and upload it again.", "file") from None


def clean(data: bytes, parser: Parser) -> tuple[bytes, int]:
    """The uploaded file with only the parser's columns, plus the row number and any problem per row.

    Returns the cleaned CSV and the number of blank rows skipped."""
    if not data:
        raise validation("The file is empty.", "file")
    reader = csv.reader(io.StringIO(_decode(data), newline=""))
    try:
        header = next(reader, None)
    except csv.Error as e:
        raise validation(f"The file cannot be read as CSV: {e}.", "file") from None
    if not header or not any(h.strip() for h in header):
        raise validation("The file has no header row.", "file")
    wanted = {_norm(c): c for c in parser.keep}
    names = [_norm(h) for h in header]
    seen: set[str] = set()
    for n in names:
        if n in wanted and n in seen:
            raise validation(f"The column '{wanted[n]}' appears more than once.", "file")
        seen.add(n)
    missing = [c for c in parser.required if _norm(c) not in seen]
    if missing:
        raise validation(f"The file is missing these columns: {', '.join(missing)}.", "file")
    picks = [(i, wanted[n]) for i, n in enumerate(names) if n in wanted]

    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow([ROW_COL, PROBLEM_COL, *(c for _, c in picks)])
    skipped = 0
    row_no = 1  # the header is spreadsheet row 1
    try:
        for cells in reader:
            row_no += 1
            if not any(c.strip() for c in cells):
                skipped += 1
                continue
            if len(cells) != len(header):
                w.writerow(
                    [row_no, f"The row has {len(cells)} cells; the header has {len(header)}."] + [""] * len(picks)
                )
                continue
            w.writerow([row_no, "", *(cells[i].strip() for i, _ in picks)])
    except csv.Error as e:
        raise validation(f"The file cannot be read as CSV near row {row_no}: {e}.", "file") from None
    return out.getvalue().encode("utf-8"), skipped


def _read_clean(cleaned: bytes) -> tuple[list[tuple[int, dict[str, str]]], list[RowError]]:
    reader = csv.reader(io.StringIO(cleaned.decode("utf-8"), newline=""))
    header = next(reader)
    cols = header[2:]
    good, bad = [], []
    for cells in reader:
        row_no = int(cells[0])
        if cells[1]:
            bad.append(RowError(row_no, cells[1]))
        else:
            good.append((row_no, dict(zip(cols, cells[2:], strict=True))))
    return good, bad


# ---------------------------------------------------------------------------------------------------------------
# Dry run


@dataclass
class Analysis:
    new: list[Record | Held]  # rows to write
    mine_ok: int  # records this job wrote already (an interrupted commit, P2)
    mine_held: int  # held rows this job wrote already
    duplicates: list[Record]  # records already in the database from elsewhere (P3, guard 3)
    duplicate_held: int
    errors: list[RowError]
    blank: int
    skipped: dict[str, int]  # reason -> rows the parser left out
    period: tuple[date | None, date | None]

    @property
    def ok(self) -> int:
        return sum(isinstance(r, Record) for r in self.new) + self.mine_ok

    @property
    def held(self) -> int:
        return sum(isinstance(r, Held) for r in self.new) + self.mine_held

    @property
    def duplicate(self) -> int:
        return len(self.duplicates) + self.duplicate_held

    @property
    def total(self) -> int:
        return self.ok + self.held + self.duplicate + len(self.errors) + sum(self.skipped.values())

    def counts(self) -> dict:
        return {
            "rows_total": self.total,
            "rows_ok": self.ok,
            "rows_failed": len(self.errors),
            "rows_duplicate": self.duplicate,
            "rows_held": self.held,
            "rows_skipped": self.blank + sum(self.skipped.values()),
            "period_start": self.period[0],
            "period_end": self.period[1],
            "error_report": jsonable([_error_out(e) for e in sorted(self.errors, key=lambda e: e.row)]),
        }


def _error_out(e: RowError) -> dict:
    return {"row": e.row, "column": e.column, "message": e.message}


def analyse(
    conn: Connection, parser: Parser, cleaned: bytes, skipped: int, options: dict, job_id: UUID | None = None
) -> Analysis:
    good, errors = _read_clean(cleaned)
    items: list[Record | Held] = []
    skipped_by: dict[str, int] = {}
    first_row: dict[str, int] = {}
    dates: list[date] = []
    for res in parser.parse(conn, good, options):
        if isinstance(res, RowError):
            errors.append(res)
            continue
        if isinstance(res, Skipped):
            skipped_by[res.reason] = skipped_by.get(res.reason, 0) + 1
            continue
        if res.key in first_row:
            errors.append(
                RowError(res.row, f"The same row appears twice in this file (also row {first_row[res.key]}).")
            )
            continue
        first_row[res.key] = res.row
        if res.business_date is not None:
            dates.append(res.business_date)
        items.append(res)

    found: dict[str, UUID | None] = {}
    keys = [r.key for r in items]
    for i in range(0, len(keys), CHUNK_ROWS):
        found.update(parser.existing(conn, keys[i : i + CHUNK_ROWS]))
    a = Analysis([], 0, 0, [], 0, errors, skipped, skipped_by, (min(dates), max(dates)) if dates else (None, None))
    for r in items:
        held = isinstance(r, Held)
        if r.key not in found:
            a.new.append(r)
        elif job_id is not None and found[r.key] == job_id:
            if held:
                a.mine_held += 1
            else:
                a.mine_ok += 1
        elif held:
            a.duplicate_held += 1
        else:
            a.duplicates.append(r)
    return a


# ---------------------------------------------------------------------------------------------------------------
# Jobs


def _delete_after(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 February
        return d.replace(year=d.year + years, day=28)


def _same_file_done(conn: Connection, import_type: str, sha: str, other_than: UUID | None = None) -> None:
    q = select(import_jobs.c.id, import_jobs.c.created_at).where(
        import_jobs.c.type == import_type, import_jobs.c.source_sha256 == sha, import_jobs.c.status == "completed"
    )
    if other_than is not None:
        q = q.where(import_jobs.c.id != other_than)
    prev = conn.execute(q.order_by(import_jobs.c.created_at).limit(1)).first()
    if prev is not None:
        when = prev.created_at.astimezone(IST).strftime("%d %B %Y")
        raise conflict(f"This file was already imported on {when}.", {"import_id": str(prev.id)})


def job_out(r) -> dict:
    return dict(r._mapping)


def create_job(conn: Connection, user, import_type: str, data: bytes, file_name: str, options: dict) -> dict:
    """Upload: always a dry run (P11). Nothing is written but the job and its cleaned file."""
    parser = get_parser(import_type)
    s = get_settings()
    if len(data) > s.import_max_bytes:
        raise validation(f"The file is larger than {s.import_max_bytes // (1024 * 1024)} MB.", "file")
    sha = hashlib.sha256(data).hexdigest()
    _same_file_done(conn, import_type, sha)
    cleaned, skipped = clean(data, parser)
    a = analyse(conn, parser, cleaned, skipped, options)
    att = storage.save(
        conn,
        user.id,
        cleaned,
        file_name or f"{import_type}.csv",
        "text/csv",
        "import",
        max_bytes=max(s.import_max_bytes, len(cleaned)),
    )
    job = conn.execute(
        insert(import_jobs)
        .values(
            type=import_type,
            status="dry_run",
            channel=parser.channel,
            file_attachment_id=att["id"],
            options=options,
            source_sha256=sha,
            delete_after=_delete_after(today_ist(), s.import_retention_years),
            created_by=user.id,
            summary={"rows_to_write": len(a.new), "skipped": a.skipped, "blank_rows": skipped},
            **a.counts(),
        )
        .returning(import_jobs)
    ).first()
    audit(
        conn,
        user.id,
        "import.uploaded",
        "import_job",
        job.id,
        {"type": import_type, "rows_total": a.total, "rows_failed": len(a.errors)},
    )
    return job_out(job)


@contextmanager
def _job_lock(job_id: UUID) -> Iterator[None]:
    """One commit or cancel at a time per job. A session lock, so it outlives the chunk transactions and is
    released if the process dies."""
    key = f"import_job:{job_id}"
    with get_engine().connect() as c:
        got = c.execute(text("SELECT pg_try_advisory_lock(hashtextextended(:k, 0))"), {"k": key}).scalar()
        c.commit()
        if not got:
            raise conflict("This import is being saved or undone right now. Try again in a minute.")
        try:
            yield
        finally:
            c.execute(text("SELECT pg_advisory_unlock(hashtextextended(:k, 0))"), {"k": key})
            c.commit()


def _locked_job(conn: Connection, job_id: UUID):
    job = conn.execute(select(import_jobs).where(import_jobs.c.id == job_id).with_for_update()).first()
    if job is None:
        raise not_found("Import job")
    return job


def _replay(user, key: str, endpoint: str, payload: Any):
    """The stored answer for a repeated Idempotency-Key, or None. Nothing is claimed here: the key is recorded with
    the answer when the work finishes, because the work spans several transactions."""
    with tx() as conn:
        sp = conn.begin_nested()
        prev = idempotency.begin(conn, user.id, key, endpoint, payload)
        sp.rollback()
    if prev is None:
        return None
    if prev["status_code"] is None:
        raise AppError("conflict", "The original request is still being processed.")
    return respond(prev["response_body"], user, 200, headers={"Idempotent-Replayed": "true"})


def _remember(conn: Connection, user, key: str, endpoint: str, payload: Any, body: Any) -> None:
    if idempotency.begin(conn, user.id, key, endpoint, payload) is None:
        idempotency.finish(conn, user.id, key, 200, body)


def commit(user, job_id: UUID, accept_failed: bool, key: str):
    endpoint, payload = f"POST /imports/{job_id}/commit", {"accept_failed_rows": accept_failed}
    replay = _replay(user, key, endpoint, payload)
    if replay is not None:
        return replay
    with _job_lock(job_id):
        with tx() as conn:
            job = _locked_job(conn, job_id)
            if job.cancel_reason is not None or job.status == "cancelled":
                raise conflict("This import was undone; it cannot be committed.")
            if job.status not in ("dry_run", "failed", "running"):  # 'running' only after a crash: we hold the lock
                raise conflict(f"This import is {job.status}; only a preview or a stopped import can be committed.")
            parser = get_parser(job.type)
            _same_file_done(conn, job.type, job.source_sha256, other_than=job.id)
            _, cleaned = storage.load(conn, job.file_attachment_id)
            blank = job.summary.get("blank_rows", job.rows_skipped)
            a = analyse(conn, parser, cleaned, blank, job.options, job.id)
            if a.errors and not accept_failed:
                raise conflict(
                    "The import has failed rows. Fix the file, or commit with accept_failed_rows=true "
                    "to save only the good rows.",
                    {"rows_failed": len(a.errors)},
                )
            conn.execute(
                update(import_jobs)
                .where(import_jobs.c.id == job_id)
                .values(status="running", updated_at=func.now(), **a.counts())
            )

        written, raced, ok_written = 0, 0, 0
        chunks = [a.new[i : i + CHUNK_ROWS] for i in range(0, len(a.new), CHUNK_ROWS)]
        for n_chunk, chunk in enumerate(chunks, start=1):
            try:
                with tx() as conn:
                    job = _locked_job(conn, job_id)
                    n = parser.write(conn, chunk, job)
                    conn.execute(
                        update(import_jobs)
                        .where(import_jobs.c.id == job_id)
                        .values(chunks_committed=import_jobs.c.chunks_committed + 1, updated_at=func.now())
                    )
            except Exception as e:
                reason = e.message if isinstance(e, AppError) else f"{type(e).__name__}: {str(e)[:300]}"
                with tx() as conn:
                    job = _locked_job(conn, job_id)
                    conn.execute(
                        update(import_jobs)
                        .where(import_jobs.c.id == job_id)
                        .values(
                            status="failed",
                            rows_ok=a.mine_ok + ok_written,
                            updated_at=func.now(),
                            summary={
                                **job.summary,
                                "stopped_at_chunk": n_chunk,
                                "chunks_planned": len(chunks),
                                "last_error": reason,
                            },
                        )
                    )
                    audit(
                        conn,
                        user.id,
                        "import.commit_failed",
                        "import_job",
                        job_id,
                        {"chunk": n_chunk, "rows_written": written},
                    )
                raise conflict(
                    f"The import stopped at chunk {n_chunk} of {len(chunks)}. The rows saved before it "
                    "are kept. Commit again to carry on, or undo the import to remove them.",
                    {"import_id": str(job_id), "rows_written": a.mine_ok + a.mine_held + written, "reason": reason},
                ) from e
            written += n
            raced += len(chunk) - n
            ok_written += sum(isinstance(r, Record) for r in chunk) - (len(chunk) - n)

        refreshed = 0
        if parser.refresh is not None:
            for i in range(0, len(a.duplicates), CHUNK_ROWS):
                with tx() as conn:
                    refreshed += parser.refresh(conn, a.duplicates[i : i + CHUNK_ROWS])

        with tx() as conn:
            job = _locked_job(conn, job_id)
            summary = {k: v for k, v in job.summary.items() if k not in ("stopped_at_chunk", "last_error")}
            summary["rows_written"] = a.mine_ok + a.mine_held + written
            summary["rows_refreshed"] = refreshed
            out = conn.execute(
                update(import_jobs)
                .where(import_jobs.c.id == job_id)
                .values(
                    status="completed",
                    rows_ok=a.ok - raced,
                    rows_held=a.held,
                    rows_duplicate=a.duplicate + raced,
                    summary=summary,
                    updated_at=func.now(),
                )
                .returning(import_jobs)
            ).first()
            audit(
                conn,
                user.id,
                "import.committed",
                "import_job",
                job_id,
                {"type": job.type, "rows_written": summary["rows_written"], "rows_duplicate": a.duplicate + raced},
            )
            body = jsonable(job_out(out))
            _remember(conn, user, key, endpoint, payload, body)
    return respond(body, user)


def cancel(user, job_id: UUID, reason: str) -> dict:
    """Undo an import (P4): remove what it wrote, in chunks. If it stops partway, cancel again carries on."""
    with _job_lock(job_id):
        with tx() as conn:
            job = _locked_job(conn, job_id)
            if job.type == "shopify_products":
                raise conflict("A products import cannot be undone here.")
            if job.status == "cancelled":
                raise conflict("This import was already undone.")
            parser = get_parser(job.type)
            conn.execute(
                update(import_jobs)
                .where(import_jobs.c.id == job_id)
                .values(
                    cancel_reason=job.cancel_reason or reason,
                    cancelled_by=job.cancelled_by or user.id,
                    updated_at=func.now(),
                )
            )
        while True:
            with tx() as conn:
                job = _locked_job(conn, job_id)
                got = parser.undo(conn, job_id, CHUNK_ROWS)
                if not got.get("rows"):
                    break
                removed = dict(job.summary.get("removed", {}))
                for k, v in got.items():
                    removed[k] = removed.get(k, 0) + v
                conn.execute(
                    update(import_jobs)
                    .where(import_jobs.c.id == job_id)
                    .values(summary={**job.summary, "removed": removed}, updated_at=func.now())
                )
        with tx() as conn:
            job = _locked_job(conn, job_id)
            out = conn.execute(
                update(import_jobs)
                .where(import_jobs.c.id == job_id)
                .values(
                    status="cancelled",
                    cancelled_at=func.now(),
                    updated_at=func.now(),
                    summary={**job.summary, "removed": job.summary.get("removed", {"rows": 0})},
                )
                .returning(import_jobs)
            ).first()
            audit(
                conn,
                user.id,
                "import.cancelled",
                "import_job",
                job_id,
                {"type": job.type, "reason": job.cancel_reason, "removed": out.summary["removed"]},
            )
    return job_out(out)
