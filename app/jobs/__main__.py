"""Run a job once: uv run python -m app.jobs <name>; or the scheduler: uv run python -m app.jobs worker"""

import json
import logging
import sys

from app.jobs import tasks

JOBS = {
    "balance_check": tasks.balance_check,
    "cost_check": tasks.cost_check,
    "ledger_check": tasks.ledger_check,
    "session_cleanup": tasks.session_cleanup,
    "ensure_series": tasks.ensure_number_series,
    "backup": tasks.backup,
    "backup_verify": tasks.backup_verify,
}


def worker() -> None:
    from apscheduler.schedulers.blocking import BlockingScheduler

    logging.basicConfig(level=logging.INFO)
    sched = BlockingScheduler(timezone="Asia/Kolkata")
    sched.add_job(tasks.backup, "cron", hour=1, minute=30, id="backup")
    sched.add_job(tasks.balance_check, "cron", hour=2, minute=0, id="balance_check")
    sched.add_job(tasks.cost_check, "cron", hour=2, minute=15, id="cost_check")
    sched.add_job(tasks.ledger_check, "cron", hour=2, minute=30, id="ledger_check")
    sched.add_job(tasks.backup_verify, "cron", hour=3, minute=0, id="backup_verify")
    sched.add_job(tasks.ensure_number_series, "cron", hour=0, minute=5, id="ensure_series")
    sched.add_job(tasks.session_cleanup, "cron", minute=7, id="session_cleanup")
    sched.start()


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name == "worker":
        worker()
    elif name in JOBS:
        print(json.dumps(JOBS[name](), default=str, indent=2))
    else:
        sys.exit(f"usage: python -m app.jobs [{'|'.join(['worker', *JOBS])}]")
