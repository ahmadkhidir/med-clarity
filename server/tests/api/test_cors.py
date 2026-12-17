"""CORS behavior for the split client and API origins (C-004, NFR-017, NFR-019, NFR-020)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from fastapi import Response
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.core.cors import ALLOWED_HEADERS, ALLOWED_METHODS
from app.main import create_app

CLIENT_ORIGIN = "https://client.medclarity.example"
DISALLOWED_ORIGIN = "https://evil.example"


@contextmanager
def cors_client(**overrides: object) -> Iterator[TestClient]:
    settings = Settings(_env_file=None, **overrides)
    with TestClient(create_app(settings)) as client:
        yield client


def _preflight(client: TestClient, origin: str) -> object:
    return client.options(
        "/health",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization, content-type, "
            "x-session-key, x-correlation-id",
        },
    )


def test_allowed_origin_preflight_returns_explicit_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", f"{CLIENT_ORIGIN}/")
    settings = Settings(_env_file=None)
    assert settings.cors_allowed_origins == [CLIENT_ORIGIN]

    with TestClient(create_app(settings)) as client:
        response = _preflight(client, CLIENT_ORIGIN)

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == CLIENT_ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"
    allowed_methods = {
        method.strip() for method in response.headers["access-control-allow-methods"].split(",")
    }
    assert set(ALLOWED_METHODS) <= allowed_methods
    allowed_headers = {
        header.strip().lower()
        for header in response.headers["access-control-allow-headers"].split(",")
    }
    assert {header.lower() for header in ALLOWED_HEADERS} <= allowed_headers
    assert "vary" in response.headers


def test_follow_up_preflight_allows_request_token_header() -> None:
    """The split-origin follow-up request preflights X-Request-Token (C-023, NFR-017)."""
    with cors_client(cors_allowed_origins=[CLIENT_ORIGIN]) as client:
        response = client.options(
            "/consultations/consult-1/messages",
            headers={
                "Origin": CLIENT_ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization, content-type, "
                "x-session-key, x-correlation-id, x-request-token",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == CLIENT_ORIGIN
    allowed_headers = {
        header.strip().lower()
        for header in response.headers["access-control-allow-headers"].split(",")
    }
    assert "x-request-token" in allowed_headers


def test_rate_limited_cross_origin_response_exposes_retry_after() -> None:
    """A 429 response exposes Retry-After to the browser client (C-023, NFR-019)."""
    settings = Settings(_env_file=None, cors_allowed_origins=[CLIENT_ORIGIN])
    application = create_app(settings)

    @application.get("/probe/rate-limited")
    async def rate_limited() -> Response:
        return Response(status_code=429, headers={"Retry-After": "7"})

    with TestClient(application) as client:
        response = client.get("/probe/rate-limited", headers={"Origin": CLIENT_ORIGIN})

    assert response.status_code == 429
    assert response.headers["retry-after"] == "7"
    assert response.headers["access-control-allow-origin"] == CLIENT_ORIGIN
    exposed_headers = {
        header.strip().lower()
        for header in response.headers["access-control-expose-headers"].split(",")
    }
    assert {"retry-after", "x-correlation-id"} <= exposed_headers


def test_disallowed_origin_preflight_has_no_allow_origin_header() -> None:
    with cors_client(cors_allowed_origins=[CLIENT_ORIGIN]) as client:
        response = _preflight(client, DISALLOWED_ORIGIN)

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_actual_cross_origin_response_includes_cors_headers_for_allowed_origin() -> None:
    with cors_client(cors_allowed_origins=[CLIENT_ORIGIN]) as client:
        response = client.get("/health", headers={"Origin": CLIENT_ORIGIN})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == CLIENT_ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"
    assert "x-correlation-id" in response.headers["access-control-expose-headers"].lower()
    assert "Origin" in response.headers["vary"]


def test_actual_cross_origin_response_omits_cors_headers_for_disallowed_origin() -> None:
    with cors_client(cors_allowed_origins=[CLIENT_ORIGIN]) as client:
        response = client.get("/health", headers={"Origin": DISALLOWED_ORIGIN})

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_default_non_production_app_allows_ephemeral_loopback_client_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
    origin = "http://127.0.0.1:54321"
    with cors_client(app_env="test") as client:
        preflight = _preflight(client, origin)
        actual = client.get("/health", headers={"Origin": origin})

    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == origin
    assert actual.status_code == 200
    assert actual.headers["access-control-allow-origin"] == origin


def test_production_without_allowlist_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
    with cors_client(app_env="production") as client:
        preflight = _preflight(client, "http://localhost:3000")

    assert preflight.status_code == 400
    assert "access-control-allow-origin" not in preflight.headers


def test_unhandled_exception_keeps_cors_headers_for_allowed_origin() -> None:
    """CORS wraps the fallback 500 envelope and its correlation header (C-004, NFR-017)."""
    settings = Settings(_env_file=None, cors_allowed_origins=[CLIENT_ORIGIN])
    application = create_app(settings)

    @application.get("/probe/explode")
    async def explode() -> dict[str, str]:
        raise RuntimeError("CORS_500_SECRET_EXCEPTION")

    with TestClient(application, raise_server_exceptions=False) as client:
        response = client.get(
            "/probe/explode",
            headers={"Origin": CLIENT_ORIGIN, "X-Correlation-ID": "corr-cors-500"},
        )

    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == CLIENT_ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"
    assert response.headers["x-correlation-id"] == "corr-cors-500"
    body = response.json()
    assert body["error"]["code"] == "internal_error"
    assert body["error"]["correlationId"] == "corr-cors-500"
    assert "CORS_500_SECRET_EXCEPTION" not in response.text


def test_unhandled_exception_omits_cors_headers_for_disallowed_origin() -> None:
    settings = Settings(_env_file=None, cors_allowed_origins=[CLIENT_ORIGIN])
    application = create_app(settings)

    @application.get("/probe/explode")
    async def explode() -> dict[str, str]:
        raise RuntimeError("CORS_500_SECRET_EXCEPTION")

    with TestClient(application, raise_server_exceptions=False) as client:
        response = client.get(
            "/probe/explode",
            headers={"Origin": DISALLOWED_ORIGIN, "X-Correlation-ID": "corr-cors-evil-500"},
        )

    assert response.status_code == 500
    assert "access-control-allow-origin" not in response.headers
    assert response.headers["x-correlation-id"] == "corr-cors-evil-500"
    assert response.json()["error"]["correlationId"] == "corr-cors-evil-500"


def test_cors_allowlist_rejects_wildcard() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, cors_allowed_origins=["*"])
    with pytest.raises(ValidationError):
        Settings(_env_file=None, cors_allowed_origins="http://localhost:3000, *")
