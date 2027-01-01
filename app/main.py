import json
from datetime import UTC, datetime

from fastapi import Depends, FastAPI, Request

from app.core.errors import AppError, install_handlers
from app.core.validators import find_sensitive

API = "/api/v1"


async def reject_card_and_aadhaar(request: Request) -> None:
    """Refuse any JSON body that carries a card or Aadhaar number (sections 4.15, 9.4)."""
    if request.method not in ("POST", "PUT", "PATCH"):
        return
    if not request.headers.get("content-type", "").startswith("application/json"):
        return
    raw = await request.body()
    if not raw:
        return
    try:
        data = json.loads(raw)
    except ValueError:
        return  # FastAPI reports the malformed body itself
    hit = find_sensitive(data)
    if hit:
        raise AppError(
            "validation_failed",
            "Card numbers and Aadhaar numbers must not be sent or stored.",
            [{"field": hit, "message": "card or Aadhaar number refused"}],
        )


def create_app() -> FastAPI:
    from app.auth.router import router as auth_router
    from app.modules import (
        alerts,
        catalogue,
        client_events,
        counts,
        customers,
        expenses,
        gst_filings,
        gst_rates,
        health,
        home,
        imports,
        locations,
        purchasing,
        reports,
        shop_settings,
        users,
    )
    from app.modules.finance import held_rows, ledger_api, sku_costs
    from app.modules.sales import credit_notes, invoices
    from app.modules.stock import router as stock

    app = FastAPI(
        title="Clasicos Central API",
        version="2",
        description="Phase 1a: catalogue, stock ledger, purchases, GST invoices, returns, counts, "
        "write-offs, expenses, alerts. Money is integer paise; quantities are decimal strings.",
        dependencies=[Depends(reject_card_and_aadhaar)],
        openapi_url=f"{API}/openapi.json",
        docs_url=f"{API}/docs",
        redoc_url=None,
    )
    install_handlers(app)
    for r in (
        health.router,
        auth_router,
        users.router,
        locations.router,
        catalogue.router,
        purchasing.router,
        stock.router,
        counts.router,
        customers.router,
        invoices.router,
        credit_notes.router,
        expenses.router,
        alerts.router,
        imports.router,
        reports.router,
        gst_rates.router,
        gst_filings.router,
        shop_settings.router,
        home.router,
        client_events.router,
        held_rows.router,
        ledger_api.router,
        sku_costs.router,
    ):
        app.include_router(r, prefix=API)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Cache-Control"] = resp.headers.get("Cache-Control", "no-store")
        # The client compares this with its own clock and warns when they differ (Phase 2, 8.9).
        resp.headers["X-Server-Time"] = datetime.now(UTC).isoformat(timespec="seconds")
        resp.headers["Access-Control-Expose-Headers"] = "X-Server-Time, Idempotent-Replayed"
        return resp

    return app


app = create_app()
