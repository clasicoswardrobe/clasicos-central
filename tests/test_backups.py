"""12.1 item 17: restore test passes on the latest backup."""
import shutil
import subprocess

import pytest

from app.config import get_settings
from app.jobs import tasks
from tests.helpers import invoice, purchase, variant


def _docker_ok() -> bool:
    if not shutil.which("docker"):
        return False
    return subprocess.run(["docker", "compose", "exec", "-T", "db", "true"], capture_output=True).returncode == 0


@pytest.mark.skipif(not _docker_ok(), reason="needs the docker compose db service")
def test_backup_and_restore_check(owner, tmp_path, monkeypatch):
    v = variant(owner)
    purchase(owner, [(v["id"], 3, 100)])
    invoice(owner, [(v["id"], 1, None)])
    s = get_settings()
    monkeypatch.setattr(s, "backup_dir", str(tmp_path))
    monkeypatch.setattr(s, "pg_dump_cmd", "docker compose exec -T db pg_dump -U clasicos --no-owner clasicos_test")
    b = tasks.backup()
    assert b["status"] == "ok" and b["size_bytes"] > 0
    raw = open(b["path"], "rb").read()
    assert b"CREATE TABLE" not in raw                 # encrypted at rest
    r = tasks.backup_verify()
    assert r == {"status": "ok", "problems": {}}
    st = owner.get("/admin/backups").json()
    assert st["last_backup"]["status"] == "ok" and st["last_verify"]["status"] == "ok"
