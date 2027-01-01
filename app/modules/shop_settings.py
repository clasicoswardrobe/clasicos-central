"""Texts written once for every product page: shipping, returns and the disclaimer
(docs/product-page-design.md, R-1). Everyone signed in reads them; only the owner changes them."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.auth.deps import CurrentUser, current_user, owner_only
from app.core.audit import audit
from app.core.serialize import respond
from app.db import tx
from app.tables import SHOP_TEXT_KEYS, shop_settings

router = APIRouter(tags=["settings"])


class ShopTexts(BaseModel):
    shipping: str | None = Field(default=None, max_length=2000, description="Shipping policy, plain text")
    returns: str | None = Field(default=None, max_length=2000, description="Returns policy, plain text")
    disclaimer: str | None = Field(default=None, max_length=2000, description="Disclaimer, plain text")


def _read(conn) -> dict:
    found = {r.key: r.value for r in conn.execute(select(shop_settings.c.key, shop_settings.c.value))}
    return {k: found.get(k) for k in SHOP_TEXT_KEYS}


@router.get("/shop-settings")
def get_shop_settings(user: CurrentUser = Depends(current_user)):
    with tx() as conn:
        return respond(_read(conn), user)


@router.put("/shop-settings")
def put_shop_settings(body: ShopTexts, user: CurrentUser = Depends(owner_only)):
    """Saves all three texts; an empty text is removed from the product page."""
    with tx() as conn:
        before = _read(conn)
        changed = []
        for k in SHOP_TEXT_KEYS:
            val = (getattr(body, k) or "").strip() or None
            if val != before[k]:
                changed.append(k)
                stmt = insert(shop_settings).values(key=k, value=val, updated_by=user.id)
                conn.execute(
                    stmt.on_conflict_do_update(
                        index_elements=[shop_settings.c.key],
                        set_={"value": val, "updated_by": user.id, "updated_at": func.now()},
                    )
                )
        if changed:
            audit(conn, user.id, "shop_settings.updated", "shop_settings", None, {"fields": changed})
        out = _read(conn)
    return respond(out, user)
