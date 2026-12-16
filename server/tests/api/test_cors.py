"""CORS behavior for the split client and API origins (C-004, NFR-017, NFR-019, NFR-020)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest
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


def test_cors_allowlist_rejects_wildcard() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, cors_allowed_origins=["*"])
    with pytest.raises(ValidationError):
        Settings(_env_file=None, cors_allowed_origins="http://localhost:3000, *")
