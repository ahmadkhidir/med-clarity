"""Deterministic helpers for C-006 consultation read API tests."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
SESSION_KEY = "consultations-test-session-key-001"
SECOND_SESSION_KEY = "consultations-test-session-key-002"
CONTENT_MARKER = "PATIENT_TRANSCRIPT_SECRET_MARKER"


def session_headers(session_key: str = SESSION_KEY) -> dict[str, str]:
    return {"X-Session-Key": session_key}


def bearer_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def start_consultation(
    client: TestClient,
    *,
    session_key: str = SESSION_KEY,
    correlation_id: str | None = None,
) -> tuple[str, str, dict[str, object]]:
    headers = session_headers(session_key)
    if correlation_id is not None:
        headers["X-Correlation-ID"] = correlation_id
    response = client.post("/consultations/start", headers=headers)
    assert response.status_code == 201, response.text
    body = response.json()
    return str(body["consultation"]["id"]), str(body["accessToken"]), dict(body["consultation"])


def assert_error_envelope(body: dict[str, object], correlation_id: str, code: str) -> None:
    error = body["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    assert set(error) <= {"code", "message", "correlationId", "retryable"}
