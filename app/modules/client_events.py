"""Page views and errors from the web app (Phase 2, section 12).

Only the route name, the error code and the user's role are accepted. Any other field is
refused, so names, phones, addresses and amounts cannot be sent here. Events go to the server
log; there is no table and no third-party service until the team picks one."""
import logging
import re
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.auth.deps import CurrentUser, current_user

router = APIRouter(tags=["client events"])
log = logging.getLogger("clasicos.client")

# Route patterns, not URLs: '/invoices/:id', never '/invoices/2b1c...' or a query string.
ROUTE_RE = r"^/[a-z0-9\-/:]*$"


class ClientEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["page_view", "error"]
    route: str = Field(max_length=100, pattern=ROUTE_RE)
    code: str | None = Field(default=None, max_length=60, pattern=r"^[a-z0-9_]+$")


class ClientEventsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[ClientEvent] = Field(min_length=1, max_length=50)


@router.post("/client-events", status_code=204)
def client_events(body: ClientEventsIn, user: CurrentUser = Depends(current_user)):
    for e in body.events:
        if re.search(r"[0-9a-f]{8}-[0-9a-f]{4}", e.route):  # an id slipped in: keep the pattern only
            continue
        log.info("client %s route=%s code=%s role=%s", e.type, e.route, e.code or "-", user.role)
