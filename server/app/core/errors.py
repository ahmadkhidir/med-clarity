"""Shared error envelope construction and exception handlers.

Responses match the OpenAPI `ErrorResponse` component: `{"error": {"code", "message",
"correlationId", "retryable"?}}`. Messages are fixed safe strings; request input, validation
details, exception text, and consultation content are never echoed (NFR-020).
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.correlation import get_correlation_id, resolve_correlation_id
from app.schemas.errors import ErrorDetail, ErrorResponse


@dataclass(frozen=True)
class ErrorSpec:
    """Safe error code, message, and retryability for an HTTP status."""

    code: str
    message: str
    retryable: bool = False


_HTTP_ERROR_SPECS: dict[int, ErrorSpec] = {
    400: ErrorSpec("bad_request", "The request is invalid."),
    401: ErrorSpec("unauthorized", "Authentication is required."),
    403: ErrorSpec("forbidden", "The request is not permitted."),
    404: ErrorSpec("not_found", "The requested resource was not found."),
    405: ErrorSpec("method_not_allowed", "The request method is not allowed for this resource."),
    408: ErrorSpec("request_timeout", "The request timed out.", retryable=True),
    409: ErrorSpec("conflict", "The request conflicts with the current resource state."),
    410: ErrorSpec("gone", "The requested resource is no longer available."),
    413: ErrorSpec("payload_too_large", "The request content exceeds the allowed size."),
    415: ErrorSpec("unsupported_media_type", "The content type is not supported."),
    422: ErrorSpec("validation_error", "The request is invalid."),
    429: ErrorSpec("rate_limited", "Too many requests. Retry after a short delay.", retryable=True),
    500: ErrorSpec("internal_error", "An unexpected server error occurred.", retryable=True),
    502: ErrorSpec("bad_gateway", "An upstream service is unavailable.", retryable=True),
    503: ErrorSpec(
        "service_unavailable", "The service is temporarily unavailable.", retryable=True
    ),
    504: ErrorSpec("gateway_timeout", "An upstream service timed out.", retryable=True),
}


def spec_for_status(status_code: int) -> ErrorSpec:
    """Return the safe envelope specification for an HTTP status code."""
    if status_code in _HTTP_ERROR_SPECS:
        return _HTTP_ERROR_SPECS[status_code]
    if status_code >= 500:
        return ErrorSpec(
            "internal_error", "An unexpected server error occurred.", retryable=True
        )
    return ErrorSpec(
        "http_error",
        "The request could not be completed.",
    )


def error_response(
    status_code: int,
    correlation_id: str,
    *,
    code: str | None = None,
    message: str | None = None,
    retryable: bool | None = None,
) -> JSONResponse:
    """Build a validated `ErrorResponse` JSON response."""
    spec = spec_for_status(status_code)
    should_retry = spec.retryable if retryable is None else retryable
    detail = ErrorDetail(
        code=code or spec.code,
        message=message or spec.message,
        correlationId=correlation_id,
        retryable=True if should_retry else None,
    )
    payload = ErrorResponse(error=detail).model_dump(exclude_none=True)
    return JSONResponse(status_code=status_code, content=payload)


def request_correlation_id(request: Request) -> str:
    """Resolve the correlation ID for an error response from request state or context."""
    state = request.scope.get("state")
    if isinstance(state, dict):
        candidate = state.get("correlation_id")
        if isinstance(candidate, str) and candidate:
            return candidate
    return get_correlation_id() or resolve_correlation_id(None)


async def http_exception_handler(
    request: Request, _exc: StarletteHTTPException
) -> JSONResponse:
    """Map framework and route HTTP exceptions to the shared error envelope."""
    return error_response(_exc.status_code, request_correlation_id(request))


async def validation_exception_handler(
    request: Request, _exc: RequestValidationError
) -> JSONResponse:
    """Return a generic validation envelope without echoing invalid input values."""
    return error_response(422, request_correlation_id(request))


def register_exception_handlers(app: FastAPI) -> None:
    """Install the shared HTTP and request-validation exception handlers."""
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore[arg-type]
