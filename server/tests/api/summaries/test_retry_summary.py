"""C-028 summary retry contract, state gates, auth, retries, and envelope tests."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from summary_helpers import (
    NOW,
    SECOND_SESSION_KEY,
    ScriptedLanguageModel,
    assert_error_envelope,
    bearer_headers,
    build_extraction_worker,
    count_rows,
    grant_dual_consent,
    load_extraction_job,
    load_summary,
    seed_failed_extraction,
    seed_medicine_reference,
    seed_summary,
    seed_transcript,
    session_headers,
    start_consultation,
)

from app.adapters.language_model import LanguageModelTimeout
from app.jobs.clock import FixedClock
from app.models.consultation import Consultation
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import SummaryItem
from app.services.extraction.service import SummaryService

SEGMENT_TEXT = "Take Panadol 500 mg twice daily."


def _success_output(segment_id: str) -> dict[str, object]:
    return {
        "schemaVersion": "visit-extraction-v1",
        "items": [
            {
                "section": "medicines",
                "text": "Panadol 500 mg twice daily",
                "medicineName": "Panadol",
                "dose": "500 mg twice daily",
                "sources": [{"segmentId": segment_id, "quote": SEGMENT_TEXT}],
            }
        ],
    }


def _seed_failed_case(
    client: TestClient,
    session_factory: sessionmaker[Session],
    *,
    session_key: str = "summary-test-session-key-001",
) -> tuple[str, str, str]:
    consultation_id, token = start_consultation(client, session_key=session_key)
    grant_dual_consent(client, consultation_id, session_key=session_key)
    segment_ids = seed_transcript(
        session_factory,
        consultation_id,
        consultation_status="failed",
        segments=[
            {
                "id": f"seg-{consultation_id}",
                "text": SEGMENT_TEXT,
                "start_seconds": 0.0,
                "end_seconds": 3.0,
            }
        ],
    )
    seed_failed_extraction(session_factory, consultation_id)
    return consultation_id, token, segment_ids[0]


def test_retry_failed_summary_requeues_reuses_transcript_and_completes(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    consultation_id, _token, segment_id = _seed_failed_case(
        api_client, session_factory
    )
    seed_medicine_reference(session_factory)
    before = api_client.get(
        f"/consultations/{consultation_id}/summary",
        headers={**session_headers(), "X-Correlation-ID": "corr-before-retry"},
    )
    assert before.status_code == 409
    assert_error_envelope(before.json(), "corr-before-retry", "conflict")
    recordings_before = count_rows(session_factory, Recording)

    retried = api_client.post(
        f"/consultations/{consultation_id}/summary/retry",
        headers={**bearer_headers(_token), "X-Correlation-ID": "corr-retry-202"},
    )

    assert retried.status_code == 202
    assert retried.headers["X-Correlation-ID"] == "corr-retry-202"
    body = retried.json()
    assert set(body) == {
        "id",
        "status",
        "createdAt",
        "updatedAt",
        "followUpDate",
        "retentionExpiresAt",
    }
    assert body["id"] == consultation_id
    assert body["status"] == "processing"
    assert body["updatedAt"] == NOW.isoformat().replace("+00:00", "Z")
    assert count_rows(session_factory, Recording) == recordings_before

    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "processing"
        summary = session.scalar(
            select(SummaryItem).where(SummaryItem.id.is_not(None))
        )
        assert summary is None
        from app.models.summary import VisitSummary

        stored_summary = session.scalar(select(VisitSummary))
        assert stored_summary is not None
        assert stored_summary.status == "pending"
    job = load_extraction_job(session_factory, consultation_id)
    assert job is not None
    assert job.status == "queued"
    assert job.attempts == 0
    assert job.next_attempt_at == NOW
    assert job.lease_expires_at is None
    assert job.last_error_code is None
    assert job.outcome is None

    adapter = ScriptedLanguageModel(results=[_success_output(segment_id)])
    worker = build_extraction_worker(session_factory, adapter, clock)
    outcome = worker.run(job.idempotency_key)
    assert outcome.status == "completed"

    ready = api_client.get(
        f"/consultations/{consultation_id}/summary",
        headers=bearer_headers(_token),
    )
    assert ready.status_code == 200
    items = ready.json()["items"]
    assert len(items) == 1
    assert items[0]["text"] == "Panadol 500 mg twice daily"
    assert items[0]["genericName"] == "Paracetamol"
    assert items[0]["sources"][0]["segmentId"] == segment_id


def test_retry_repeated_failure_returns_both_to_failed_and_can_retry_again(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    consultation_id, _token, _segment_id = _seed_failed_case(
        api_client, session_factory
    )
    first = api_client.post(
        f"/consultations/{consultation_id}/summary/retry", headers=session_headers()
    )
    assert first.status_code == 202
    job = load_extraction_job(session_factory, consultation_id)
    assert job is not None
    adapter = ScriptedLanguageModel(
        results=[LanguageModelTimeout(), LanguageModelTimeout(), LanguageModelTimeout()]
    )
    worker = build_extraction_worker(session_factory, adapter, clock)

    for seconds in (0, 5, 15):
        if seconds:
            clock.advance_to(NOW + timedelta(seconds=seconds))
        outcome = worker.run(job.idempotency_key if seconds == 0 else job.idempotency_key)
        assert outcome is not None
        if seconds < 15:
            assert outcome.status == "failed"
            summary = load_summary(session_factory, consultation_id)
            assert summary is not None
            assert summary.status == "pending"
        else:
            assert outcome.status == "dead_letter"

    summary = load_summary(session_factory, consultation_id)
    assert summary is not None
    assert summary.status == "failed"
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "failed"
        assert session.scalar(select(SummaryItem)) is None

    unavailable = api_client.get(
        f"/consultations/{consultation_id}/summary",
        headers={**session_headers(), "X-Correlation-ID": "corr-again-409"},
    )
    assert unavailable.status_code == 409
    assert_error_envelope(unavailable.json(), "corr-again-409", "conflict")

    retry_again = api_client.post(
        f"/consultations/{consultation_id}/summary/retry",
        headers={**session_headers(), "X-Correlation-ID": "corr-retry-again"},
    )
    assert retry_again.status_code == 202
    assert retry_again.json()["status"] == "processing"


def test_retry_conflicts_when_summary_pending_ready_missing_or_transcript_missing(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    pending_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, pending_id)
    seed_transcript(session_factory, pending_id)
    seed_summary(session_factory, pending_id, status="pending", items=[])

    ready_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, ready_id)
    seed_transcript(session_factory, ready_id)
    seed_summary(session_factory, ready_id, status="ready", items=[])

    no_summary_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, no_summary_id)

    no_transcript_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, no_transcript_id)
    seed_transcript(session_factory, no_transcript_id, consultation_status="failed")
    seed_failed_extraction(session_factory, no_transcript_id)
    with session_factory() as session:
        # Remove the transcript rows to model no usable transcript content.
        for segment in session.scalars(
            select(TranscriptSegment).where(
                TranscriptSegment.consultation_id == no_transcript_id
            )
        ):
            session.delete(segment)
        session.commit()

    for consultation_id in (
        pending_id,
        ready_id,
        no_summary_id,
        no_transcript_id,
    ):
        response = api_client.post(
            f"/consultations/{consultation_id}/summary/retry",
            headers={**session_headers(), "X-Correlation-ID": "corr-retry-409"},
        )
        assert response.status_code == 409
        assert_error_envelope(response.json(), "corr-retry-409", "conflict")


def test_retry_auth_scope_expiry_revocation_and_retention_gates(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    consultation_id, token, _segment_id = _seed_failed_case(
        api_client, session_factory
    )
    other_id, other_token = start_consultation(
        api_client, session_key=SECOND_SESSION_KEY
    )

    missing = api_client.post(
        f"/consultations/{consultation_id}/summary/retry",
        headers={"X-Correlation-ID": "corr-retry-401"},
    )
    wrong_session = api_client.post(
        f"/consultations/{consultation_id}/summary/retry",
        headers={
            **session_headers(SECOND_SESSION_KEY),
            "X-Correlation-ID": "corr-retry-401",
        },
    )
    cross_token = api_client.post(
        f"/consultations/{consultation_id}/summary/retry",
        headers={**bearer_headers(other_token), "X-Correlation-ID": "corr-retry-401"},
    )
    for response in (missing, wrong_session, cross_token):
        assert response.status_code == 401
        assert_error_envelope(response.json(), "corr-retry-401", "unauthorized")

    unknown = api_client.post(
        "/consultations/missing-consultation/summary/retry",
        headers={**session_headers(), "X-Correlation-ID": "corr-retry-404"},
    )
    assert unknown.status_code == 404
    assert_error_envelope(unknown.json(), "corr-retry-404", "not_found")

    clock.advance_to(NOW + timedelta(days=14))
    for response in (
        api_client.post(
            f"/consultations/{consultation_id}/summary/retry",
            headers={**session_headers(), "X-Correlation-ID": "corr-retry-410"},
        ),
        api_client.post(
            f"/consultations/{consultation_id}/summary/retry",
            headers={**bearer_headers(token), "X-Correlation-ID": "corr-retry-410"},
        ),
    ):
        assert response.status_code == 410
        assert_error_envelope(response.json(), "corr-retry-410", "gone")

    clock.advance_to(NOW)
    revoked_id, revoked_token, _ = _seed_failed_case(
        api_client, session_factory, session_key=SECOND_SESSION_KEY
    )
    revoked = api_client.post(
        f"/consultations/{revoked_id}/consent/revoke",
        headers=session_headers(SECOND_SESSION_KEY),
    )
    assert revoked.status_code == 200
    for response in (
        api_client.post(
            f"/consultations/{revoked_id}/summary/retry",
            headers={**session_headers(SECOND_SESSION_KEY), "X-Correlation-ID": "corr-retry-gone"},
        ),
        api_client.post(
            f"/consultations/{revoked_id}/summary/retry",
            headers={**bearer_headers(revoked_token), "X-Correlation-ID": "corr-retry-gone"},
        ),
    ):
        assert response.status_code == 410
        assert_error_envelope(response.json(), "corr-retry-gone", "gone")

    deleted_id, _ = start_consultation(api_client)
    with session_factory() as session:
        consultation = session.get(Consultation, deleted_id)
        assert consultation is not None
        consultation.status = "deleted"
        session.commit()
    deleted = api_client.post(
        f"/consultations/{deleted_id}/summary/retry",
        headers={**session_headers(), "X-Correlation-ID": "corr-retry-deleted"},
    )
    assert deleted.status_code == 410
    assert_error_envelope(deleted.json(), "corr-retry-deleted", "gone")
    assert other_id != consultation_id


def test_retry_unhandled_error_returns_safe_500_envelope(
    application: FastAPI,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TestClient(application, raise_server_exceptions=False) as client:
        consultation_id, _token, _segment_id = _seed_failed_case(
            client, session_factory
        )

        def fail(self: SummaryService, access: object) -> object:
            raise RuntimeError("SUMMARY_RETRY_SECRET_EXCEPTION")

        monkeypatch.setattr(SummaryService, "retry_summary", fail)
        response = client.post(
            f"/consultations/{consultation_id}/summary/retry",
            headers={**session_headers(), "X-Correlation-ID": "corr-retry-500"},
        )

    assert response.status_code == 500
    assert_error_envelope(response.json(), "corr-retry-500", "internal_error")
    assert "SUMMARY_RETRY_SECRET_EXCEPTION" not in response.text
