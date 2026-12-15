"""C-008, C-009, and C-010 consent behavior, errors, validation, and rollback tests."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from helpers import (
    NOW,
    SECOND_SESSION_KEY,
    SESSION_KEY,
    bearer_headers,
    grant_dual_consent,
    load_consent,
    seed_recorded_content,
    session_headers,
    start_consultation,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.audit_store import AuditStore
from app.jobs.clock import FixedClock
from app.models.audit import AuditEvent
from app.models.consultation import ConsentRecord, Consultation
from app.services.consent import ConsentService


def _assert_error_envelope(body: dict[str, object], correlation_id: str, code: str) -> None:
    error = body["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    assert set(error) <= {"code", "message", "correlationId", "retryable"}


def test_get_consent_returns_null_before_action_and_record_afterward(
    api_client: TestClient,
) -> None:
    consultation_id, token = start_consultation(api_client)

    bearer_before = api_client.get(
        f"/consultations/{consultation_id}/consent", headers=bearer_headers(token)
    )
    assert bearer_before.status_code == 200
    assert bearer_before.json() == {"consent": None}

    session_before = api_client.get(
        f"/consultations/{consultation_id}/consent", headers=session_headers()
    )
    assert session_before.status_code == 200
    assert session_before.json() == {"consent": None}

    patient = api_client.post(
        f"/consultations/{consultation_id}/consent/patient", headers=session_headers()
    )
    assert patient.status_code == 200
    record = patient.json()

    after_bearer = api_client.get(
        f"/consultations/{consultation_id}/consent", headers=bearer_headers(token)
    )
    assert after_bearer.status_code == 200
    assert after_bearer.json() == {"consent": record}


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer not-a-token"},
        {"Authorization": "Token abc"},
        {"X-Session-Key": ""},
    ],
)
def test_consent_endpoints_reject_missing_or_malformed_auth(
    api_client: TestClient, headers: dict[str, str]
) -> None:
    consultation_id, _token = start_consultation(api_client)

    response = api_client.get(
        f"/consultations/{consultation_id}/consent",
        headers={**headers, "X-Correlation-ID": "corr-consent-401"},
    )

    assert response.status_code == 401
    assert response.headers["X-Correlation-ID"] == "corr-consent-401"
    _assert_error_envelope(response.json(), "corr-consent-401", "unauthorized")


def test_cross_session_and_cross_consultation_access_is_rejected(
    api_client: TestClient,
) -> None:
    consultation_id, token = start_consultation(api_client, session_key=SESSION_KEY)
    other_id, other_token = start_consultation(
        api_client, session_key=SECOND_SESSION_KEY
    )

    wrong_session = api_client.get(
        f"/consultations/{consultation_id}/consent", headers=session_headers(SECOND_SESSION_KEY)
    )
    assert wrong_session.status_code == 401

    wrong_token = api_client.get(
        f"/consultations/{other_id}/consent", headers=bearer_headers(token)
    )
    assert wrong_token.status_code == 401

    other_token_on_first = api_client.get(
        f"/consultations/{consultation_id}/consent", headers=bearer_headers(other_token)
    )
    assert other_token_on_first.status_code == 401

    unknown = api_client.get(
        "/consultations/missing-consultation/consent", headers=session_headers(SESSION_KEY)
    )
    assert unknown.status_code == 404


def test_patient_consent_creates_exact_record_with_server_utc_timestamp(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, _token = start_consultation(api_client)

    response = api_client.post(
        f"/consultations/{consultation_id}/consent/patient",
        headers={**session_headers(), "X-Correlation-ID": "corr-patient-1"},
    )

    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "corr-patient-1"
    body = response.json()
    assert set(body) == {
        "id",
        "consultationId",
        "patientConsented",
        "clinicianConsented",
        "patientConsentedAt",
        "clinicianConsentedAt",
        "consentMethod",
        "declinedAt",
        "revokedAt",
        "createdAt",
    }
    assert body["consultationId"] == consultation_id
    assert body["patientConsented"] is True
    assert body["clinicianConsented"] is False
    assert body["patientConsentedAt"] == NOW.isoformat().replace("+00:00", "Z")
    assert body["clinicianConsentedAt"] is None
    assert body["consentMethod"] == "screen"
    assert body["declinedAt"] is None
    assert body["revokedAt"] is None
    assert body["createdAt"] == NOW.isoformat().replace("+00:00", "Z")

    with session_factory() as session:
        stored = load_consent(session, consultation_id)
        assert stored is not None
        assert stored.id == body["id"]
        assert stored.patient_consented_at == NOW
        assert stored.created_at == NOW
        assert session.scalar(select(func.count()).select_from(ConsentRecord)) == 1
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 0


def test_patient_consent_rolls_back_on_commit_failure(
    session_factory: sessionmaker[Session],
    settings: Settings,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Seed a consultation through the API-facing service, then fail the patient commit.
    session = session_factory()
    try:
        service = ConsentService(session=session, settings=settings, clock=clock)
        started = service.start_consultation(SESSION_KEY)
        consultation_id = started.consultation.id
        access = _session_access(service, session, settings, clock, consultation_id)
        original_flush = session.flush

        def fail_commit() -> None:
            original_flush()
            raise RuntimeError("simulated commit failure")

        monkeypatch.setattr(session, "commit", fail_commit)
        with pytest.raises(RuntimeError, match="simulated commit failure"):
            service.capture_patient_consent(access)
        assert load_consent(session, consultation_id) is None
    finally:
        session.close()


def _session_access(
    service: ConsentService,
    session: Session,
    settings: Settings,
    clock: FixedClock,
    consultation_id: str,
):
    from app.services.consent.access import resolve_consultation_access

    return resolve_consultation_access(
        session=session,
        consultation_id=consultation_id,
        authorization=None,
        session_key=SESSION_KEY,
        settings=settings,
        now=clock.now(),
    )


def test_repeated_patient_consent_returns_409(api_client: TestClient) -> None:
    consultation_id, _token = start_consultation(api_client)
    headers = session_headers()
    first = api_client.post(
        f"/consultations/{consultation_id}/consent/patient", headers=headers
    )
    assert first.status_code == 200

    second = api_client.post(
        f"/consultations/{consultation_id}/consent/patient",
        headers={**headers, "X-Correlation-ID": "corr-repeat-patient"},
    )

    assert second.status_code == 409
    assert second.headers["X-Correlation-ID"] == "corr-repeat-patient"
    _assert_error_envelope(second.json(), "corr-repeat-patient", "conflict")
    assert second.json()["error"]["message"] == second.json()["error"]["message"]
    assert first.json()["patientConsentedAt"] == NOW.isoformat().replace("+00:00", "Z")


@pytest.mark.parametrize("status", ["recording", "processing", "ready", "failed"])
def test_patient_consent_rejected_after_recording_started(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    status: str,
) -> None:
    consultation_id, _token = start_consultation(api_client)
    seed_recorded_content(
        session_factory, consultation_id, consultation_status=status, audio_key=None, photo_key=None
    )

    response = api_client.post(
        f"/consultations/{consultation_id}/consent/patient", headers=session_headers()
    )

    assert response.status_code == 409


def test_clinician_consent_requires_patient_record_first(api_client: TestClient) -> None:
    consultation_id, _token = start_consultation(api_client)

    response = api_client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=session_headers(),
        json={"approved": True, "method": "screen"},
    )

    assert response.status_code == 409
    _assert_error_envelope(response.json(), response.headers["X-Correlation-ID"], "conflict")


def test_clinician_screen_approval_sets_consent_and_appends_audit_event(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, _token = start_consultation(api_client)
    patient = api_client.post(
        f"/consultations/{consultation_id}/consent/patient", headers=session_headers()
    )
    assert patient.status_code == 200

    response = api_client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=session_headers(),
        json={"approved": True, "method": "screen"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["patientConsented"] is True
    assert body["clinicianConsented"] is True
    assert body["clinicianConsentedAt"] == NOW.isoformat().replace("+00:00", "Z")
    assert body["consentMethod"] == "screen"
    assert body["declinedAt"] is None
    assert body["revokedAt"] is None

    with session_factory() as session:
        events = list(session.scalars(select(AuditEvent)))
        assert len(events) == 1
        event = events[0]
        assert event.consultation_id == consultation_id
        assert event.actor_role == "clinician"
        assert event.action == "consent_captured"
        assert event.target_type == "consent"
        assert event.target_id == body["id"]
        assert event.occurred_at == NOW


def test_clinician_spoken_approval_changes_method_to_mixed(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, _token = start_consultation(api_client)
    assert (
        api_client.post(
            f"/consultations/{consultation_id}/consent/patient", headers=session_headers()
        ).status_code
        == 200
    )

    response = api_client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=session_headers(),
        json={"approved": True, "method": "spoken"},
    )

    assert response.status_code == 200
    assert response.json()["consentMethod"] == "mixed"
    with session_factory() as session:
        stored = load_consent(session, consultation_id)
        assert stored is not None
        assert stored.consent_method == "mixed"
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 1


def test_clinician_decline_sets_declined_at_blocks_recording_and_later_actions(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, _token = start_consultation(api_client)
    assert (
        api_client.post(
            f"/consultations/{consultation_id}/consent/patient", headers=session_headers()
        ).status_code
        == 200
    )

    decline = api_client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=session_headers(),
        json={"approved": False, "method": "spoken"},
    )

    assert decline.status_code == 200
    body = decline.json()
    assert body["clinicianConsented"] is False
    assert body["clinicianConsentedAt"] is None
    assert body["declinedAt"] == NOW.isoformat().replace("+00:00", "Z")
    assert body["consentMethod"] == "screen"

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 0

    blocked = [
        api_client.post(
            f"/consultations/{consultation_id}/consent/patient", headers=session_headers()
        ),
        api_client.post(
            f"/consultations/{consultation_id}/consent/clinician",
            headers=session_headers(),
            json={"approved": True, "method": "screen"},
        ),
        api_client.post(
            f"/consultations/{consultation_id}/consent/clinician",
            headers=session_headers(),
            json={"approved": False, "method": "screen"},
        ),
    ]
    assert [response.status_code for response in blocked] == [409, 409, 409]


def test_clinician_later_action_after_approval_returns_409(api_client: TestClient) -> None:
    consultation_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)

    repeat_approve = api_client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=session_headers(),
        json={"approved": True, "method": "screen"},
    )
    later_decline = api_client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=session_headers(),
        json={"approved": False, "method": "screen"},
    )

    assert repeat_approve.status_code == 409
    assert later_decline.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"approved": True},
        {"method": "screen"},
        {"approved": True, "method": "phone"},
        {"approved": "true", "method": "screen"},
        {"approved": True, "method": "screen", "extra": "not-allowed"},
    ],
)
def test_clinician_consent_rejects_invalid_body_with_422_envelope(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    body: dict[str, object],
) -> None:
    consultation_id, _token = start_consultation(api_client)
    assert (
        api_client.post(
            f"/consultations/{consultation_id}/consent/patient", headers=session_headers()
        ).status_code
        == 200
    )

    response = api_client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers={**session_headers(), "X-Correlation-ID": "corr-422"},
        json=body,
    )

    assert response.status_code == 422
    assert response.headers["X-Correlation-ID"] == "corr-422"
    _assert_error_envelope(response.json(), "corr-422", "validation_error")
    assert "phone" not in response.text
    assert "not-allowed" not in response.text
    with session_factory() as session:
        stored = load_consent(session, consultation_id)
        assert stored is not None
        assert stored.clinician_consented is False
        assert stored.clinician_consented_at is None
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 0


def test_expired_link_returns_410_for_bearer_and_session_access(
    api_client: TestClient, clock: FixedClock
) -> None:
    consultation_id, token = start_consultation(api_client)
    clock.advance_to(NOW + timedelta(days=14))

    with_bearer = api_client.get(
        f"/consultations/{consultation_id}/consent", headers=bearer_headers(token)
    )
    with_session = api_client.get(
        f"/consultations/{consultation_id}/consent", headers=session_headers()
    )

    assert with_bearer.status_code == 410
    assert with_session.status_code == 410
    _assert_error_envelope(with_bearer.json(), with_bearer.headers["X-Correlation-ID"], "gone")


def test_clinician_consent_rolls_back_record_and_audit_on_audit_failure(
    application: FastAPI,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TestClient(application, raise_server_exceptions=False) as client:
        consultation_id, _token = start_consultation(client)
        patient = client.post(
            f"/consultations/{consultation_id}/consent/patient", headers=session_headers()
        )
        assert patient.status_code == 200

        def failing_append(self: AuditStore, **kwargs: object) -> None:
            self._session.flush()
            raise RuntimeError("simulated audit failure")

        monkeypatch.setattr(AuditStore, "append", failing_append)
        response = client.post(
            f"/consultations/{consultation_id}/consent/clinician",
            headers={**session_headers(), "X-Correlation-ID": "corr-rollback-audit"},
            json={"approved": True, "method": "screen"},
        )

    assert response.status_code == 500
    assert response.headers["X-Correlation-ID"] == "corr-rollback-audit"
    _assert_error_envelope(response.json(), "corr-rollback-audit", "internal_error")
    assert "simulated audit failure" not in response.text

    with session_factory() as session:
        stored = load_consent(session, consultation_id)
        assert stored is not None
        assert stored.clinician_consented is False
        assert stored.clinician_consented_at is None
        assert stored.consent_method == "screen"
        assert stored.declined_at is None
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 0


def test_consent_after_user_deletion_returns_410(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, _token = start_consultation(api_client)
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = "deleted"
        session.commit()

    get_response = api_client.get(
        f"/consultations/{consultation_id}/consent", headers=session_headers()
    )
    patient_response = api_client.post(
        f"/consultations/{consultation_id}/consent/patient", headers=session_headers()
    )
    clinician_response = api_client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=session_headers(),
        json={"approved": True, "method": "screen"},
    )

    assert get_response.status_code == 410
    assert patient_response.status_code == 410
    assert clinician_response.status_code == 409
