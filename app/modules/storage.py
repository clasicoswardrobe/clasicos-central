"""Encrypted attachment storage on the local filesystem (swap for object storage later).
Files are encrypted with AES-256-GCM before they are written."""
import hashlib
import os
import uuid
from pathlib import Path

from sqlalchemy import Connection, insert, select

from app.config import get_settings
from app.core.crypto import decrypt_bytes, encrypt_bytes
from app.core.errors import not_found, validation
from app.tables import attachments

BILL_TYPES = {"application/pdf", "image/jpeg", "image/png", "image/webp"}
_MAGIC = {
    "application/pdf": [b"%PDF"],
    "image/jpeg": [b"\xff\xd8\xff"],
    "image/png": [b"\x89PNG"],
    "image/webp": [b"RIFF"],
    "application/zip": [b"PK\x03\x04", b"PK\x05\x06"],
}


def sniff(data: bytes, declared: str) -> str:
    for ctype, sigs in _MAGIC.items():
        if any(data.startswith(s) for s in sigs):
            return ctype
    return declared


def _root() -> Path:
    p = Path(get_settings().attachments_dir)
    p.mkdir(parents=True, exist_ok=True)
    return p


def save(conn: Connection, user_id, data: bytes, file_name: str, content_type: str, purpose: str,
         allowed: set[str] | None = None, max_bytes: int | None = None) -> dict:
    max_bytes = max_bytes or get_settings().attachment_max_bytes
    if len(data) == 0:
        raise validation("The file is empty.", "file")
    if len(data) > max_bytes:
        raise validation(f"The file is larger than {max_bytes // (1024 * 1024)} MB.", "file")
    ctype = sniff(data, content_type or "application/octet-stream")
    if allowed is not None and ctype not in allowed:
        raise validation(f"File type {ctype} is not allowed.", "file")
    key = f"{purpose}/{uuid.uuid4()}"
    path = _root() / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encrypt_bytes(data, aad=key.encode()))
    os.chmod(path, 0o600)
    r = conn.execute(insert(attachments).values(
        file_name=os.path.basename(file_name or "file")[:200], content_type=ctype, size_bytes=len(data),
        storage_key=key, sha256=hashlib.sha256(data).hexdigest(), purpose=purpose, created_by=user_id,
    ).returning(attachments)).first()
    return dict(r._mapping)


def load(conn: Connection, attachment_id) -> tuple[dict, bytes]:
    r = conn.execute(select(attachments).where(attachments.c.id == attachment_id)).first()
    if r is None:
        raise not_found("Attachment")
    blob = (_root() / r.storage_key).read_bytes()
    return dict(r._mapping), decrypt_bytes(blob, aad=r.storage_key.encode())
