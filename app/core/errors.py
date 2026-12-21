from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

STATUS = {
    "validation_failed": 422,
    "unauthenticated": 401,
    "forbidden": 403,
    "not_found": 404,
    "conflict": 409,
    "insufficient_stock": 409,
    "number_series_missing": 500,
    "rate_limited": 429,
}


class AppError(Exception):
    def __init__(self, code: str, message: str, details: Any = None, status: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details
        self.status = status or STATUS.get(code, 400)


def validation(message: str, field: str | None = None, details: list | None = None) -> AppError:
    if details is None:
        details = [{"field": field, "message": message}] if field else []
    return AppError("validation_failed", message, details)


def not_found(what: str = "Item") -> AppError:
    return AppError("not_found", f"{what} not found.")


def conflict(message: str, details: Any = None) -> AppError:
    return AppError("conflict", message, details)


def forbidden(message: str = "Your role does not allow this action.") -> AppError:
    return AppError("forbidden", message)


def envelope(code: str, message: str, details: Any = None) -> dict:
    body: dict = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return body


def field_path(loc) -> str | None:
    """('body', 'lines', 0, 'qty') -> 'lines[0].qty', the same form hand-written errors use."""
    out = ""
    for p in loc:
        if p in ("body", "query", "path", "header"):
            continue
        if isinstance(p, int):
            out += f"[{p}]"
        else:
            out += f".{p}" if out else str(p)
    return out or None


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_req: Request, exc: AppError):
        return JSONResponse(envelope(exc.code, exc.message, exc.details), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(_req: Request, exc: RequestValidationError):
        details = []
        for e in exc.errors():
            details.append({"field": field_path(e.get("loc", [])), "message": e.get("msg")})
        return JSONResponse(
            envelope("validation_failed", "Some fields are missing or wrong.", details), status_code=422
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_req: Request, exc: StarletteHTTPException):
        code = {401: "unauthenticated", 403: "forbidden", 404: "not_found", 405: "not_found"}.get(
            exc.status_code, "conflict"
        )
        return JSONResponse(envelope(code, str(exc.detail)), status_code=exc.status_code)
