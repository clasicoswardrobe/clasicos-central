from typing import Any

from sqlalchemy import Connection, insert

from app.tables import audit_events


def audit(conn: Connection, user_id, action: str, entity: str | None = None, entity_id: Any = None,
          details: dict | None = None) -> None:
    conn.execute(insert(audit_events).values(
        user_id=user_id, action=action, entity=entity,
        entity_id=str(entity_id) if entity_id is not None else None, details=details,
    ))
