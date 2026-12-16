"""Shared error envelope behavior across missing, invalid, and server-failure branches."""

from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.errors import error_response
from app.main import create_app


def _assert_error_envelope(
    response_body: dict[str, object], correlation_id: str, code: str
) -> None:
    error = response_body["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    assert set(error) <= {"code", "message", "correlationId", "retryable"}


def test_unknown_route_returns_not_found_envelope_with_correlation_id(
    client: TestClient,
) -> None:
    response = client.get("/not-a-contract-route", headers={"X-Correlation-ID": "corr-404"})

    assert response.status_code == 404
    assert response.headers["X-Correlation-ID"] == "corr-404"
    body = response.json()
    _assert_error_envelope(body, "corr-404", "not_found")
    assert body == {
        "error": {
            "code": "not_found",
            "message": "The requested resource was not found.",
            "correlationId": "corr-404",
        }
    }


def test_wrong_method_returns_method_not_allowed_envelope(client: TestClient) -> None:
    response = client.post("/health", headers={"X-Correlation-ID": "corr-405"})

    assert response.status_code == 405
    assert response.headers["X-Correlation-ID"] == "corr-405"
    _assert_error_envelope(response.json(), "corr-405", "method_not_allowed")


def test_missing_query_input_returns_validation_envelope(probe_app: FastAPI) -> None:
    @probe_app.get("/probe/items")
    async def list_items(limit: int) -> dict[str, int]:
        return {"limit": limit}

    with TestClient(probe_app) as client:
        response = client.get("/probe/items", headers={"X-Correlation-ID": "corr-missing"})

    assert response.status_code == 422
    assert response.headers["X-Correlation-ID"] == "corr-missing"
    assert response.json() == {
        "error": {
            "code": "validation_error",
            "message": "The request is invalid.",
            "correlationId": "corr-missing",
        }
    }


def test_invalid_input_does_not_echo_request_value(probe_app: FastAPI) -> None:
    @probe_app.get("/probe/items")
    async def list_items(limit: int) -> dict[str, int]:
        return {"limit": limit}

    with TestClient(probe_app) as client:
        response = client.get(
            "/probe/items",
            params={"limit": "TRANSCRIPT_SECRET_VALUE"},
            headers={"X-Correlation-ID": "corr-invalid"},
        )

    assert response.status_code == 422
    assert response.headers["X-Correlation-ID"] == "corr-invalid"
    assert "TRANSCRIPT_SECRET_VALUE" not in response.text
    _assert_error_envelope(response.json(), "corr-invalid", "validation_error")


def test_unhandled_exception_returns_safe_500_envelope(probe_app: FastAPI) -> None:
    @probe_app.get("/probe/explode")
    async def explode() -> dict[str, str]:
        raise RuntimeError("EXPLANATION_SECRET_EXCEPTION")

    with TestClient(probe_app) as client:
        response = client.get("/probe/explode", headers={"X-Correlation-ID": "corr-500"})

    assert response.status_code == 500
    assert response.headers["X-Correlation-ID"] == "corr-500"
    assert "EXPLANATION_SECRET_EXCEPTION" not in response.text
    body = response.json()
    _assert_error_envelope(body, "corr-500", "internal_error")
    assert body["error"]["retryable"] is True


def test_cross_origin_unhandled_exception_returns_envelope_with_cors_headers() -> None:
    """Regression: browser sees the C-004 CORS headers on the fallback 500 envelope (NFR-017)."""
    origin = "https://client.medclarity.example"
    probe_app = create_app(Settings(_env_file=None, cors_allowed_origins=[origin]))

    @probe_app.get("/probe/explode")
    async def explode() -> dict[str, str]:
        raise RuntimeError("EXPLANATION_SECRET_EXCEPTION")

    with TestClient(probe_app, raise_server_exceptions=False) as client:
        response = client.get(
            "/probe/explode",
            headers={"Origin": origin, "X-Correlation-ID": "corr-cross-500"},
        )

    assert response.status_code == 500
    assert response.headers["X-Correlation-ID"] == "corr-cross-500"
    assert response.headers["access-control-allow-origin"] == origin
    _assert_error_envelope(response.json(), "corr-cross-500", "internal_error")


def test_rate_limit_error_envelope_is_retryable() -> None:
    response = error_response(429, "corr-429")
    body = json.loads(response.body)

    assert response.status_code == 429
    _assert_error_envelope(body, "corr-429", "rate_limited")
    assert body["error"]["retryable"] is True
