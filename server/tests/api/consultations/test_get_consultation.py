"""C-006 `GET /consultations/{consultationId}` contract, auth, state, error, and log tests."""

from __future__ import annotations

import json
from datetime import timedelta
from io import StringIO

import pytest
from consultation_helpers import (
    CONTENT_MARKER,
    NOW,
    SECOND_SESSION_KEY,
    SESSION_KEY,
    assert_error_envelope,
    bearer_headers,
    session_headers,
    start_consultation,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.logging import configure_logging
from app.jobs.clock import FixedClock
from app.models.consultation import Consultation
from app.models.recording import Recording, TranscriptSegment
from app.services.consent.tokens import issue_access_token


def seed_transcript(session_factory: sessionmaker[Session], consultation_id: str) -> None:
    """Insert stored patient content that C-006 must never project, log, or echo."""
    with session_factory() as session:
        recording = Recording(
            id=f"rec-{consultation_id}",
            consultation_id=consultation_id,
            object_key="audio/consultation-secret.webm",
            duration_seconds=120,
            mime_type="audio/webm",
            size_bytes=2048,
            status="transcribed",
            rejection_reason=None,
            uploaded_at=NOW,
            expires_at=NOW + timedelta(hours=24),
        )
        session.add(recording)
        session.flush()
        session.add(
            TranscriptSegment(
                id=f"seg-{consultation_id}",
                consultation_id=consultation_id,
                recording_id=recording.id,
                speaker="clinician",
                start_seconds=0.0,
                end_seconds=42.0,
                text=CONTENT_MARKER,
                confidence=0.94,
                unclear=False,
                created_at=NOW,
            )
        )
        session.commit()


def test_get_consultation_returns_exact_entity_for_bearer_and_session(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    consultation_id, token, started = start_consultation(api_client)
    seed_transcript(session_factory, consultation_id)

    for method_headers in (bearer_headers(token), session_headers()):
        response = api_client.get(
            f"/consultations/{consultation_id}",
            headers={**method_headers, "X-Correlation-ID": "corr-get-200"},
        )

        assert response.status_code == 200
        assert response.headers["X-Correlation-ID"] == "corr-get-200"
        body = response.json()
        assert body == started
        assert set(body) == {
            "id",
            "status",
            "createdAt",
            "updatedAt",
            "followUpDate",
            "retentionExpiresAt",
        }
        assert body["id"] == consultation_id
        assert body["status"] == "consent_pending"
        assert CONTENT_MARKER not in response.text


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer not-a-token"},
        {"Authorization": "Token abc"},
        {"Authorization": "Bearer "},
        {"X-Session-Key": ""},
        {"X-Session-Key": "invalid key"},
    ],
)
def test_get_consultation_rejects_missing_or_malformed_auth(
    api_client: TestClient,
    headers: dict[str, str],
) -> None:
    consultation_id, _token, _started = start_consultation(api_client)

    response = api_client.get(
        f"/consultations/{consultation_id}",
        headers={**headers, "X-Correlation-ID": "corr-get-401"},
    )

    assert response.status_code == 401
    assert response.headers["X-Correlation-ID"] == "corr-get-401"
    assert_error_envelope(response.json(), "corr-get-401", "unauthorized")


def test_get_consultation_rejects_cross_consultation_and_unknown_links(
    api_client: TestClient,
    settings: Settings,
) -> None:
    consultation_id, token, _started = start_consultation(api_client)
    other_id, other_token, _other = start_consultation(
        api_client, session_key=SECOND_SESSION_KEY
    )
    unknown_link = issue_access_token(
        consultation_id=consultation_id,
        created_at=NOW,
        expires_at=NOW + timedelta(days=14),
        session_key=SECOND_SESSION_KEY,
        settings=settings,
    )

    wrong_session = api_client.get(
        f"/consultations/{consultation_id}",
        headers={**session_headers(SECOND_SESSION_KEY), "X-Correlation-ID": "corr-401"},
    )
    cross_link = api_client.get(
        f"/consultations/{other_id}",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-401"},
    )
    other_link = api_client.get(
        f"/consultations/{consultation_id}",
        headers={**bearer_headers(other_token), "X-Correlation-ID": "corr-401"},
    )
    unknown = api_client.get(
        f"/consultations/{consultation_id}",
        headers={**bearer_headers(unknown_link), "X-Correlation-ID": "corr-401"},
    )

    for response in (wrong_session, cross_link, other_link, unknown):
        assert response.status_code == 401
        assert response.headers["X-Correlation-ID"] == "corr-401"
        assert_error_envelope(response.json(), "corr-401", "unauthorized")


def test_get_consultation_unknown_id_returns_404_for_session_key(
    api_client: TestClient,
) -> None:
    response = api_client.get(
        "/consultations/missing-consultation",
        headers={**session_headers(), "X-Correlation-ID": "corr-get-404"},
    )

    assert response.status_code == 404
    assert response.headers["X-Correlation-ID"] == "corr-get-404"
    assert_error_envelope(response.json(), "corr-get-404", "not_found")


def test_get_consultation_expired_link_returns_410_for_bearer_and_session(
    api_client: TestClient,
    clock: FixedClock,
) -> None:
    consultation_id, token, _started = start_consultation(api_client)
    clock.advance_to(NOW + timedelta(days=14))

    with_bearer = api_client.get(
        f"/consultations/{consultation_id}",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-get-410"},
    )
    with_session = api_client.get(
        f"/consultations/{consultation_id}",
        headers={**session_headers(), "X-Correlation-ID": "corr-get-410"},
    )

    for response in (with_bearer, with_session):
        assert response.status_code == 410
        assert response.headers["X-Correlation-ID"] == "corr-get-410"
        assert_error_envelope(response.json(), "corr-get-410", "gone")


def test_get_consultation_after_revocation_returns_410_for_bearer_and_session(
    api_client: TestClient,
) -> None:
    consultation_id, token, _started = start_consultation(api_client)
    assert (
        api_client.post(
            f"/consultations/{consultation_id}/consent/patient", headers=session_headers()
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/consultations/{consultation_id}/consent/clinician",
            headers=session_headers(),
            json={"approved": True, "method": "screen"},
        ).status_code
        == 200
    )
    revoke = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke", headers=session_headers()
    )
    assert revoke.status_code == 200

    with_bearer = api_client.get(
        f"/consultations/{consultation_id}",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-get-deleted"},
    )
    with_session = api_client.get(
        f"/consultations/{consultation_id}",
        headers={**session_headers(), "X-Correlation-ID": "corr-get-deleted"},
    )

    for response in (with_bearer, with_session):
        assert response.status_code == 410
        assert response.headers["X-Correlation-ID"] == "corr-get-deleted"
        assert_error_envelope(response.json(), "corr-get-deleted", "gone")


def test_get_consultation_deleted_row_returns_410_for_session_key(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    consultation_id, _token, _started = start_consultation(api_client)
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = "deleted"
        session.commit()

    response = api_client.get(
        f"/consultations/{consultation_id}",
        headers={**session_headers(), "X-Correlation-ID": "corr-deleted-row"},
    )

    assert response.status_code == 410
    assert response.headers["X-Correlation-ID"] == "corr-deleted-row"
    assert_error_envelope(response.json(), "corr-deleted-row", "gone")


def test_get_consultation_server_error_returns_safe_500_envelope(
    application: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.api.consultations as consultations_api

    with TestClient(application, raise_server_exceptions=False) as client:
        consultation_id, token, _started = start_consultation(client)

        def failing_projection(_consultation: Consultation) -> object:
            raise RuntimeError("SECRET_PATIENT_CONTENT")

        monkeypatch.setattr(consultations_api, "consultation_response", failing_projection)
        response = client.get(
            f"/consultations/{consultation_id}",
            headers={**bearer_headers(token), "X-Correlation-ID": "corr-get-500"},
        )

    assert response.status_code == 500
    assert response.headers["X-Correlation-ID"] == "corr-get-500"
    assert "SECRET_PATIENT_CONTENT" not in response.text
    body = response.json()
    assert_error_envelope(body, "corr-get-500", "internal_error")
    assert body["error"]["retryable"] is True


def test_get_consultation_logs_never_include_credentials_or_content(
    application: FastAPI,
    session_factory: sessionmaker[Session],
) -> None:
    buffer = StringIO()
    configure_logging("INFO", stream=buffer)
    try:
        with TestClient(application, raise_server_exceptions=False) as client:
            consultation_id, token, _started = start_consultation(
                client, correlation_id="corr-log-start"
            )
            seed_transcript(session_factory, consultation_id)
            ok = client.get(
                f"/consultations/{consultation_id}",
                headers={**bearer_headers(token), "X-Correlation-ID": "corr-get-log"},
            )
            assert ok.status_code == 200
            missing = client.get(
                f"/consultations/{consultation_id}",
                headers={"X-Correlation-ID": "corr-get-log-401"},
            )
            assert missing.status_code == 401
    finally:
        configure_logging("INFO")

    output = buffer.getvalue()
    for secret_marker in (token, SESSION_KEY, CONTENT_MARKER, "Bearer"):
        assert secret_marker not in output

    events = [json.loads(line) for line in output.splitlines() if line.strip()]
    request_events = [event for event in events if event["event"] == "http_request"]
    assert request_events
    get_events = [
        event
        for event in request_events
        if event["route"] == "/consultations/{consultationId}"
    ]
    assert {event["correlation_id"] for event in get_events} >= {
        "corr-get-log",
        "corr-get-log-401",
    }
