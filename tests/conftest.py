import os
import tempfile
import uuid

# Point the app at the test database before anything imports the settings.
from app.config import Settings

_s = Settings()
os.environ["DATABASE_URL"] = _s.test_database_url
os.environ.setdefault("ATTACHMENTS_DIR", tempfile.mkdtemp(prefix="clasicos-att-"))
os.environ["BUSINESS_STATE_CODE"] = "32"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import insert, text, update  # noqa: E402

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.core.security import hash_password  # noqa: E402
from app.db import get_engine, tx  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402
from app.tables import locations, metadata, users  # noqa: E402

PASSWORD = "correct-horse-battery"
TEST_GSTIN = "32ABCDE1234F1Z5"
_HASH = hash_password(PASSWORD)


@pytest.fixture(scope="session", autouse=True)
def _schema():
    eng = get_engine()
    assert "clasicos_test" in str(eng.url), "refusing to run tests against a non-test database"
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config("alembic.ini")
    cfg.attributes["url"] = get_settings().test_database_url
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def _clean(_schema):
    names = ", ".join(t.name for t in metadata.sorted_tables)
    with tx() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
        conn.execute(insert(users).values(username="owner", full_name="Owner", role="owner", password_hash=_HASH))
        conn.execute(insert(users).values(username="staff1", full_name="Staff One", role="staff", password_hash=_HASH))
        conn.execute(insert(users).values(username="staff2", full_name="Staff Two", role="staff", password_hash=_HASH))
        seed(conn, with_owner=False)
        # The owner enters the GSTIN on the selling locations (seed leaves it empty).
        conn.execute(update(locations).where(locations.c.code.in_(["GODOWN", "STORE-1"])).values(gstin=TEST_GSTIN))
    yield


@pytest.fixture
def client():
    return TestClient(app)


def login(client, username) -> dict:
    r = client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


class Api:
    """Small helper around TestClient with a user's token."""

    def __init__(self, client, headers):
        self.c = client
        self.h = headers

    def _h(self, idem):
        h = dict(self.h)
        if idem:
            h["Idempotency-Key"] = idem if isinstance(idem, str) else str(uuid.uuid4())
        return h

    def get(self, path, **kw):
        return self.c.get("/api/v1" + path, headers=self.h, **kw)

    def post(self, path, json=None, idem=False, **kw):
        return self.c.post("/api/v1" + path, json=json, headers=self._h(idem), **kw)

    def put(self, path, json=None, **kw):
        return self.c.put("/api/v1" + path, json=json, headers=self.h, **kw)

    def patch(self, path, json=None, **kw):
        return self.c.patch("/api/v1" + path, json=json, headers=self.h, **kw)


@pytest.fixture
def owner(client):
    return Api(client, login(client, "owner"))


@pytest.fixture
def staff(client):
    return Api(client, login(client, "staff1"))


@pytest.fixture
def staff2(client):
    return Api(client, login(client, "staff2"))
