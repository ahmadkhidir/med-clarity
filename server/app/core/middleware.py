"""ASGI middleware for correlation IDs, safe error fallbacks, and request logs."""

from __future__ import annotations

import logging
import time
from typing import Any

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.correlation import (
    CORRELATION_ID_HEADER,
    reset_correlation_id,
    resolve_correlation_id,
    set_correlation_id,
)
from app.core.errors import error_response

logger = logging.getLogger("medclarity.api")


def _header_value(scope: Scope, header_name: bytes) -> str | None:
    """Read the first matching request header without exposing other headers to logs."""
    headers: list[tuple[bytes, bytes]] = scope.get("headers", [])
    for key, value in headers:
        if key.lower() == header_name:
            return value.decode("latin-1")
    return None


class CorrelationIdMiddleware:
    """Accept or generate `X-Correlation-ID` and propagate it on every response (C-001).

    Unhandled exceptions are converted here, inside the user middleware stack, so the C-001 error
    envelope and correlation header are still returned for a 500 response.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = _header_value(scope, CORRELATION_ID_HEADER.lower().encode("ascii"))
        correlation_id = resolve_correlation_id(incoming)
        token = set_correlation_id(correlation_id)
        state = scope.setdefault("state", {})
        if isinstance(state, dict):
            state["correlation_id"] = correlation_id

        response_started = False

        async def send_with_correlation_id(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                headers = MutableHeaders(scope=message)
                headers[CORRELATION_ID_HEADER] = correlation_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_correlation_id)
        except Exception as exc:
            if response_started:
                raise
            logger.error("unhandled_exception", extra={"error_type": type(exc).__name__})
            response = error_response(500, correlation_id)
            await response(scope, receive, send_with_correlation_id)
        finally:
            reset_correlation_id(token)


class RequestLoggingMiddleware:
    """Emit one structured access log per HTTP request without query, headers, or body."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started_at = time.perf_counter()
        status_code: int | None = None
        error_type: str | None = None

        async def send_with_status(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, send_with_status)
        except Exception as exc:
            error_type = type(exc).__name__
            raise
        finally:
            route = scope.get("route")
            route_path: Any = getattr(route, "path", None)
            extra: dict[str, Any] = {
                "http_method": scope.get("method", ""),
                "route": route_path if isinstance(route_path, str) else "unmatched",
                "status_code": status_code if status_code is not None else 500,
                "duration_ms": round((time.perf_counter() - started_at) * 1000, 2),
            }
            if error_type is not None:
                extra["error_type"] = error_type
            logger.info("http_request", extra=extra)
