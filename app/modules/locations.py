from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import Connection, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.auth.deps import CurrentUser, current_user, owner_only
from app.core import validators as v
from app.core.audit import audit
from app.core.errors import conflict, not_found, validation
from app.core.serialize import respond, rows
from app.db import tx
from app.tables import locations

router = APIRouter(tags=["locations"])

LocationType = Literal["godown", "store", "manufacturer", "marketplace", "damaged"]


class LocationIn(BaseModel):
    code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Z0-9\-_]+$")
    name: str = Field(min_length=1, max_length=200)
    type: LocationType
    state_code: str
    gstin: str | None = None
    address: str | None = None


class LocationPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    type: LocationType | None = None
    state_code: str | None = None
    gstin: str | None = None
    address: str | None = None
    active: bool | None = None


def get_location(conn: Connection, location_id) -> dict:
    r = conn.execute(select(locations).where(locations.c.id == location_id)).first()
    if r is None:
        raise not_found("Location")
    return dict(r._mapping)


def damaged_location(conn: Connection) -> dict:
    r = conn.execute(select(locations).where(locations.c.code == "DAMAGED")).first()
    if r is None:
        raise conflict("The DAMAGED location is not set up.")
    return dict(r._mapping)


@router.get("/locations")
def list_locations(user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        r = conn.execute(select(locations).order_by(locations.c.code)).fetchall()
    return respond({"items": rows(r), "next_cursor": None, "total_estimate": len(r), "total_is_capped": False}, user)


@router.post("/locations", status_code=201)
def create_location(body: LocationIn, user: CurrentUser = Depends(owner_only)):
    state = v.state_code(body.state_code, required=True)
    gstin = _check_gstin(v.gstin(body.gstin), state, body.type)
    try:
        with tx() as conn:
            r = conn.execute(insert(locations).values(
                code=body.code, name=body.name, type=body.type, state_code=state, gstin=gstin,
                address=body.address, created_by=user.id).returning(locations)).first()
            audit(conn, user.id, "location.created", "location", r.id,
                  {"code": body.code, "type": body.type, "state_code": state, "gstin": gstin})
    except IntegrityError:
        raise conflict("A location with that code already exists.")
    return respond(r._mapping, user, 201)


@router.patch("/locations/{location_id}")
def patch_location(location_id: UUID, body: LocationPatch, user: CurrentUser = Depends(owner_only)):
    values = body.model_dump(exclude_unset=True)
    with tx() as conn:
        cur = get_location(conn, location_id)
        if "type" in values and values["type"] != cur["type"] and (cur["type"] == "damaged" or values["type"] == "damaged"):
            raise conflict("The type of the damaged location cannot be changed.")
        if "state_code" in values:
            values["state_code"] = v.state_code(values["state_code"], required=True)
        if "gstin" in values:
            values["gstin"] = v.gstin(values["gstin"])
        new_type = values.get("type", cur["type"])
        _check_gstin(values.get("gstin", cur["gstin"]), values.get("state_code", cur["state_code"]), new_type)
        changed = {k: (cur[k], val) for k, val in values.items() if cur[k] != val}
        if "gstin" in changed and cur["gst_certificate_attachment_id"]:
            # The certificate on file belongs to the old number; upload the new one.
            values["gst_certificate_attachment_id"] = None
            changed["gst_certificate_attachment_id"] = (cur["gst_certificate_attachment_id"], None)
        r = conn.execute(update(locations).where(locations.c.id == location_id)
                         .values(**values, updated_at=func.now()).returning(locations)).first()
        if changed:
            audit(conn, user.id, "location.gstin_changed" if "gstin" in changed else "location.updated",
                  "location", location_id, {k: {"from": str(a) if a is not None else None,
                                                "to": str(b) if b is not None else None}
                                            for k, (a, b) in changed.items()})
    return respond(r._mapping, user)


def _check_gstin(gstin: str | None, state: str, typ: str) -> str | None:
    """GSTIN is optional until invoices are issued (invoicing refuses a location without one),
    but when given it must belong to the location's state."""
    if gstin and gstin[:2] != state:
        raise validation(f"GSTIN starts with state code {gstin[:2]}, but the location is in state {state}.", "gstin")
    if gstin and typ in ("damaged", "manufacturer", "marketplace"):
        raise validation("Only a store or godown location carries the business GSTIN.", "gstin")
    return gstin


@router.post("/locations/{location_id}/gst-certificate", status_code=201)
def upload_gst_certificate(location_id: UUID, file: UploadFile = File(...), user: CurrentUser = Depends(owner_only)):
    """Store the GST registration certificate (PDF or image) for the location's current GSTIN."""
    from app.modules import storage
    data = file.file.read(storage.get_settings().attachment_max_bytes + 1)
    with tx() as conn:
        cur = conn.execute(select(locations).where(locations.c.id == location_id).with_for_update()).first()
        if cur is None:
            raise not_found("Location")
        if not cur.gstin:
            raise conflict("Enter the location's GSTIN before uploading its certificate.")
        att = storage.save(conn, user.id, data, file.filename, file.content_type, "gst_certificate",
                           allowed=storage.BILL_TYPES)
        r = conn.execute(update(locations).where(locations.c.id == location_id).values(
            gst_certificate_attachment_id=att["id"], updated_at=func.now()).returning(locations)).first()
        audit(conn, user.id, "location.gst_certificate_uploaded", "location", location_id,
              {"gstin": cur.gstin, "attachment_id": str(att["id"]), "sha256": att["sha256"]})
    return respond(r._mapping, user, 201)
