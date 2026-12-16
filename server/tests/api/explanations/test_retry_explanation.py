"""C-020 explanation retry contract, lifecycle, retries, auth, and log-hygiene tests."""

from __future__ import annotations

from datetime import timedelta
from io import StringIO

from explanation_helpers import (
    NOW,
    SECRET_QUOTE,
    SECRET_STATEMENT,
    SECRET_TRANSCRIPT,
    ScriptedLanguageModel,
    assert_error_envelope,
    bearer_headers,
    build_explanation_worker,
    count_rows,
    grant_dual_consent,
    load_explanation,
    load_explanation_job,
    seed_failed_explanation,
    seed_medicine_reference,
    seed_summary,
    seed_transcript,
    session_headers,
    start_consultation,
)
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.language_model import LanguageModelTimeout
from app.jobs.clock import FixedClock
from app.models.consultation import AccessLink, ConsentRecord, Consultation
from app.models.explanation import (
    Explanation,
    ExplanationCitation,
    ExplanationJob,
    ExplanationStatement,
)
from app.models.recording import TranscriptSegment
from app.models.summary import SummaryItem, SummarySource

SEG_MED_TEXT = "Take Panadol 500 mg twice daily."
SEG_FOLLOW_TEXT = f"Return in two weeks. {SECRET_TRANSCRIPT}"


def _valid_output(consultation_id: str) -> dict[str, object]:
    return {
        "schemaVersion": "visit-explanation-v1",
        "statements": [
            {
                "section": "medicines",
                "text": SECRET_STATEMENT,
                "summaryItemIds": [f"item-med-{consultation_id}"],
                "citations": [
                    {"segmentId": f"seg-med-{consultation_id}", "quote": SEG_MED_TEXT},
                    {
                        "medicineReferenceId": "med-paracetamol",
                        "referenceField": "uses",
                        "quote": SECRET_QUOTE,
                    },
                ],
            },
            {
                "section": "follow_up",
                "text": "Return to the clinic in two weeks.",
                "summaryItemIds": [f"item-follow-{consultation_id}"],
                "citations": [
                    {
                        "segmentId": f"seg-follow-{consultation_id}",
                        "quote": SEG_FOLLOW_TEXT,
                    }
                ],
            },
        ],
    }


def _seed_retryable_case(
    client: TestClient,
    session_factory: sessionmaker[Session],
    *,
    consultation_id: str | None = None,
) -> tuple[str, str]:
    if consultation_id is None:
        consultation_id, token = start_consultation(client)
        grant_dual_consent(client, consultation_id)
    else:
        token = ""
    seg_med = f"seg-med-{consultation_id}"
    seg_follow = f"seg-follow-{consultation_id}"
    seed_transcript(
        session_factory,
        consultation_id,
        consultation_status="ready",
        segments=[
            {
                "id": seg_med,
                "text": SEG_MED_TEXT,
                "start_seconds": 0.0,
            },
            {
                "id": seg_follow,
                "text": SEG_FOLLOW_TEXT,
                "start_seconds": 4.0,
            },
        ],
    )
    seed_medicine_reference(session_factory, uses=SECRET_QUOTE)
    seed_summary(
        session_factory,
        consultation_id,
        status="ready",
        items=[
            {
                "id": f"item-med-{consultation_id}",
                "section": "medicines",
                "text": "Panadol 500 mg twice daily",
                "position": 0,
                "flags": [],
                "genericName": "Paracetamol",
                "sources": [{"segmentId": seg_med, "quote": SEG_MED_TEXT}],
            },
            {
                "id": f"item-follow-{consultation_id}",
                "section": "follow_up",
                "text": "Return in two weeks",
                "position": 0,
                "flags": [],
                "genericName": None,
                "sources": [{"segmentId": seg_follow, "quote": "Return in two weeks."}],
            },
        ],
    )
    seed_failed_explanation(session_factory, consultation_id)
    return consultation_id, token


def test_retry_failed_explanation_requeues_and_worker_publishes_grounded_ready(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    consultation_id, token = _seed_retryable_case(api_client, session_factory)
    before = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers={**session_headers(), "X-Correlation-ID": "corr-before-retry"},
    )
    assert before.status_code == 409
    assert before.json()["error"]["retryable"] is True

    retried = api_client.post(
        f"/consultations/{consultation_id}/explanation/retry",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-retry-202"},
    )
    assert retried.status_code == 202, retried.text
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
    explanation = load_explanation(session_factory, consultation_id)
    assert explanation is not None
    assert explanation.status == "pending"
    assert explanation.updated_at == NOW
    job = load_explanation_job(session_factory, consultation_id)
    assert job is not None
    assert job.status == "queued"
    assert job.attempts == 0
    assert job.next_attempt_at == NOW
    assert job.lease_expires_at is None
    assert job.last_error_code is None
    assert job.outcome is None
    assert count_rows(session_factory, ExplanationStatement) == 0
    assert count_rows(session_factory, ExplanationCitation) == 0

    adapter = ScriptedLanguageModel(results=[_valid_output(consultation_id)])
    worker = build_explanation_worker(session_factory, adapter, clock)
    outcome = worker.run(job.idempotency_key)
    assert outcome.status == "completed"
    explanation = load_explanation(session_factory, consultation_id)
    assert explanation is not None and explanation.status == "ready"
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None and consultation.status == "ready"
    ready = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers=session_headers(),
    )
    assert ready.status_code == 200
    statements = ready.json()["statements"]
    assert [statement["section"] for statement in statements] == [
        "medicines",
        "follow_up",
    ]
    assert statements[0]["text"] == SECRET_STATEMENT
    assert len(statements[0]["citations"]) == 2
    transcript_citation = statements[0]["citations"][0]
    reference_citation = statements[0]["citations"][1]
    assert transcript_citation["quote"] == SEG_MED_TEXT
    assert transcript_citation["quoteStartSeconds"] == 0.0
    assert reference_citation["segmentId"] is None
    assert reference_citation["quoteStartSeconds"] is None
    assert reference_citation["quote"] == SECRET_QUOTE


def test_retry_repeated_failure_returns_both_failed_and_allows_retrying_again(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    log_buffer: StringIO,
) -> None:
    consultation_id, _token = _seed_retryable_case(api_client, session_factory)
    first = api_client.post(
        f"/consultations/{consultation_id}/explanation/retry",
        headers=session_headers(),
    )
    assert first.status_code == 202
    job = load_explanation_job(session_factory, consultation_id)
    assert job is not None
    adapter = ScriptedLanguageModel(
        results=[LanguageModelTimeout(), LanguageModelTimeout(), LanguageModelTimeout()]
    )
    worker = build_explanation_worker(session_factory, adapter, clock)
    for seconds in (0, 5, 15):
        clock.advance_to(NOW + timedelta(seconds=seconds))
        outcome = worker.run(job.idempotency_key)
        if seconds < 15:
            assert outcome.status == "failed"
            explanation = load_explanation(session_factory, consultation_id)
            assert explanation is not None and explanation.status == "pending"
            with session_factory() as session:
                consultation = session.get(Consultation, consultation_id)
                assert consultation is not None and consultation.status == "processing"
        else:
            assert outcome.status == "dead_letter"

    explanation = load_explanation(session_factory, consultation_id)
    assert explanation is not None and explanation.status == "failed"
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None and consultation.status == "failed"
    assert count_rows(session_factory, ExplanationStatement) == 0
    assert count_rows(session_factory, ExplanationCitation) == 0
    failed = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers={**session_headers(), "X-Correlation-ID": "corr-failed-again"},
    )
    assert failed.status_code == 409
    assert failed.json()["error"]["retryable"] is True

    retry_again = api_client.post(
        f"/consultations/{consultation_id}/explanation/retry",
        headers=session_headers(),
    )
    assert retry_again.status_code == 202
    assert retry_again.json()["status"] == "processing"
    job = load_explanation_job(session_factory, consultation_id)
    assert job is not None
    assert job.status == "queued"
    assert job.attempts == 0
    clock.advance_to(NOW + timedelta(seconds=16))
    success_adapter = ScriptedLanguageModel(results=[_valid_output(consultation_id)])
    success_worker = build_explanation_worker(session_factory, success_adapter, clock)
    outcome = success_worker.run(job.idempotency_key)
    assert outcome.status == "completed"
    ready = api_client.get(
        f"/consultations/{consultation_id}/explanation", headers=session_headers()
    )
    assert ready.status_code == 200
    logged = log_buffer.getvalue()
    for secret in (SECRET_TRANSCRIPT, SECRET_STATEMENT, SECRET_QUOTE):
        assert secret not in logged


def test_retry_conflicts_409_for_non_retryable_states_and_incomplete_inputs(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    def _assert_conflict(consultation_id: str) -> None:
        response = api_client.post(
            f"/consultations/{consultation_id}/explanation/retry",
            headers={**session_headers(), "X-Correlation-ID": "corr-conflict-409"},
        )
        assert response.status_code == 409, response.text
        assert_error_envelope(response.json(), "corr-conflict-409", "conflict")

    # Pending explanation.
    pending_id, _ = _seed_retryable_case(api_client, session_factory)
    with session_factory() as session:
        explanation = session.scalar(
            select(Explanation).where(Explanation.consultation_id == pending_id)
        )
        assert explanation is not None
        explanation.status = "pending"
        consultation = session.get(Consultation, pending_id)
        assert consultation is not None
        consultation.status = "processing"
        job = session.scalar(
            select(ExplanationJob).where(
                ExplanationJob.consultation_id == pending_id
            )
        )
        if job is not None:
            job.status = "queued"
        session.commit()
    _assert_conflict(pending_id)

    # Ready explanation.
    ready_id, _ = _seed_ai_ready_case(api_client, session_factory)
    _assert_conflict(ready_id)

    # Summary pending or failed.
    for summary_status in ("pending", "failed"):
        cid, _ = _seed_retryable_case(api_client, session_factory)
        with session_factory() as session:
            from app.models.summary import VisitSummary

            summary = session.scalar(
                select(VisitSummary).where(VisitSummary.consultation_id == cid)
            )
            assert summary is not None
            summary.status = summary_status
            session.commit()
        _assert_conflict(cid)

    # Summary ready with zero items.
    zero_id, _ = _seed_retryable_case(api_client, session_factory)
    with session_factory() as session:
        from app.models.summary import VisitSummary

        summary = session.scalar(
            select(VisitSummary).where(VisitSummary.consultation_id == zero_id)
        )
        assert summary is not None
        session.execute(
            delete(SummarySource).where(
                SummarySource.summary_item_id.in_(
                    select(SummaryItem.id).where(SummaryItem.summary_id == summary.id)
                )
            )
        )
        session.execute(delete(SummaryItem).where(SummaryItem.summary_id == summary.id))
        session.commit()
    _assert_conflict(zero_id)

    # Missing explanation for ready non-empty summary.
    missing_id, _ = _seed_retryable_case(api_client, session_factory)
    with session_factory() as session:
        session.execute(
            delete(Explanation).where(Explanation.consultation_id == missing_id)
        )
        session.commit()
    _assert_conflict(missing_id)

    # Missing transcript.
    no_transcript_id, _ = _seed_retryable_case(api_client, session_factory)
    with session_factory() as session:
        session.execute(
            delete(TranscriptSegment).where(
                TranscriptSegment.consultation_id == no_transcript_id
            )
        )
        session.commit()
    _assert_conflict(no_transcript_id)

    # Failed explanation but consultation not failed.
    wrong_consult_status_id, _ = _seed_retryable_case(api_client, session_factory)
    with session_factory() as session:
        consultation = session.get(Consultation, wrong_consult_status_id)
        assert consultation is not None
        consultation.status = "processing"
        session.commit()
    _assert_conflict(wrong_consult_status_id)


def _seed_ai_ready_case(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> tuple[str, str]:
    consultation_id, token = _seed_retryable_case(client, session_factory)
    with session_factory() as session:
        explanation = session.scalar(
            select(Explanation).where(Explanation.consultation_id == consultation_id)
        )
        assert explanation is not None
        explanation.status = "ready"
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = "ready"
        session.commit()
    return consultation_id, token


def test_retry_requires_auth_and_is_gone_after_expiry_revocation_deletion_or_retention(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    consultation_id, token = _seed_retryable_case(api_client, session_factory)
    no_auth = api_client.post(
        f"/consultations/{consultation_id}/explanation/retry",
        headers={"X-Correlation-ID": "corr-retry-no-auth"},
    )
    assert no_auth.status_code == 401
    assert_error_envelope(no_auth.json(), "corr-retry-no-auth", "unauthorized")

    unknown = api_client.post(
        "/consultations/does-not-exist/explanation/retry",
        headers=session_headers(),
    )
    assert unknown.status_code == 404

    # Revoked signed link.
    with session_factory() as session:
        link = session.scalar(
            select(AccessLink).where(AccessLink.consultation_id == consultation_id)
        )
        assert link is not None
        link.revoked_at = NOW
        session.commit()
    revoked_link = api_client.post(
        f"/consultations/{consultation_id}/explanation/retry",
        headers=bearer_headers(token),
    )
    assert revoked_link.status_code == 410

    # Expired signed link.
    with session_factory() as session:
        link = session.scalar(
            select(AccessLink).where(AccessLink.consultation_id == consultation_id)
        )
        assert link is not None
        link.revoked_at = None
        link.expires_at = NOW - timedelta(seconds=1)
        session.commit()
    expired_link = api_client.post(
        f"/consultations/{consultation_id}/explanation/retry",
        headers=bearer_headers(token),
    )
    assert expired_link.status_code == 410

    # Revoked consent.
    with session_factory() as session:
        consent = session.scalar(
            select(ConsentRecord).where(
                ConsentRecord.consultation_id == consultation_id
            )
        )
        assert consent is not None
        consent.revoked_at = NOW
        session.commit()
    revoked_consent = api_client.post(
        f"/consultations/{consultation_id}/explanation/retry",
        headers=session_headers(),
    )
    assert revoked_consent.status_code == 410

    # Deleted consultation.
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = "deleted"
        session.commit()
    deleted = api_client.post(
        f"/consultations/{consultation_id}/explanation/retry",
        headers=session_headers(),
    )
    assert deleted.status_code == 410

    # Retention elapsed.
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = "failed"
        consultation.retention_expires_at = NOW - timedelta(seconds=1)
        session.commit()
    expired = api_client.post(
        f"/consultations/{consultation_id}/explanation/retry",
        headers=session_headers(),
    )
    assert expired.status_code == 410
