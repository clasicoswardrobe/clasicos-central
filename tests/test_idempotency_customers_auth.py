"""12.1 items 13 (idempotency), 14 (customer data), 15 (login)."""
import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select

from app.db import tx
from app.tables import audit_events, customers, invoices, sessions
from tests.conftest import PASSWORD
from tests.helpers import loc, purchase, variant


# ---- idempotency

def test_repeat_key_returns_original_and_creates_nothing(owner):
    v = variant(owner)
    purchase(owner, [(v["id"], 5, 100)])
    body = {"location_id": loc(owner), "payment_type": "cash", "lines": [{"variant_id": v["id"], "qty": "1"}]}
    r1 = owner.post("/invoices", body, idem="retry-1")
    r2 = owner.post("/invoices", body, idem="retry-1")
    assert r1.status_code == 201 and r2.status_code == 200
    assert r2.headers["Idempotent-Replayed"] == "true"
    assert r1.json() == r2.json()
    with tx() as conn:
        assert conn.execute(select(func.count()).select_from(invoices)).scalar() == 1
    # Same key, different body: refused
    r3 = owner.post("/invoices", {**body, "coupon_code": "X"}, idem="retry-1")
    assert r3.status_code == 409


def test_concurrent_same_key_creates_one(owner):
    v = variant(owner)
    purchase(owner, [(v["id"], 5, 100)])
    body = {"location_id": loc(owner), "payment_type": "cash", "lines": [{"variant_id": v["id"], "qty": "1"}]}
    barrier = threading.Barrier(5)

    def one(_):
        barrier.wait()
        return owner.post("/invoices", body, idem="same-key").json()["invoice_number"]

    with ThreadPoolExecutor(5) as ex:
        numbers = set(ex.map(one, range(5)))
    assert len(numbers) == 1
    with tx() as conn:
        assert conn.execute(select(func.count()).select_from(invoices)).scalar() == 1


def test_key_is_required_for_invoices_and_purchases(owner):
    assert owner.post("/invoices", {"location_id": loc(owner), "payment_type": "cash", "lines": []}).status_code == 422
    assert owner.post("/expenses", {}).json()["error"]["details"][0]["field"] == "Idempotency-Key"


def test_failed_request_can_be_retried_with_same_key(owner):
    v = variant(owner)
    body = {"location_id": loc(owner), "payment_type": "cash", "lines": [{"variant_id": v["id"], "qty": "1"}]}
    assert owner.post("/invoices", body, idem="k2").status_code == 409   # no stock yet
    purchase(owner, [(v["id"], 1, 100)])
    assert owner.post("/invoices", body, idem="k2").status_code == 201


# ---- customer data

def test_customer_data_encrypted_and_lookup_by_phone(owner, staff):
    r = staff.post("/customers", {"name": "Meera", "phone": "+91 98765 43210", "email": "Meera@Example.com",
                                  "address": "12 MG Road, Kochi", "state_code": "32", "marketing_consent": "yes"})
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["phone"] == "+919876543210" and c["email"] == "meera@example.com" and c["marketing_consent_at"]
    with tx() as conn:
        raw = conn.execute(select(customers).where(customers.c.id == c["id"])).first()
    for blob, plain in ((raw.phone_encrypted, b"9876543210"), (raw.email_encrypted, b"meera"),
                        (raw.address_encrypted, b"MG Road")):
        assert plain not in bytes(blob)
    for q in ("09876543210", "9876543210", "+919876543210"):
        hits = staff.get("/customers", params={"q": q}).json()["items"]
        assert [h["id"] for h in hits] == [c["id"]]
    dup = staff.post("/customers", {"name": "Other", "phone": "9876543210"})
    assert dup.status_code == 409 and dup.json()["error"]["details"]["existing_id"] == c["id"]
    staff.get(f"/customers/{c['id']}")
    with tx() as conn:
        assert conn.execute(select(audit_events).where(audit_events.c.action == "customer.viewed")).first()


def test_card_and_aadhaar_refused(staff):
    for body in ({"name": "A", "phone": "9876543210", "card_number": "4111"},
                 {"name": "A", "phone": "9876543210", "address": "card 4111 1111 1111 1111"},
                 {"name": "A", "phone": "9876543210", "aadhaar": "1234"}):
        r = staff.post("/customers", body)
        assert r.status_code == 422 and "Aadhaar" in r.json()["error"]["message"], body


def test_phone_validation(staff):
    assert staff.post("/customers", {"name": "A", "phone": "12345"}).status_code == 422


# ---- login

def test_lockout_after_five_failures_and_no_enumeration(client):
    bad_known = client.post("/api/v1/auth/login", json={"username": "staff1", "password": "wrong-password"})
    bad_unknown = client.post("/api/v1/auth/login", json={"username": "nobody", "password": "wrong-password"})
    assert bad_known.status_code == bad_unknown.status_code == 401
    assert bad_known.json() == bad_unknown.json()
    for _ in range(4):
        client.post("/api/v1/auth/login", json={"username": "staff1", "password": "wrong-password"})
    r = client.post("/api/v1/auth/login", json={"username": "staff1", "password": PASSWORD})
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
    with tx() as conn:
        assert conn.execute(select(audit_events).where(audit_events.c.action == "auth.locked")).first()


def test_tokens_stored_hashed_and_logout_revokes(client):
    r = client.post("/api/v1/auth/login", json={"username": "owner", "password": PASSWORD})
    token = r.json()["token"]
    assert len(token) >= 43
    with tx() as conn:
        stored = conn.execute(select(sessions.c.token_hash)).scalars().all()
    assert token not in stored and hashlib.sha256(token.encode()).hexdigest() in stored
    h = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/me", headers=h).status_code == 200
    client.post("/api/v1/auth/logout", headers=h)
    assert client.get("/api/v1/me", headers=h).status_code == 401


def test_new_user_must_change_password(owner, client):
    r = owner.post("/users", {"username": "newbie", "full_name": "New", "role": "staff", "password": "temporary-pass-1"})
    assert r.status_code == 201 and r.json()["must_change_password"] is True
    assert owner.post("/users", {"username": "x2", "full_name": "X", "password": "short"}).status_code == 422
    t = client.post("/api/v1/auth/login", json={"username": "newbie", "password": "temporary-pass-1"}).json()["token"]
    h = {"Authorization": f"Bearer {t}"}
    assert client.get("/api/v1/products", headers=h).status_code == 403
    assert client.post("/api/v1/me/password", headers=h, json={"current_password": "temporary-pass-1",
                                                               "new_password": "a-better-password"}).status_code == 200
    assert client.get("/api/v1/products", headers=h).status_code == 200
    # Owner reset signs the user out
    uid = client.get("/api/v1/me", headers=h).json()["id"]
    owner.post(f"/users/{uid}/password", {"password": "reset-password-9"})
    assert client.get("/api/v1/me", headers=h).status_code == 401
