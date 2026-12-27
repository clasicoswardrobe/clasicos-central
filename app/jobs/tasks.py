"""Background jobs (spec 9.7)."""

import gzip
import os
import shlex
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import delete, func, insert, select, text, update

from app.config import get_settings
from app.core.crypto import decrypt_bytes, encrypt_bytes
from app.core.fy import financial_year, today_ist
from app.db import tx
from app.modules.alerts import clear_alert, raise_alert
from app.modules.sales.numbering import ensure_series
from app.tables import backup_runs, batches, idempotency_keys, login_failures, sessions, variants

COUNT_TABLES = [
    "users",
    "locations",
    "categories",
    "products",
    "variants",
    "stock_movements",
    "stock_balances",
    "batches",
    "invoices",
    "invoice_lines",
    "credit_notes",
    "credit_note_lines",
    "purchases",
    "customers",
    "expenses",
    "number_series",
    "sales_ledger",
]


def balance_check() -> dict:
    """Rebuild balances from movements (and from batches) and compare with the cache."""
    sql = text("""
        WITH ledger AS (
          SELECT variant_id, location_id, SUM(qty_delta) AS qty FROM stock_movements GROUP BY 1, 2),
        lots AS (
          SELECT variant_id, location_id, SUM(qty_remaining) AS qty FROM batches GROUP BY 1, 2)
        SELECT COALESCE(b.variant_id, l.variant_id, t.variant_id) AS variant_id,
               COALESCE(b.location_id, l.location_id, t.location_id) AS location_id,
               COALESCE(b.qty_on_hand, 0) AS balance, COALESCE(l.qty, 0) AS ledger, COALESCE(t.qty, 0) AS batches
        FROM stock_balances b
        FULL JOIN ledger l ON l.variant_id = b.variant_id AND l.location_id = b.location_id
        FULL JOIN lots t ON t.variant_id = COALESCE(b.variant_id, l.variant_id)
                        AND t.location_id = COALESCE(b.location_id, l.location_id)
        WHERE COALESCE(b.qty_on_hand, 0) <> COALESCE(l.qty, 0) OR COALESCE(l.qty, 0) <> COALESCE(t.qty, 0)
    """)
    with tx() as conn:
        diffs = [dict(r._mapping) for r in conn.execute(sql)]
        if diffs:
            raise_alert(
                conn,
                "system_check",
                "balance_mismatch",
                f"Stock check found {len(diffs)} balance(s) that do not match the ledger.",
                {"items": diffs[:200], "count": len(diffs)},
            )
    return {"mismatches": len(diffs)}


def cost_check() -> dict:
    with tx() as conn:
        rs = conn.execute(
            select(variants.c.id, variants.c.sku, func.sum(batches.c.qty_remaining).label("qty"))
            .join(batches, batches.c.variant_id == variants.c.id)
            .where(batches.c.unit_cost_paise == 0, batches.c.qty_remaining > 0)
            .group_by(variants.c.id, variants.c.sku)
            .order_by(variants.c.sku)
        ).fetchall()
        items = [{"variant_id": r.id, "sku": r.sku, "qty": r.qty} for r in rs]
        if items:
            raise_alert(
                conn,
                "system_check",
                "zero_cost",
                f"{len(items)} variant(s) have stock with cost 0. Enter their cost.",
                {"items": items[:500], "count": len(items)},
            )
        else:
            clear_alert(conn, "system_check", "zero_cost")
            clear_alert(conn, "system_check", "zero_cost:import")
    return {"zero_cost_variants": len(items)}


def ledger_check() -> dict:
    """Sales ledger against invoices, cancellations and credit notes (Phase 1b, spec 9)."""
    from app.modules.finance import sales_ledger

    with tx() as conn:
        return sales_ledger.check(conn)


def session_cleanup() -> dict:
    s = get_settings()
    with tx() as conn:
        a = conn.execute(
            delete(sessions).where(
                (sessions.c.expires_at < func.now() - text("interval '1 day'"))
                | sessions.c.revoked_at.is_not(None) & (sessions.c.revoked_at < func.now() - text("interval '1 day'"))
            )
        ).rowcount
        b = conn.execute(
            delete(idempotency_keys).where(
                idempotency_keys.c.created_at < func.now() - text(f"interval '{int(s.idempotency_hours)} hours'")
            )
        ).rowcount
        c = conn.execute(
            delete(login_failures).where(login_failures.c.at < func.now() - text("interval '1 day'"))
        ).rowcount
    return {"sessions": a, "idempotency_keys": b, "login_failures": c}


def ensure_number_series() -> dict:
    """Make sure this and next financial year's series exist (so 1 April never fails)."""
    fy = financial_year(today_ist())
    nxt = financial_year(date(int(fy[:4]) + 1, 4, 1))
    with tx() as conn:
        ensure_series(conn, fy)
        ensure_series(conn, nxt)
    return {"financial_years": [fy, nxt]}


def _table_counts(conn) -> dict:
    return {t: conn.execute(text(f"SELECT count(*) FROM {t}")).scalar() for t in COUNT_TABLES}


def _backup_key() -> bytes:
    import base64

    k = get_settings().backup_key
    if not k:
        raise RuntimeError("BACKUP_KEY is not set.")
    return base64.b64decode(k)


def backup() -> dict:
    """pg_dump -> gzip -> AES-GCM encrypt -> BACKUP_DIR. Hosting-platform backups remain the
    primary copy; this file is the second copy, to be synced off-site (10.5)."""
    s = get_settings()
    with tx() as conn:
        run_id = conn.execute(
            insert(backup_runs).values(kind="backup", status="running").returning(backup_runs.c.id)
        ).scalar()
        counts = _table_counts(conn)
    try:
        dump = subprocess.run(shlex.split(s.pg_dump_cmd), check=True, capture_output=True, timeout=1800).stdout
        blob = encrypt_bytes(gzip.compress(dump), key=_backup_key())
        out_dir = Path(s.backup_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"clasicos-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.sql.gz.enc"
        path.write_bytes(blob)
        os.chmod(path, 0o600)
        with tx() as conn:
            conn.execute(
                update(backup_runs)
                .where(backup_runs.c.id == run_id)
                .values(
                    status="ok",
                    finished_at=func.now(),
                    size_bytes=len(blob),
                    location=str(path),
                    details={"row_counts": counts},
                )
            )
        return {"status": "ok", "path": str(path), "size_bytes": len(blob)}
    except Exception as e:  # record the failure, then re-raise for the scheduler log
        with tx() as conn:
            conn.execute(
                update(backup_runs)
                .where(backup_runs.c.id == run_id)
                .values(status="failed", finished_at=func.now(), details={"error": str(e)[:500]})
            )
            raise_alert(conn, "system_check", "backup_failed", "The nightly backup failed.", {"error": str(e)[:500]})
        raise


def backup_verify() -> dict:
    """Restore the latest backup into a scratch database and compare row counts."""
    s = get_settings()
    with tx() as conn:
        last = conn.execute(
            select(backup_runs)
            .where(backup_runs.c.kind == "backup", backup_runs.c.status == "ok")
            .order_by(backup_runs.c.started_at.desc())
            .limit(1)
        ).first()
        run_id = conn.execute(
            insert(backup_runs).values(kind="verify", status="running").returning(backup_runs.c.id)
        ).scalar()
    try:
        if last is None:
            raise RuntimeError("No successful backup to verify.")
        sql = gzip.decompress(decrypt_bytes(Path(last.location).read_bytes(), key=_backup_key()))
        db = s.restore_check_db
        base = shlex.split(s.psql_restore_cmd)
        subprocess.run(
            base + ["-d", "postgres", "-c", f"DROP DATABASE IF EXISTS {db}"], check=True, capture_output=True
        )
        subprocess.run(base + ["-d", "postgres", "-c", f"CREATE DATABASE {db}"], check=True, capture_output=True)
        subprocess.run(base + ["-d", db], input=sql, check=True, capture_output=True, timeout=1800)
        expected = last.details.get("row_counts", {})
        got = {}
        for t in COUNT_TABLES:
            r = subprocess.run(
                base + ["-d", db, "-At", "-c", f"SELECT count(*) FROM {t}"], check=True, capture_output=True, text=True
            )
            got[t] = int(r.stdout.strip())
        # Rows only grow between the count and the dump, so restored >= counted.
        bad = {
            t: {"expected_at_least": expected.get(t), "restored": got[t]}
            for t in got
            if expected.get(t) is not None and got[t] < expected[t]
        }
        status = "ok" if not bad else "failed"
        with tx() as conn:
            conn.execute(
                update(backup_runs)
                .where(backup_runs.c.id == run_id)
                .values(
                    status=status,
                    finished_at=func.now(),
                    location=last.location,
                    details={"restored_counts": got, "problems": bad},
                )
            )
            if bad:
                raise_alert(
                    conn, "system_check", "backup_verify", "Backup restore test found missing rows.", {"problems": bad}
                )
        return {"status": status, "problems": bad}
    except Exception as e:
        with tx() as conn:
            conn.execute(
                update(backup_runs)
                .where(backup_runs.c.id == run_id)
                .values(status="failed", finished_at=func.now(), details={"error": str(e)[:500]})
            )
            raise_alert(conn, "system_check", "backup_verify", "Backup restore test failed.", {"error": str(e)[:500]})
        raise
