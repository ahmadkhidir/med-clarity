"""C-018 explanation read contract, ordering, states, auth, and log-hygiene tests."""

from __future__ import annotations

from datetime import timedelta
from io import StringIO

from explanation_helpers import (
    NOW,
    SECOND_SESSION_KEY,
    SECRET_QUOTE,
    SECRET_STATEMENT,
    SECRET_TRANSCRIPT,
    assert_error_envelope,
    bearer_headers,
    grant_dual_consent,
    seed_explanation,
    seed_medicine_reference,
    seed_summary,
    seed_transcript,
    session_headers,
    start_consultation,
)
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.models.consultation import AccessLink, ConsentRecord, Consultation
from app.models.explanation import Explanation


def _seed_ready_explanation(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> tuple[str, str]:
    consultation_id, token = start_consultation(client)
    grant_dual_consent(client, consultation_id)
    seed_transcript(
        session_factory,
        consultation_id,
        segments=[
            {
                "id": "seg-cond-1",
                "text": "Condition first quote.",
                "start_seconds": 1.0,
            },
            {
                "id": "seg-cond-2",
                "text": "Condition second quote.",
                "start_seconds": 5.0,
            },
            {
                "id": "seg-med",
                "text": "Take Panadol 500 mg twice daily.",
                "start_seconds": 10.0,
            },
            {
                "id": "seg-warn",
                "text": "Come back if fever.",
                "start_seconds": 20.0,
            },
        ],
    )
    seed_medicine_reference(session_factory, uses=SECRET_QUOTE)
    seed_explanation(
        session_factory,
        consultation_id,
        status="ready",
        statements=[
            {
                "id": "stmt-warn",
                "section": "warning_signs",
                "text": "Return if fever.",
                "position": 0,
                "citations": [
                    {
                        "segmentId": "seg-warn",
                        "quote": "Come back if fever.",
                        "quoteStartSeconds": 20.0,
                    }
                ],
            },
            {
                "id": "stmt-cond-2",
                "section": "condition",
                "text": "Second condition statement.",
                "position": 1,
                "citations": [
                    {
                        "segmentId": "seg-cond-2",
                        "quote": "Condition second quote.",
                        "quoteStartSeconds": 5.0,
                    }
                ],
            },
            {
                "id": "stmt-cond-1",
                "section": "condition",
                "text": "First condition statement.",
                "position": 0,
                "citations": [
                    {
                        "segmentId": "seg-cond-1",
                        "quote": "Condition first quote.",
                        "quoteStartSeconds": 1.0,
                    }
                ],
            },
            {
                "id": "stmt-med",
                "section": "medicines",
                "text": SECRET_STATEMENT,
                "position": 0,
                "citations": [
                    {
                        "segmentId": "seg-med",
                        "quote": "Take Panadol 500 mg twice daily.",
                        "quoteStartSeconds": 10.0,
                    },
                    {
                        "medicineReferenceId": "med-paracetamol",
                        "referenceField": "uses",
                        "quote": SECRET_QUOTE,
                    },
                ],
            },
        ],
    )
    return consultation_id, token


def test_get_ready_explanation_orders_statements_citations_and_matches_contract_envelope(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    consultation_id, token = _seed_ready_explanation(api_client, session_factory)
    response = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers={**session_headers(), "X-Correlation-ID": "corr-explanation-200"},
    )
    assert response.status_code == 200, response.text
    assert response.headers["X-Correlation-ID"] == "corr-explanation-200"
    body = response.json()
    assert set(body) == {"explanation", "statements"}
    explanation = body["explanation"]
    assert set(explanation) == {
        "id",
        "consultationId",
        "language",
        "status",
        "createdAt",
        "updatedAt",
    }
    assert explanation["consultationId"] == consultation_id
    assert explanation["language"] == "en-NG"
    assert explanation["status"] == "ready"
    statements = body["statements"]
    assert [statement["id"] for statement in statements] == [
        "stmt-cond-1",
        "stmt-cond-2",
        "stmt-med",
        "stmt-warn",
    ]
    assert [statement["position"] for statement in statements[:2]] == [0, 1]
    for statement in statements:
        assert set(statement) == {
            "id",
            "explanationId",
            "section",
            "text",
            "position",
            "createdAt",
            "citations",
        }
        assert len(statement["citations"]) >= 1
    medicine = statements[2]
    assert len(medicine["citations"]) == 2
    transcript_citation, reference_citation = medicine["citations"]
    assert set(transcript_citation) == {
        "id",
        "statementId",
        "segmentId",
        "medicineReferenceId",
        "referenceField",
        "quote",
        "quoteTranslation",
        "quoteLanguage",
        "createdAt",
        "quoteStartSeconds",
    }
    assert transcript_citation["segmentId"] == "seg-med"
    assert transcript_citation["quote"] == "Take Panadol 500 mg twice daily."
    assert transcript_citation["quoteStartSeconds"] == 10.0
    assert transcript_citation["quoteLanguage"] == "en-NG"
    assert transcript_citation["medicineReferenceId"] is None
    assert transcript_citation["referenceField"] is None
    assert reference_citation["segmentId"] is None
    assert reference_citation["medicineReferenceId"] == "med-paracetamol"
    assert reference_citation["referenceField"] == "uses"
    assert reference_citation["quote"] == SECRET_QUOTE
    assert reference_citation["quoteLanguage"] is None
    assert reference_citation["quoteStartSeconds"] is None
    dumped = response.text
    for forbidden in ("idempotencyKey", "attempts", "outcome", "leaseExpiresAt", "jobId"):
        assert forbidden not in dumped

    # Both signed-link and session-key access work; omitted language defaults to en-NG.
    via_link = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers=bearer_headers(token),
    )
    assert via_link.status_code == 200
    assert via_link.json()["explanation"]["language"] == "en-NG"
    explicit = api_client.get(
        f"/consultations/{consultation_id}/explanation?language=en-NG",
        headers=session_headers(),
    )
    assert explicit.status_code == 200
    missing_language = api_client.get(
        f"/consultations/{consultation_id}/explanation?language=pcm",
        headers=session_headers(),
    )
    assert missing_language.status_code == 404
    assert_error_envelope(
        missing_language.json(),
        missing_language.headers.get("X-Correlation-ID", ""),
        "not_found",
    )
    invalid_language = api_client.get(
        f"/consultations/{consultation_id}/explanation?language=fr",
        headers={**session_headers(), "X-Correlation-ID": "corr-bad-language"},
    )
    assert invalid_language.status_code == 422
    assert_error_envelope(invalid_language.json(), "corr-bad-language", "validation_error")


def test_get_explanation_pending_and_failed_return_409_without_partial_text(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    consultation_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    seed_transcript(session_factory, consultation_id)
    seed_summary(
        session_factory,
        consultation_id,
        status="ready",
        items=[
            {
                "section": "medicines",
                "text": "Panadol 500 mg",
                "sources": [{"segmentId": f"seg-{consultation_id}-1", "quote": SECRET_TRANSCRIPT}],
            }
        ],
    )
    seed_explanation(
        session_factory,
        consultation_id,
        status="pending",
        statements=[
            {
                "section": "medicines",
                "text": "must not appear while pending",
                "position": 0,
                "citations": [
                    {
                        "segmentId": f"seg-{consultation_id}-1",
                        "quote": SECRET_TRANSCRIPT,
                    }
                ],
            }
        ],
    )
    summary_while_pending = api_client.get(
        f"/consultations/{consultation_id}/summary", headers=session_headers()
    )
    assert summary_while_pending.status_code == 200

    pending = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers={**session_headers(), "X-Correlation-ID": "corr-pending-409"},
    )
    assert pending.status_code == 409
    assert_error_envelope(pending.json(), "corr-pending-409", "conflict")
    assert pending.json()["error"].get("retryable") is not True
    assert "statements" not in pending.json()
    assert "must not appear" not in pending.text

    with session_factory() as session:
        explanation = session.query(Explanation).one()
        explanation.status = "failed"
        session.commit()
    failed = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers={**session_headers(), "X-Correlation-ID": "corr-failed-409"},
    )
    assert failed.status_code == 409
    assert_error_envelope(failed.json(), "corr-failed-409", "conflict")
    assert failed.json()["error"]["retryable"] is True
    assert "statements" not in failed.json()


def test_get_explanation_returns_404_for_no_explanation_or_zero_item_summary(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    consultation_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    seed_transcript(session_factory, consultation_id)
    seed_summary(session_factory, consultation_id, status="ready", items=[])
    response = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers={**session_headers(), "X-Correlation-ID": "corr-zero-404"},
    )
    assert response.status_code == 404
    assert_error_envelope(response.json(), "corr-zero-404", "not_found")
    summary = api_client.get(
        f"/consultations/{consultation_id}/summary", headers=session_headers()
    )
    assert summary.status_code == 200
    assert summary.json()["items"] == []


def test_get_explanation_auth_scope_and_lifecycle_gates(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    consultation_id, token = _seed_ready_explanation(api_client, session_factory)

    no_auth = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers={"X-Correlation-ID": "corr-no-auth"},
    )
    assert no_auth.status_code == 401
    assert_error_envelope(no_auth.json(), "corr-no-auth", "unauthorized")

    other_session = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers=session_headers(SECOND_SESSION_KEY),
    )
    assert other_session.status_code == 401

    with session_factory() as session:
        link = session.query(AccessLink).filter_by(consultation_id=consultation_id).one()
        link.revoked_at = NOW
        session.commit()
    revoked_link = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers=bearer_headers(token),
    )
    assert revoked_link.status_code == 410

    with session_factory() as session:
        link = session.query(AccessLink).filter_by(consultation_id=consultation_id).one()
        link.revoked_at = None
        link.expires_at = NOW - timedelta(seconds=1)
        session.commit()
    expired_link = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers=bearer_headers(token),
    )
    assert expired_link.status_code == 410

    with session_factory() as session:
        consent = session.query(ConsentRecord).filter_by(consultation_id=consultation_id).one()
        consent.revoked_at = NOW
        session.commit()
    revoked_consent = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers=session_headers(),
    )
    assert revoked_consent.status_code == 410

    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = "deleted"
        session.commit()
    deleted = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers=session_headers(),
    )
    assert deleted.status_code == 410

    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = "ready"
        consultation.retention_expires_at = NOW - timedelta(seconds=1)
        session.commit()
    expired = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers=session_headers(),
    )
    assert expired.status_code == 410


def test_get_explanation_logs_carry_no_transcript_statement_quote_or_token(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    log_buffer: StringIO,
) -> None:
    consultation_id, token = _seed_ready_explanation(api_client, session_factory)
    response = api_client.get(
        f"/consultations/{consultation_id}/explanation",
        headers={**session_headers(), "X-Correlation-ID": "corr-log-clean"},
    )
    assert response.status_code == 200
    logged = log_buffer.getvalue()
    for secret in (SECRET_TRANSCRIPT, SECRET_STATEMENT, SECRET_QUOTE, token):
        assert secret not in logged
