"""MedClarity FastAPI application entry point.

`uvicorn app.main:app` boots the API gateway with the C-001 health route, environment-backed
configuration, correlation IDs, shared error envelopes, and structured logging.
"""

from __future__ import annotations

from fastapi import FastAPI

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.cors import configure_cors
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import CorrelationIdMiddleware, RequestLoggingMiddleware


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API gateway application with cross-cutting middleware wired in order."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    application = FastAPI(
        title="MedClarity API",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    application.state.settings = resolved_settings

    # Last added middleware is outermost. CORS must wrap the correlation middleware so CORS headers
    # are applied to the fallback 500 envelope built there (NFR-017); correlation context wraps
    # request logging so every access log sees the same correlation ID.
    application.add_middleware(RequestLoggingMiddleware)
    application.add_middleware(CorrelationIdMiddleware)
    configure_cors(application, resolved_settings)

    register_exception_handlers(application)
    application.include_router(api_router)
    return application


app = create_app()
