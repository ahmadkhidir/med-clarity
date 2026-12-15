"""Structured logging correlation and patient-content redaction tests."""

from __future__ import annotations

import json
import logging
from io import StringIO

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import register_exception_handlers
from app.core.logging import REDACTED
from app.core.middleware import CorrelationIdMiddleware, RequestLoggingMiddleware


def _events(buffer: StringIO) -> list[dict[str, object]]:
    return [json.loads(line) for line in buffer.getvalue().splitlines() if line.strip()]


def test_request_log_carries_correlation_id_without_query_or_headers(
    client: TestClient, log_buffer: StringIO
) -> None:
    response = client.get(
        "/health",
        params={"note": "TRANSCRIPT_SECRET_QUERY"},
        headers={
            "X-Correlation-ID": "corr-log-1",
            "Authorization": "Bearer SECRET_SESSION_TOKEN",
        },
    )

    assert response.status_code == 200
    output = log_buffer.getvalue()
    assert "TRANSCRIPT_SECRET_QUERY" not in output
    assert "SECRET_SESSION_TOKEN" not in output

    request_events = [event for event in _events(log_buffer) if event["event"] == "http_request"]
    assert len(request_events) == 1
    event = request_events[0]
    assert event["correlation_id"] == "corr-log-1"
    assert event["http_method"] == "GET"
    assert event["route"] == "/health"
    assert event["status_code"] == 200
    assert isinstance(event["duration_ms"], (int, float))


def test_sensitive_log_fields_and_nested_content_are_redacted(
    probe_app: FastAPI, log_buffer: StringIO
) -> None:
    probe_logger = logging.getLogger("medclarity.test")

    @probe_app.get("/probe/log-sensitive")
    async def log_sensitive() -> dict[str, bool]:
        probe_logger.info(
            "redaction_probe",
            extra={
                "audio": "AUDIO_SECRET_BYTES",
                "transcript_text": "TRANSCRIPT_SECRET_TEXT",
                "prescription_photo": "PHOTO_SECRET_TEXT",
                "explanation_text": "EXPLANATION_SECRET_TEXT",
                "authorization": "Bearer TOKEN_SECRET_VALUE",
                "api_key": "API_KEY_SECRET_VALUE",
                "nested": {"patient_name": "PATIENT_SECRET_NAME", "ok": "safe-value"},
            },
        )
        return {"ok": True}

    with TestClient(probe_app) as client:
        response = client.get(
            "/probe/log-sensitive", headers={"X-Correlation-ID": "corr-redact"}
        )

    assert response.status_code == 200
    output = log_buffer.getvalue()
    for secret_marker in (
        "AUDIO_SECRET_BYTES",
        "TRANSCRIPT_SECRET_TEXT",
        "PHOTO_SECRET_TEXT",
        "EXPLANATION_SECRET_TEXT",
        "TOKEN_SECRET_VALUE",
        "API_KEY_SECRET_VALUE",
        "PATIENT_SECRET_NAME",
    ):
        assert secret_marker not in output

    probe_event = next(
        event for event in _events(log_buffer) if event["event"] == "redaction_probe"
    )
    assert probe_event["correlation_id"] == "corr-redact"
    assert probe_event["audio"] == REDACTED
    assert probe_event["transcript_text"] == REDACTED
    assert probe_event["prescription_photo"] == REDACTED
    assert probe_event["explanation_text"] == REDACTED
    assert probe_event["authorization"] == REDACTED
    assert probe_event["api_key"] == REDACTED
    assert probe_event["nested"] == {"patient_name": REDACTED, "ok": "safe-value"}


def test_unhandled_exception_logs_type_without_exception_message(log_buffer: StringIO) -> None:
    probe_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    probe_app.add_middleware(RequestLoggingMiddleware)
    probe_app.add_middleware(CorrelationIdMiddleware)
    register_exception_handlers(probe_app)

    @probe_app.get("/probe/explode")
    async def explode() -> dict[str, str]:
        raise RuntimeError("TRANSCRIPT_SECRET_EXCEPTION_MESSAGE")

    with TestClient(probe_app) as client:
        response = client.get("/probe/explode", headers={"X-Correlation-ID": "corr-log-500"})

    assert response.status_code == 500
    output = log_buffer.getvalue()
    assert "TRANSCRIPT_SECRET_EXCEPTION_MESSAGE" not in output

    events = _events(log_buffer)
    unhandled = next(event for event in events if event["event"] == "unhandled_exception")
    assert unhandled["correlation_id"] == "corr-log-500"
    assert unhandled["error_type"] == "RuntimeError"
    request_event = next(event for event in events if event["event"] == "http_request")
    assert request_event["correlation_id"] == "corr-log-500"
    assert request_event["status_code"] == 500
    assert request_event["error_type"] == "RuntimeError"
