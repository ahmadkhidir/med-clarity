"""Log hygiene for consent/access flows: no tokens, keys, or patient content in logs."""

from __future__ import annotations

import json
from io import StringIO

from fastapi import FastAPI
from fastapi.testclient import TestClient
from helpers import (
    CONTENT_MARKER,
    PHOTO_MARKER,
    SESSION_KEY,
    grant_dual_consent,
    seed_recorded_content,
    session_headers,
    start_consultation,
)
from sqlalchemy.orm import Session, sessionmaker

from app.core.logging import configure_logging

AUDIO_KEY = "audio/consultation-log-hygiene-secret.webm"


def test_consent_flows_never_log_tokens_session_keys_or_patient_content(
    application: FastAPI, session_factory: sessionmaker[Session]
) -> None:
    buffer = StringIO()
    configure_logging("INFO", stream=buffer)
    try:
        with TestClient(application, raise_server_exceptions=False) as client:
            consultation_id, token = start_consultation(
                client, correlation_id="corr-log-start"
            )
            grant_dual_consent(client, consultation_id)
            seed_recorded_content(
                session_factory,
                consultation_id,
                audio_key=AUDIO_KEY,
                photo_key="photos/prescription-log-hygiene-secret.jpg",
            )
            get_response = client.get(
                f"/consultations/{consultation_id}/consent",
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-Correlation-ID": "corr-log-get",
                },
            )
            assert get_response.status_code == 200
            revoke = client.post(
                f"/consultations/{consultation_id}/consent/revoke",
                headers={**session_headers(), "X-Correlation-ID": "corr-log-revoke"},
            )
            assert revoke.status_code == 200
            invalid = client.get(
                f"/consultations/{consultation_id}/consent",
                headers={"X-Session-Key": SESSION_KEY, "X-Correlation-ID": "corr-log-gone"},
            )
            assert invalid.status_code == 410
    finally:
        configure_logging("INFO")

    output = buffer.getvalue()
    for secret_marker in (
        token,
        SESSION_KEY,
        CONTENT_MARKER,
        PHOTO_MARKER,
        AUDIO_KEY,
        "prescription-log-hygiene-secret.jpg",
        "Bearer",
    ):
        assert secret_marker not in output

    events = [json.loads(line) for line in output.splitlines() if line.strip()]
    request_events = [event for event in events if event["event"] == "http_request"]
    assert request_events
    for event in request_events:
        assert event["route"] in {
            "/consultations/start",
            "/consultations/{consultationId}/consent",
            "/consultations/{consultationId}/consent/patient",
            "/consultations/{consultationId}/consent/clinician",
            "/consultations/{consultationId}/consent/revoke",
        }
        assert isinstance(event["correlation_id"], str) and event["correlation_id"]
    assert {event["correlation_id"] for event in request_events} >= {
        "corr-log-start",
        "corr-log-get",
        "corr-log-revoke",
        "corr-log-gone",
    }
