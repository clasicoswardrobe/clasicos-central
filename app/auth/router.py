from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, insert, select, update

from app.auth.deps import CurrentUser, current_user
from app.config import get_settings
from app.core.audit import audit
from app.core.errors import AppError, validation
from app.core.security import MIN_PASSWORD_LEN, hash_password, new_token, token_hash, verify_password
from app.core.serialize import respond
from app.db import tx
from app.tables import login_failures, sessions, users

router = APIRouter(tags=["auth"])

USER_PUBLIC = [users.c.id, users.c.username, users.c.full_name, users.c.role, users.c.active,
               users.c.must_change_password, users.c.last_login_at, users.c.created_at]


class LoginIn(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=500)


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str


def check_password_strength(pw: str, field: str = "new_password") -> None:
    if len(pw) < MIN_PASSWORD_LEN:
        raise validation(f"Password must be at least {MIN_PASSWORD_LEN} characters.", field)


@router.post("/auth/login")
def login(body: LoginIn):
    s = get_settings()
    username = body.username.strip().lower()
    bad = AppError("unauthenticated", "Username or password is wrong.")
    failure: AppError | None = None
    with tx() as conn:
        window = func.now() - timedelta(minutes=s.login_window_minutes)
        recent = conn.execute(select(func.count()).select_from(login_failures).where(
            login_failures.c.username == username, login_failures.c.at > window)).scalar_one()
        u = conn.execute(select(users).where(users.c.username == username)).first()
        locked = u is not None and u.locked_until is not None and conn.execute(
            select(u.locked_until > func.now())).scalar_one()
        if recent >= s.login_max_failures or locked:
            raise AppError("rate_limited", "Too many failed attempts. Try again in 15 minutes.")
        ok = verify_password(body.password, u.password_hash if u else None)
        if not ok or not u.active:
            conn.execute(insert(login_failures).values(username=username))
            if u is not None:
                count = recent + 1
                values = {"failed_login_count": count}
                if count >= s.login_max_failures:
                    values["locked_until"] = func.now() + timedelta(minutes=s.login_window_minutes)
                    audit(conn, u.id, "auth.locked", "user", u.id)
                conn.execute(update(users).where(users.c.id == u.id).values(**values))
                audit(conn, u.id, "auth.login_failed", "user", u.id)
            failure = bad
        else:
            conn.execute(delete(login_failures).where(login_failures.c.username == username))
            token = new_token()
            now = conn.execute(select(func.now())).scalar_one()
            sess = conn.execute(insert(sessions).values(
                user_id=u.id, token_hash=token_hash(token), created_by=u.id,
                expires_at=now + timedelta(hours=s.session_hours),
                max_expires_at=now + timedelta(hours=s.session_max_hours),
            ).returning(sessions.c.expires_at)).first()
            conn.execute(update(users).where(users.c.id == u.id).values(
                last_login_at=now, failed_login_count=0, locked_until=None))
            audit(conn, u.id, "auth.login", "user", u.id)
            user = conn.execute(select(*USER_PUBLIC).where(users.c.id == u.id)).first()
    if failure:  # raised after commit so the failure is recorded
        raise failure
    return respond({"token": token, "expires_at": sess.expires_at, "user": user._mapping}, None)


@router.post("/auth/logout")
def logout(user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        conn.execute(update(sessions).where(sessions.c.id == user.session_id).values(revoked_at=func.now()))
        audit(conn, user.id, "auth.logout", "user", user.id)
    return respond({"ok": True}, user)


@router.get("/me")
def me(user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        u = conn.execute(select(*USER_PUBLIC).where(users.c.id == user.id)).first()
    return respond({**u._mapping, "daily_summary_url": "/api/v1/me/daily-summary"}, user)


@router.post("/me/password")
def change_own_password(body: PasswordChangeIn, user: CurrentUser = Depends(current_user)):
    check_password_strength(body.new_password)
    with tx() as conn:
        u = conn.execute(select(users.c.password_hash).where(users.c.id == user.id)).first()
        if not verify_password(body.current_password, u.password_hash):
            raise validation("Current password is wrong.", "current_password")
        if body.current_password == body.new_password:
            raise validation("New password must be different.", "new_password")
        conn.execute(update(users).where(users.c.id == user.id).values(
            password_hash=hash_password(body.new_password), must_change_password=False, updated_at=func.now()))
        # Sign out other sessions; keep this one.
        conn.execute(update(sessions).where(sessions.c.user_id == user.id, sessions.c.id != user.session_id,
                                            sessions.c.revoked_at.is_(None)).values(revoked_at=func.now()))
        audit(conn, user.id, "auth.password_changed", "user", user.id)
    return respond({"ok": True}, user)
