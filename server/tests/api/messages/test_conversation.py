"""C-022 conversation retrieval contract tests (FEAT-006)."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from messages_helpers import (
    NOW,
    assert_error_envelope,
    bearer_headers,
    grant_dual_consent,
    seed_message,
    seed_visit,
    session_headers,
    start_consultation,
)
from sqlalchemy.orm import Session, sessionmaker


def _ready_consultation(
    client: TestClient, session_factory: sessionmaker[Session]
) -> tuple[str, str]:
    consultation_id, token = start_consultation(client)
    grant_dual_consent(client, consultation_id)
    seed_visit(session_factory, consultation_id)
    return consultation_id, token


def test_empty_conversation_returns_empty_messages_and_keeps_access(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, _token = _ready_consultation(api_client, session_factory)
    response = api_client.get(
        f"/consultations/{consultation_id}/conversation",
        headers=session_headers(),
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"messages": []}


def test_conversation_orders_messages_and_projects_citations(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, token = _ready_consultation(api_client, session_factory)
    segment_id = f"seg-{consultation_id}-1"
    seed_message(
        session_factory,
        consultation_id,
        message_id="msg-patient",
        role="patient",
        kind="question",
        text="What did the clinician say about paracetamol?",
        created_at=NOW,
    )
    seed_message(
        session_factory,
        consultation_id,
        message_id="msg-agent",
        role="agent",
        kind="answer",
        text="Take it twice daily.",
        classification="answerable",
        reason="Answered from this visit.",
        next_step=None,
        created_at=NOW + timedelta(microseconds=1),
        citations=[
            {
                "segmentId": segment_id,
                "quote": "CLINICIAN_SAID_TAKE_PARACETAMOL_TWICE_DAILY",
                "quoteStartSeconds": 4.0,
            }
        ],
    )
    response = api_client.get(
        f"/consultations/{consultation_id}/conversation",
        headers=bearer_headers(token),
    )
    assert response.status_code == 200, response.text
    messages = response.json()["messages"]
    assert [message["id"] for message in messages] == ["msg-patient", "msg-agent"]
    assert messages[0]["role"] == "patient"
    assert messages[0]["kind"] == "question"
    assert messages[0]["classification"] is None
    assert messages[0]["reason"] is None
    assert messages[0]["nextStep"] is None
    assert messages[0]["citations"] == []
    reply = messages[1]
    assert reply["role"] == "agent"
    assert reply["kind"] == "answer"
    assert reply["classification"] == "answerable"
    assert reply["nextStep"] is None
    assert len(reply["citations"]) == 1
    citation = reply["citations"][0]
    assert citation["messageId"] == "msg-agent"
    assert citation["segmentId"] == segment_id
    assert citation["medicineReferenceId"] is None
    assert citation["quoteLanguage"] == "en-NG"
    assert citation["quoteStartSeconds"] == 4.0
    assert citation["quoteTranslation"] is None
    assert set(citation) == {
        "id",
        "messageId",
        "segmentId",
        "medicineReferenceId",
        "referenceField",
        "quote",
        "quoteTranslation",
        "quoteLanguage",
        "createdAt",
        "quoteStartSeconds",
    }


def test_conversation_requires_auth_and_scoped_access(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, token = _ready_consultation(api_client, session_factory)
    other_id, _other_token = _ready_consultation(api_client, session_factory)

    missing = api_client.get(f"/consultations/{consultation_id}/conversation")
    assert missing.status_code == 401
    assert_error_envelope(missing.json(), missing.headers["X-Correlation-ID"])

    cross = api_client.get(
        f"/consultations/{other_id}/conversation", headers=bearer_headers(token)
    )
    assert cross.status_code == 401

    unknown = api_client.get(
        "/consultations/missing/conversation",
        headers={"X-Session-Key": "some-session-key-1234567890"},
    )
    assert unknown.status_code == 404
    assert_error_envelope(unknown.json(), unknown.headers["X-Correlation-ID"])


def test_conversation_gone_when_expired_revoked_or_deleted(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, token = _ready_consultation(api_client, session_factory)
    from app.models.consultation import Consultation

    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = "deleted"
        session.commit()
    response = api_client.get(
        f"/consultations/{consultation_id}/conversation",
        headers=session_headers(),
    )
    assert response.status_code == 410
    assert_error_envelope(response.json(), response.headers["X-Correlation-ID"])

    second_id, second_token = _ready_consultation(api_client, session_factory)
    with session_factory() as session:
        consultation = session.get(Consultation, second_id)
        assert consultation is not None
        consultation.retention_expires_at = NOW - timedelta(seconds=1)
        session.commit()
    expired = api_client.get(
        f"/consultations/{second_id}/conversation",
        headers=bearer_headers(second_token),
    )
    assert expired.status_code == 410

    third_id, _third_token = _ready_consultation(api_client, session_factory)
    revoked = api_client.post(
        f"/consultations/{third_id}/consent/revoke", headers=session_headers()
    )
    assert revoked.status_code == 200, revoked.text
    after_revoke = api_client.get(
        f"/consultations/{third_id}/conversation", headers=session_headers()
    )
    assert after_revoke.status_code == 410
