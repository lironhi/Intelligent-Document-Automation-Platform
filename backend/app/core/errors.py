"""Application error hierarchy and consistent JSON error responses."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base class for errors that carry a safe, user-facing message."""

    status_code = 400
    code = "app_error"

    def __init__(self, message: str, *, code: str | None = None, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details or {}


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "payload_too_large"


class UnsupportedFileError(AppError):
    status_code = 415
    code = "unsupported_file"


class InvalidDocumentError(AppError):
    """The file claims a supported type but cannot be read (corrupt, encrypted, too many pages)."""

    status_code = 422
    code = "invalid_document"


class MalformedEmailError(AppError):
    status_code = 422
    code = "malformed_email"


class ExcelStoreError(AppError):
    status_code = 500
    code = "excel_store_error"


class ConfigurationError(AppError):
    status_code = 503
    code = "configuration_error"


# --- Extraction / provider errors ----------------------------------------------------


class ExtractionError(AppError):
    status_code = 502
    code = "extraction_error"
    retryable = False


class ProviderUnavailableError(ExtractionError):
    code = "ai_provider_unavailable"
    retryable = True


class ProviderTimeoutError(ExtractionError):
    status_code = 504
    code = "ai_provider_timeout"
    retryable = True


class ProviderRateLimitError(ExtractionError):
    """Per-minute request or token limit still exceeded after the bounded retries."""

    status_code = 429
    code = "ai_rate_limited"
    retryable = True


class ProviderQuotaError(ExtractionError):
    """Daily (or otherwise exhausted) quota: retrying immediately cannot succeed."""

    status_code = 429
    code = "ai_quota_exhausted"


class ProviderAuthError(ExtractionError):
    status_code = 503
    code = "ai_provider_auth"


class ProviderRefusalError(ExtractionError):
    code = "ai_refusal"


class ProviderResponseError(ExtractionError):
    code = "ai_invalid_response"


class UnknownFixtureDocumentError(ExtractionError):
    status_code = 422
    code = "demo_unknown_document"


def _error_body(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details or {}}}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=_error_body(exc.code, exc.message, exc.details))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"location": ".".join(str(p) for p in err.get("loc", [])), "message": err.get("msg", "")}
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=_error_body("request_validation_error", "The request is invalid.", {"errors": errors}),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(status_code=exc.status_code, content=_error_body(f"http_{exc.status_code}", message))

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content=_error_body("internal_error", "An unexpected error occurred. Check the server logs."),
        )
