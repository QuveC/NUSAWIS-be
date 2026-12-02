"""Format error seragam (SDD 8.1 & 6.3).

Semua error API dibalas dengan bentuk yang sama:

    {
      "error": {
        "code": "VALIDATION_FAILED",
        "message": "Data tidak valid",
        "details": { "score": "Input should be less than or equal to 5" }
      }
    }

Di kode, cukup `raise NotFound("Destinasi tidak ditemukan")` dan sejenisnya.
Handler di bawah (didaftarkan di app/main.py) yang mengubahnya jadi JSON.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

# Kode error per status HTTP, dipakai juga untuk error bawaan FastAPI (404 route, 405, ...).
CODE_BY_STATUS = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: "VALIDATION_FAILED",
    429: "TOO_MANY_REQUESTS",
    500: "INTERNAL_ERROR",
    503: "SERVICE_UNAVAILABLE",
}


class ApiError(Exception):
    """Error yang sengaja dikirim ke client. Turunannya ada di bawah."""

    status_code = 400

    def __init__(
        self,
        message: str,
        *,
        details: dict | None = None,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.details = details or {}
        self.headers = headers

    @property
    def code(self) -> str:
        return CODE_BY_STATUS[self.status_code]


class BadRequest(ApiError):
    status_code = 400


class Unauthorized(ApiError):
    status_code = 401


class Forbidden(ApiError):
    status_code = 403


class NotFound(ApiError):
    status_code = 404


class Conflict(ApiError):
    status_code = 409


class ValidationFailed(ApiError):
    """422 dengan pesan per field, mis. ValidationFailed({"category_id": "Kategori tidak ditemukan"})."""

    status_code = 422

    def __init__(self, details: dict[str, str], message: str = "Data tidak valid"):
        super().__init__(message, details=details)


class TooManyRequests(ApiError):
    status_code = 429

    def __init__(self, message: str, retry_after: int):
        super().__init__(message, headers={"Retry-After": str(max(retry_after, 1))})


class ServiceUnavailable(ApiError):
    status_code = 503


# ---------------- Handler ----------------


def error_response(status_code: int, message: str, details: dict | None = None, headers=None):
    code = CODE_BY_STATUS.get(status_code, "ERROR")
    body = {"error": {"code": code, "message": message, "details": details or {}}}
    return JSONResponse(status_code=status_code, content=body, headers=headers)


def _field_name(location: tuple) -> str:
    """('body', 'score') -> 'score';  ('query', 'page') -> 'page'."""
    parts = [str(part) for part in location if part not in ("body", "query", "path", "cookie")]
    return ".".join(parts) or "request"


def _clean_message(message: str) -> str:
    # Pesan dari validator buatan sendiri diawali "Value error, " oleh Pydantic.
    return message.removeprefix("Value error, ")


async def _handle_api_error(_: Request, exc: ApiError):
    return error_response(exc.status_code, exc.message, exc.details, exc.headers)


async def _handle_validation_error(_: Request, exc: RequestValidationError):
    details: dict[str, str] = {}
    for error in exc.errors():
        details.setdefault(_field_name(error["loc"]), _clean_message(error["msg"]))
    return error_response(422, "Data tidak valid", details)


async def _handle_http_error(_: Request, exc: StarletteHTTPException):
    # Error bawaan framework, mis. URL tidak ada (404) atau method salah (405).
    messages = {404: "Halaman tidak ditemukan", 405: "Method tidak diizinkan"}
    message = messages.get(exc.status_code, str(exc.detail))
    return error_response(exc.status_code, message, headers=getattr(exc, "headers", None))


async def _handle_unexpected_error(_: Request, exc: Exception):
    logger.exception("Error tidak terduga: %s", exc)
    return error_response(500, "Terjadi kesalahan pada server")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _handle_api_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_error)
    app.add_exception_handler(Exception, _handle_unexpected_error)
