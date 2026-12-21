from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import func, select, update

from app.config import get_settings
from app.core.errors import AppError, forbidden
from app.core.security import token_hash
from app.db import tx
from app.tables import sessions, users

# Paths a user with a temporary password may still call.
_PASSWORD_CHANGE_PATHS = {"/api/v1/me", "/api/v1/me/password", "/api/v1/auth/logout"}
SESSION_COOKIE = "cc_session"
CSRF_HEADER = "x-csrf"
_UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    username: str
    full_name: str
    role: str
    session_id: UUID
    must_change_password: bool

    @property
    def is_owner(self) -> bool:
        return self.role == "owner"


def _unauth() -> AppError:
    return AppError("unauthenticated", "Sign in again: the token is missing, expired or not valid.")


def current_user(request: Request) -> CurrentUser:
    # A Bearer header (Postman, scripts) wins; otherwise the web app's httpOnly cookie.
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    else:
        token = request.cookies.get(SESSION_COOKIE, "")
        # CSRF: a cookie-authenticated write must carry a header a cross-site form cannot set.
        if token and request.method in _UNSAFE and request.headers.get(CSRF_HEADER) != "1":
            raise forbidden("Missing X-CSRF header.")
    if not token:
        raise _unauth()
    s = get_settings()
    with tx() as conn:
        r = conn.execute(
            select(sessions.c.id.label("sid"), sessions.c.expires_at, sessions.c.max_expires_at,
                   sessions.c.last_used_at, users.c.id, users.c.username, users.c.full_name, users.c.role,
                   users.c.must_change_password, func.now().label("now"))
            .join(users, users.c.id == sessions.c.user_id)
            .where(sessions.c.token_hash == token_hash(token), sessions.c.revoked_at.is_(None),
                   sessions.c.expires_at > func.now(), users.c.active.is_(True))
        ).first()
        if r is None:
            raise _unauth()
        # Sliding expiry: 8 hours from last use, never past 24 hours from login.
        if r.now - r.last_used_at > timedelta(seconds=60):
            new_exp = min(r.now + timedelta(hours=s.session_hours), r.max_expires_at)
            conn.execute(update(sessions).where(sessions.c.id == r.sid)
                         .values(expires_at=new_exp, last_used_at=r.now))
    user = CurrentUser(r.id, r.username, r.full_name, r.role, r.sid, r.must_change_password)
    if user.must_change_password and request.url.path not in _PASSWORD_CHANGE_PATHS:
        raise forbidden("Change your password before continuing (POST /api/v1/me/password).")
    return user


def owner_only(user: CurrentUser = Depends(current_user)) -> CurrentUser:
    if not user.is_owner:
        raise forbidden()
    return user
