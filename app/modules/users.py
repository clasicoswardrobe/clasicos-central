from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.auth.deps import CurrentUser, owner_only
from app.auth.router import USER_PUBLIC, check_password_strength
from app.core.audit import audit
from app.core.errors import conflict, not_found, validation
from app.core.security import hash_password
from app.core.serialize import respond, rows
from app.db import tx
from app.tables import sessions, users

router = APIRouter(tags=["users"])


class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9._\-]+$")
    full_name: str = Field(min_length=1, max_length=200)
    role: Literal["owner", "staff"] = "staff"
    password: str


class UserPatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    role: Literal["owner", "staff"] | None = None
    active: bool | None = None


class PasswordResetIn(BaseModel):
    password: str


@router.get("/users")
def list_users(user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        r = conn.execute(select(*USER_PUBLIC).order_by(users.c.username)).fetchall()
    return respond({"items": rows(r), "next_cursor": None, "total_estimate": len(r), "total_is_capped": False}, user)


@router.post("/users", status_code=201)
def create_user(body: UserIn, user: CurrentUser = Depends(owner_only)):
    check_password_strength(body.password, "password")
    if body.role == "owner":
        raise conflict("There is exactly one owner in Phase 1a.")
    try:
        with tx() as conn:
            r = conn.execute(insert(users).values(
                username=body.username.lower(), full_name=body.full_name, role=body.role,
                password_hash=hash_password(body.password), must_change_password=True, created_by=user.id,
            ).returning(*USER_PUBLIC)).first()
            audit(conn, user.id, "user.created", "user", r.id)
    except IntegrityError:
        raise conflict("That username is already taken.")
    return respond(r._mapping, user, 201)


@router.patch("/users/{user_id}")
def patch_user(user_id: UUID, body: UserPatch, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        target = conn.execute(select(users).where(users.c.id == user_id).with_for_update()).first()
        if target is None:
            raise not_found("User")
        values = body.model_dump(exclude_unset=True, exclude_none=True)
        if "role" in values and values["role"] != target.role:
            raise conflict("Role cannot be changed in Phase 1a: there is exactly one owner.")
        if target.role == "owner" and values.get("active") is False:
            raise conflict("The owner cannot be deactivated.")
        if values:
            r = conn.execute(update(users).where(users.c.id == user_id)
                             .values(**values, updated_at=func.now()).returning(*USER_PUBLIC)).first()
            if values.get("active") is False:
                conn.execute(update(sessions).where(sessions.c.user_id == user_id, sessions.c.revoked_at.is_(None))
                             .values(revoked_at=func.now()))
            audit(conn, user.id, "user.updated", "user", user_id, {"fields": sorted(values)})
        else:
            r = conn.execute(select(*USER_PUBLIC).where(users.c.id == user_id)).first()
    return respond(r._mapping, user)


@router.post("/users/{user_id}/password")
def reset_password(user_id: UUID, body: PasswordResetIn, user: CurrentUser = Depends(owner_only)):
    check_password_strength(body.password, "password")
    with tx() as conn:
        r = conn.execute(update(users).where(users.c.id == user_id).values(
            password_hash=hash_password(body.password), must_change_password=True, failed_login_count=0,
            locked_until=None, updated_at=func.now()).returning(users.c.id)).first()
        if r is None:
            raise not_found("User")
        conn.execute(update(sessions).where(sessions.c.user_id == user_id, sessions.c.revoked_at.is_(None))
                     .values(revoked_at=func.now()))
        audit(conn, user.id, "user.password_reset", "user", user_id)
    return respond({"ok": True}, user)


@router.post("/users/{user_id}/revoke-sessions")
def revoke_sessions(user_id: UUID, user: CurrentUser = Depends(owner_only)):
    with tx() as conn:
        n = conn.execute(update(sessions).where(sessions.c.user_id == user_id, sessions.c.revoked_at.is_(None))
                         .values(revoked_at=func.now())).rowcount
        audit(conn, user.id, "user.sessions_revoked", "user", user_id, {"count": n})
    return respond({"revoked": n}, user)
