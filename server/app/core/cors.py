"""CORS policy for the split browser client and API origins (NFR-017, NFR-019, C-004, C-023).

The client is served from its own origin and calls the API gateway over HTTPS/JSON with the
`Authorization`, `Content-Type`, `X-Session-Key`, `X-Correlation-ID`, and `X-Request-Token`
headers. Rate-limited follow-up responses also expose `Retry-After` to the browser, and explanation
audio responses expose the `X-Audio-*` part headers the client reads (C-021, FEAT-008). Allowed
origins come from the environment-backed allowlist, never a `*` wildcard with credentials.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings

ALLOWED_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
ALLOWED_HEADERS = (
    "Authorization",
    "Content-Type",
    "X-Session-Key",
    "X-Correlation-ID",
    "X-Request-Token",
)
EXPOSED_HEADERS = (
    "X-Correlation-ID",
    "Retry-After",
    "X-Audio-Duration-Seconds",
    "X-Audio-Part-Index",
    "X-Audio-Part-Count",
)

# Local development and test runs boot the browser client on an ephemeral loopback port. This
# fallback applies only when no explicit allowlist is configured and never in production.
LOCAL_LOOPBACK_ORIGIN_REGEX = r"^http://(localhost|127\.0\.0\.1)(:\d+)?$"


def configure_cors(application: FastAPI, settings: Settings) -> None:
    """Install the CORS middleware from the configured explicit origin allowlist."""
    origins = list(settings.cors_allowed_origins)
    allow_origin_regex = None
    if not origins and settings.app_env != "production":
        allow_origin_regex = LOCAL_LOOPBACK_ORIGIN_REGEX

    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_origin_regex=allow_origin_regex,
        allow_credentials=True,
        allow_methods=list(ALLOWED_METHODS),
        allow_headers=list(ALLOWED_HEADERS),
        expose_headers=list(EXPOSED_HEADERS),
    )
