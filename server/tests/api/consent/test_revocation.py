"""C-011 consent revocation, deletion, audit, error, and rollback tests."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from helpers import (
    NOW,
    FakeObjectStore,
    bearer_headers,
    grant_dual_consent,
    load_consent,
    load_link,
    seed_recorded_content,
    session_headers,
    start_consultation,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.object_store import Bucket
from app.db.audit_store import AuditStore
from app.jobs.clock import FixedClock
from app.models.audit import AuditEvent
from app.models.consultation import Consultation
from app.models.conversation import Message, MessageCitation
from app.models.explanation import Explanation, ExplanationCitation, ExplanationStatement
from app.models.medicine import MedicineCheck
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary

AUDIO_KEY = "audio/consultation-secret.webm"
PHOTO_KEY = "photos/prescription-secret.jpg"


def _assert_error_envelope(body: dict[str, object], correlation_id: str, code: str) -> None:
    error = body["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    assert set(error) <= {"code", "message", "correlationId", "retryable"}


def test_revoke_consent_updates_records_deletes_content_and_appends_audit(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
) -> None:
    consultation_id, token = start_consultation(api_client)
    patient_consent = grant_dual_consent(api_client, consultation_id, method="spoken")
    seed_recorded_content(
        session_factory,
        consultation_id,
        audio_key=AUDIO_KEY,
        photo_key=PHOTO_KEY,
    )

    response = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-revoke-1"},
    )

    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "corr-revoke-1"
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
    assert body["id"] == patient_consent["id"]
    assert body["consultationId"] == consultation_id
    assert body["patientConsented"] is True
    assert body["clinicianConsented"] is True
    assert body["consentMethod"] == "mixed"
    assert body["revokedAt"] == NOW.isoformat().replace("+00:00", "Z")
    assert body["declinedAt"] is None

    assert object_store.deleted == [
        (Bucket.AUDIO, AUDIO_KEY),
        (Bucket.PHOTO, PHOTO_KEY),
    ]

    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "deleted"
        assert consultation.updated_at == NOW
        assert consultation.follow_up_date is None

        link = load_link(session, consultation_id)
        assert link.revoked_at == NOW

        consent = load_consent(session, consultation_id)
        assert consent is not None
        assert consent.revoked_at == NOW
        assert consent.created_at == NOW

        for model in (
            Explanation,
            ExplanationCitation,
            ExplanationStatement,
            VisitSummary,
            SummaryItem,
            SummarySource,
            Message,
            MessageCitation,
            TranscriptSegment,
            MedicineCheck,
        ):
            assert (
                session.scalar(
                    select(func.count()).select_from(model).where(
                        model.consultation_id == consultation_id
                    )
                    if hasattr(model, "consultation_id")
                    else select(func.count()).select_from(model)
                )
                == 0
            )

        recording = session.get(Recording, f"rec-{consultation_id}")
        assert recording is not None
        assert recording.status == "deleted"

        revoked_events = list(
            session.scalars(
                select(AuditEvent).where(AuditEvent.action == "consent_revoked")
            )
        )
        assert len(revoked_events) == 1
        event = revoked_events[0]
        assert event.consultation_id == consultation_id
        assert event.actor_role == "patient"
        assert event.action == "consent_revoked"
        assert event.target_type == "consent"
        assert event.target_id == body["id"]
        assert event.occurred_at == NOW


def test_revocation_closes_access_and_rejects_later_consent_actions(
    api_client: TestClient,
) -> None:
    consultation_id, token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    revoke = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke", headers=session_headers()
    )
    assert revoke.status_code == 200

    get_with_bearer = api_client.get(
        f"/consultations/{consultation_id}/consent", headers=bearer_headers(token)
    )
    get_with_session = api_client.get(
        f"/consultations/{consultation_id}/consent", headers=session_headers()
    )
    revoke_with_bearer = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke", headers=bearer_headers(token)
    )
    revoke_with_session = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke", headers=session_headers()
    )
    patient_after = api_client.post(
        f"/consultations/{consultation_id}/consent/patient", headers=session_headers()
    )
    clinician_after = api_client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=session_headers(),
        json={"approved": True, "method": "screen"},
    )

    assert get_with_bearer.status_code == 410
    assert revoke_with_bearer.status_code == 410
    assert get_with_session.status_code == 410
    assert revoke_with_session.status_code == 409
    assert patient_after.status_code == 409
    assert clinician_after.status_code == 409


def test_revoke_without_consent_record_returns_404(api_client: TestClient) -> None:
    consultation_id, _token = start_consultation(api_client)

    response = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke", headers=session_headers()
    )

    assert response.status_code == 404
    _assert_error_envelope(response.json(), response.headers["X-Correlation-ID"], "not_found")


def test_revoke_already_deleted_consultation_returns_409(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = "deleted"
        session.commit()

    response = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke", headers=session_headers()
    )

    assert response.status_code == 409


def test_revoke_with_expired_link_returns_410(
    api_client: TestClient, clock: FixedClock
) -> None:
    consultation_id, token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    clock.advance_to(NOW + timedelta(days=14))

    with_bearer = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke", headers=bearer_headers(token)
    )
    with_session = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke", headers=session_headers()
    )

    assert with_bearer.status_code == 410
    assert with_session.status_code == 410


def test_revoke_without_stored_content_succeeds_without_object_deletes(
    api_client: TestClient, object_store: FakeObjectStore
) -> None:
    consultation_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)

    response = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke", headers=session_headers()
    )

    assert response.status_code == 200
    assert response.json()["revokedAt"] is not None
    assert object_store.deleted == []


def test_object_store_failure_leaves_database_unchanged(
    application: FastAPI,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
) -> None:
    with TestClient(application, raise_server_exceptions=False) as client:
        consultation_id, _token = start_consultation(client)
        grant_dual_consent(client, consultation_id)
        seed_recorded_content(
            session_factory, consultation_id, audio_key=AUDIO_KEY, photo_key=PHOTO_KEY
        )
        object_store.fail_on_key = AUDIO_KEY

        response = client.post(
            f"/consultations/{consultation_id}/consent/revoke",
            headers={**session_headers(), "X-Correlation-ID": "corr-revoke-store-fail"},
        )

    assert response.status_code == 500
    assert response.headers["X-Correlation-ID"] == "corr-revoke-store-fail"
    _assert_error_envelope(response.json(), "corr-revoke-store-fail", "internal_error")
    assert AUDIO_KEY not in response.text
    assert PHOTO_KEY not in response.text

    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "ready"
        consent = load_consent(session, consultation_id)
        assert consent is not None
        assert consent.revoked_at is None
        link = load_link(session, consultation_id)
        assert link.revoked_at is None
        assert session.get(TranscriptSegment, f"seg-{consultation_id}") is not None
        recording = session.get(Recording, f"rec-{consultation_id}")
        assert recording is not None
        assert recording.status == "transcribed"
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.action == "consent_revoked")
            )
            == 0
        )


def test_audit_failure_rolls_back_revocation_and_retry_completes(
    application: FastAPI,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TestClient(application, raise_server_exceptions=False) as client:
        consultation_id, _token = start_consultation(client)
        grant_dual_consent(client, consultation_id)
        seed_recorded_content(
            session_factory, consultation_id, audio_key=AUDIO_KEY, photo_key=PHOTO_KEY
        )

        original_append = AuditStore.append

        def failing_append(self: AuditStore, **kwargs: object) -> None:
            self._session.flush()
            raise RuntimeError("simulated audit failure")

        monkeypatch.setattr(AuditStore, "append", failing_append)
        response = client.post(
            f"/consultations/{consultation_id}/consent/revoke",
            headers={**session_headers(), "X-Correlation-ID": "corr-revoke-audit-fail"},
        )

        assert response.status_code == 500
        assert response.headers["X-Correlation-ID"] == "corr-revoke-audit-fail"
        _assert_error_envelope(response.json(), "corr-revoke-audit-fail", "internal_error")
        assert "simulated audit failure" not in response.text

        with session_factory() as session:
            consultation = session.get(Consultation, consultation_id)
            assert consultation is not None
            assert consultation.status == "ready"
            consent = load_consent(session, consultation_id)
            assert consent is not None
            assert consent.revoked_at is None
            link = load_link(session, consultation_id)
            assert link.revoked_at is None
            assert session.get(TranscriptSegment, f"seg-{consultation_id}") is not None
            assert session.get(Message, f"msg-{consultation_id}") is not None
            assert session.get(MedicineCheck, f"check-{consultation_id}") is not None
            recording = session.get(Recording, f"rec-{consultation_id}")
            assert recording is not None
            assert recording.status == "transcribed"
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(AuditEvent)
                    .where(AuditEvent.action == "consent_revoked")
                )
                == 0
            )

        # Objects were removed before the failed database transaction; the retry is idempotent.
        assert object_store.deleted == [
            (Bucket.AUDIO, AUDIO_KEY),
            (Bucket.PHOTO, PHOTO_KEY),
        ]

        monkeypatch.setattr(AuditStore, "append", original_append)
        retry = client.post(
            f"/consultations/{consultation_id}/consent/revoke", headers=session_headers()
        )

    assert retry.status_code == 200
    assert retry.json()["revokedAt"] == NOW.isoformat().replace("+00:00", "Z")
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "deleted"
        revoked_events = list(
            session.scalars(
                select(AuditEvent).where(AuditEvent.action == "consent_revoked")
            )
        )
        assert len(revoked_events) == 1
        link = load_link(session, consultation_id)
        assert link.revoked_at == NOW
