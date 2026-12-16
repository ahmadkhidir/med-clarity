"""C-013 recording status contract, access control, and no-objectKey tests."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from recording_helpers import (
    SECOND_SESSION_KEY,
    assert_error_envelope,
    bearer_headers,
    grant_dual_consent,
    make_wav,
    session_headers,
    start_consultation,
    upload_recording,
)

from app.jobs.clock import FixedClock


def test_status_returns_null_before_upload_for_bearer_and_session(
    api_client: TestClient,
) -> None:
    consultation_id, token = start_consultation(api_client)

    with_session = api_client.get(
        f"/consultations/{consultation_id}/recording/status",
        headers={**session_headers(), "X-Correlation-ID": "corr-status-null"},
    )
    with_bearer = api_client.get(
        f"/consultations/{consultation_id}/recording/status",
        headers=bearer_headers(token),
    )

    assert with_session.status_code == 200
    assert with_session.headers["X-Correlation-ID"] == "corr-status-null"
    assert with_session.json() == {"recording": None}
    assert with_bearer.status_code == 200
    assert with_bearer.json() == {"recording": None}


def test_status_returns_recorded_fields_without_object_key(
    api_client: TestClient,
) -> None:
    consultation_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    upload = upload_recording(api_client, consultation_id, duration_seconds=17)
    assert upload.status_code == 201
    uploaded = upload.json()["recording"]

    response = api_client.get(
        f"/consultations/{consultation_id}/recording/status",
        headers=session_headers(),
    )

    assert response.status_code == 200
    recording = response.json()["recording"]
    assert recording == uploaded
    assert "objectKey" not in recording
    assert "consultationId" not in recording


def test_status_reports_rejected_recording_reason(api_client: TestClient) -> None:
    consultation_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    upload = upload_recording(
        api_client,
        consultation_id,
        data=make_wav(amplitude=0),
        duration_seconds=4,
    )
    assert upload.status_code == 201
    assert upload.json()["recording"]["status"] == "rejected"

    response = api_client.get(
        f"/consultations/{consultation_id}/recording/status",
        headers=session_headers(),
    )

    assert response.status_code == 200
    recording = response.json()["recording"]
    assert recording["status"] == "rejected"
    assert recording["rejectionReason"] == "no_speech"
    assert "objectKey" not in recording


def test_status_access_control_and_expiry(
    api_client: TestClient, clock: FixedClock
) -> None:
    consultation_id, token = start_consultation(api_client)
    other_id, other_token = start_consultation(
        api_client, session_key=SECOND_SESSION_KEY
    )

    missing = api_client.get(
        f"/consultations/{consultation_id}/recording/status",
        headers={"X-Correlation-ID": "corr-status-401"},
    )
    wrong_session = api_client.get(
        f"/consultations/{consultation_id}/recording/status",
        headers={**session_headers(SECOND_SESSION_KEY), "X-Correlation-ID": "corr-status-401"},
    )
    cross_token = api_client.get(
        f"/consultations/{other_id}/recording/status",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-status-401"},
    )
    unknown = api_client.get(
        "/consultations/missing/recording/status", headers=session_headers()
    )

    assert missing.status_code == 401
    assert_error_envelope(missing.json(), "corr-status-401", "unauthorized")
    assert wrong_session.status_code == 401
    assert_error_envelope(wrong_session.json(), "corr-status-401", "unauthorized")
    assert cross_token.status_code == 401
    assert unknown.status_code == 404

    clock.advance_to(clock.now() + timedelta(days=14))
    expired = api_client.get(
        f"/consultations/{consultation_id}/recording/status",
        headers={**session_headers(), "X-Correlation-ID": "corr-status-410"},
    )
    assert expired.status_code == 410
    assert_error_envelope(expired.json(), "corr-status-410", "gone")


def test_status_after_consultation_deletion_returns_410(
    api_client: TestClient,
) -> None:
    consultation_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    revoked = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke", headers=session_headers()
    )
    assert revoked.status_code == 200

    response = api_client.get(
        f"/consultations/{consultation_id}/recording/status",
        headers=session_headers(),
    )

    assert response.status_code == 410
    assert_error_envelope(response.json(), response.headers["X-Correlation-ID"], "gone")
