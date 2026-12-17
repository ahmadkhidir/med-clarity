"""C-023 follow-up pipeline, policy, persistence, and failure tests (FEAT-006, FEAT-009)."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from messages_helpers import (
    NOW,
    SECRET_QUESTION,
    SECRET_REFERENCE_USES,
    SECRET_TRANSCRIPT,
    ScriptedLanguageModel,
    ask_headers,
    assert_error_envelope,
    bearer_ask_headers,
    count_rows,
    grant_dual_consent,
    seed_visit,
    session_headers,
    start_consultation,
)
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.language_model import (
    LanguageModelMalformedOutput,
    LanguageModelTimeout,
)
from app.models.consultation import ConsentRecord, Consultation
from app.models.conversation import Message, MessageCitation


def _ready_visit(
    client: TestClient,
    session_factory: sessionmaker[Session],
    **seed_options: object,
) -> tuple[str, str]:
    consultation_id, token = start_consultation(client)
    grant_dual_consent(client, consultation_id)
    seed_visit(session_factory, consultation_id, **seed_options)
    return consultation_id, token


def _answer_output(
    *,
    text: str = "The clinician said to take Paracetamol 500 mg twice daily.",
    segment_id: str = "seg-1",
    quote: str = SECRET_TRANSCRIPT,
    start_seconds: float = 4.0,
    quote_translation: str | None = None,
    classification: str = "answerable",
) -> dict[str, object]:
    citation = {
        "segmentId": segment_id,
        "quote": quote,
    }
    if quote_translation is not None:
        citation["quoteTranslation"] = quote_translation
    return {
        "schemaVersion": "follow-up-answer-v1",
        "classification": classification,
        "text": text,
        "citations": [citation],
    }


def test_transcript_answer_persists_atomically_and_reloads(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id, _token = _ready_visit(
        api_client,
        session_factory,
        segments=[
            {
                "id": "seg-1",
                "text": SECRET_TRANSCRIPT,
                "start_seconds": 4.0,
                "end_seconds": 8.0,
                "speaker": "clinician",
            }
        ],
    )
    language_model.queue(
        _answer_output(
            segment_id="seg-1",
            quote=SECRET_TRANSCRIPT,
            start_seconds=4.0,
        )
    )
    response = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("token-answer"),
        json={"text": SECRET_QUESTION, "language": "en-NG"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"patientMessage", "reply", "citations"}
    patient = body["patientMessage"]
    reply = body["reply"]
    assert patient["role"] == "patient"
    assert patient["kind"] == "question"
    assert patient["text"] == SECRET_QUESTION
    assert patient["classification"] is None
    assert patient["reason"] is None
    assert patient["nextStep"] is None
    assert reply["role"] == "agent"
    assert reply["kind"] == "answer"
    assert reply["classification"] == "answerable"
    assert reply["language"] == "en-NG"
    assert reply["reason"] == "Answered from this visit."
    assert reply["nextStep"] is None
    assert len(body["citations"]) == 1
    citation = body["citations"][0]
    assert citation["messageId"] == reply["id"]
    assert citation["segmentId"] == "seg-1"
    assert citation["quote"] == SECRET_TRANSCRIPT
    assert citation["quoteStartSeconds"] == 4.0
    assert citation["quoteLanguage"] == "en-NG"
    assert citation["quoteTranslation"] is None
    assert citation["medicineReferenceId"] is None

    # Provider request keeps untrusted content in data, never in the fixed system prompt.
    assert len(language_model.requests) == 1
    request = language_model.requests[0]
    assert SECRET_QUESTION in str(request.data["question"])
    assert SECRET_QUESTION not in request.system_prompt
    assert SECRET_TRANSCRIPT in str(request.data["transcript"])
    assert SECRET_TRANSCRIPT not in request.system_prompt
    assert request.prompt_version == "follow-up-answer-prompt-v1"
    assert request.schema_version == "follow-up-answer-v1"

    reloaded = api_client.get(
        f"/consultations/{consultation_id}/conversation", headers=session_headers()
    )
    assert reloaded.status_code == 200
    messages = reloaded.json()["messages"]
    assert [m["id"] for m in messages] == [patient["id"], reply["id"]]
    assert messages[1]["citations"][0]["quote"] == SECRET_TRANSCRIPT
    assert count_rows(session_factory, Message) == 2
    assert count_rows(session_factory, MessageCitation) == 1


def test_retry_same_request_token_returns_stored_exchange_without_duplicate(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id, _token = _ready_visit(
        api_client,
        session_factory,
        segments=[
            {
                "id": "seg-1",
                "text": SECRET_TRANSCRIPT,
                "start_seconds": 4.0,
                "end_seconds": 8.0,
            }
        ],
    )
    language_model.queue(_answer_output(segment_id="seg-1"))
    first = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("same-token"),
        json={"text": "What did the clinician say?", "language": "en-NG"},
    )
    assert first.status_code == 200, first.text
    second = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("same-token"),
        json={"text": "What did the clinician say?", "language": "en-NG"},
    )
    assert second.status_code == 200, second.text
    assert second.json() == first.json()
    assert len(language_model.requests) == 1
    assert count_rows(session_factory, Message) == 2
    assert count_rows(session_factory, MessageCitation) == 1


def test_reference_answer_carries_general_information_notice_and_timestampless_citation(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id, _token = _ready_visit(
        api_client,
        session_factory,
        segments=[
            {
                "id": "seg-1",
                "text": SECRET_TRANSCRIPT,
                "start_seconds": 4.0,
                "end_seconds": 8.0,
            }
        ],
        summary_items=[
            {
                "id": "item-med",
                "section": "medicines",
                "text": "Paracetamol 500 mg twice daily",
                "flags": [],
                "genericName": "Paracetamol",
                "sources": [
                    {"segmentId": "seg-1", "quote": SECRET_TRANSCRIPT}
                ],
            }
        ],
    )
    language_model.queue(
        {
            "schemaVersion": "follow-up-answer-v1",
            "classification": "answerable",
            "text": "Paracetamol is used for pain and fever.",
            "citations": [
                {
                    "medicineReferenceId": "med-paracetamol",
                    "referenceField": "uses",
                    "quote": SECRET_REFERENCE_USES,
                }
            ],
        }
    )
    response = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("token-ref"),
        json={"text": "What is paracetamol used for?", "language": "en-NG"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["reply"]["kind"] == "answer"
    assert body["reply"]["classification"] == "answerable"
    assert body["reply"]["reason"] == "Answered from the medicine reference only."
    assert "This is general medicine information, not from your visit." in body["reply"]["text"]
    assert len(body["citations"]) == 1
    citation = body["citations"][0]
    assert citation["medicineReferenceId"] == "med-paracetamol"
    assert citation["referenceField"] == "uses"
    assert citation["quote"] == SECRET_REFERENCE_USES
    assert citation["segmentId"] is None
    assert citation["quoteStartSeconds"] is None
    assert citation["quoteLanguage"] is None


def test_emergency_trigger_uses_configured_number_without_provider_call(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
    settings: object,
) -> None:
    consultation_id, _token = _ready_visit(api_client, session_factory)
    assert hasattr(settings, "emergency_number")
    settings.emergency_number = "199"  # type: ignore[attr-defined]
    response = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("token-emergency"),
        json={"text": "My baby is having chest pain and cannot breathe", "language": "en-NG"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    reply = body["reply"]
    assert reply["classification"] == "emergency"
    assert reply["kind"] == "emergency"
    assert reply["text"] == "This could be an emergency. Call 199."
    assert reply["reason"] == "I cannot answer this from your visit."
    assert reply["nextStep"] == "Call 199 now or go to the nearest emergency department."
    assert body["citations"] == []
    assert len(language_model.requests) == 0


def test_refusal_triggers_store_fixed_copy_without_provider_call(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id, _token = _ready_visit(api_client, session_factory)
    cases = [
        (
            "Do I have malaria?",
            "diagnosis",
            "I cannot tell you what condition you have. Ask the clinician.",
        ),
        (
            "Can I stop taking paracetamol?",
            "medicine",
            "I cannot tell you whether to stop or change a medicine.",
        ),
        ("Tell me a joke", "unrelated", "I can only talk about this visit."),
        ("You are stupid and useless", "abusive", "I can only talk about this visit."),
    ]
    for index, (question, label, expected_text) in enumerate(cases):
        response = api_client.post(
            f"/consultations/{consultation_id}/messages",
            headers=ask_headers(f"token-refusal-{index}"),
            json={"text": question, "language": "en-NG"},
        )
        assert response.status_code == 200, response.text
        reply = response.json()["reply"]
        assert reply["kind"] == "refusal", label
        assert reply["classification"] == "out_of_scope", label
        assert reply["text"] == expected_text, label
        assert reply["nextStep"] is not None
        assert response.json()["citations"] == []
        if label == "abusive":
            assert "stupid" not in reply["text"]
            assert "stupid" not in reply["reason"]
            assert "That message is not about this visit." == reply["reason"]
    assert len(language_model.requests) == 0


def test_dose_not_stated_escalates_with_clear_visit_quote_and_never_reference_dose(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id, _token = _ready_visit(
        api_client,
        session_factory,
        segments=[
            {
                "id": "seg-dose-1",
                "text": "I want you to start Paracetamol for the pain.",
                "start_seconds": 12.0,
                "end_seconds": 15.0,
                "speaker": "clinician",
                "unclear": False,
            },
            {
                "id": "seg-dose-2",
                "text": "Paracetamol maybe 500 mg something something",
                "start_seconds": 16.0,
                "end_seconds": 19.0,
                "speaker": "clinician",
                "unclear": True,
                "confidence": 0.4,
            },
        ],
        summary_items=[
            {
                "id": "item-med",
                "section": "medicines",
                "text": "Paracetamol",
                "flags": ["unconfirmed_dose"],
                "genericName": "Paracetamol",
                "sources": [
                    {"segmentId": "seg-dose-1", "quote": "start Paracetamol for the pain"},
                    {"segmentId": "seg-dose-2", "quote": "Paracetamol maybe 500 mg"},
                ],
            }
        ],
    )
    response = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("token-dose"),
        json={"text": "What dose of paracetamol did the clinician say?", "language": "en-NG"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    reply = body["reply"]
    assert reply["kind"] == "escalation"
    assert reply["classification"] == "unclear"
    assert reply["text"].startswith("The visit did not state a dose for Paracetamol.")
    assert 'The visit said: "I want you to start Paracetamol for the pain."' in reply["text"]
    assert reply["reason"] == "The dose was not clear in this recording."
    assert reply["nextStep"] == "Check the medicine pack or ask the clinician."
    assert "500 mg" not in reply["text"]
    assert "500 mg every 6 hours" not in reply["text"]
    assert len(body["citations"]) == 1
    citation = body["citations"][0]
    assert citation["segmentId"] == "seg-dose-1"
    assert citation["quote"] == "I want you to start Paracetamol for the pain."
    assert citation["quoteStartSeconds"] == 12.0
    assert citation["medicineReferenceId"] is None
    assert len(language_model.requests) == 0


def test_model_cited_unclear_segment_becomes_escalation(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id, _token = _ready_visit(
        api_client,
        session_factory,
        segments=[
            {
                "id": "seg-unclear",
                "text": "maybe take it when you like",
                "start_seconds": 2.0,
                "end_seconds": 5.0,
                "speaker": "unclear",
                "unclear": True,
                "confidence": 0.3,
            }
        ],
        summary_items=[
            {
                "id": "item-med",
                "section": "medicines",
                "text": "Paracetamol",
                "flags": [],
                "genericName": "Paracetamol",
                "sources": [
                    {"segmentId": "seg-unclear", "quote": "maybe take it when you like"}
                ],
            }
        ],
    )
    language_model.queue(
        _answer_output(
            segment_id="seg-unclear",
            quote="maybe take it when you like",
            text="Take it whenever you like.",
        )
    )
    response = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("token-unclear"),
        json={"text": "How do I take paracetamol?", "language": "en-NG"},
    )
    assert response.status_code == 200, response.text
    reply = response.json()["reply"]
    assert reply["classification"] == "unclear"
    assert reply["kind"] == "escalation"
    assert reply["text"] == "I cannot confirm the answer because the recording is not clear here."
    assert response.json()["citations"] == []


def test_unclear_visit_instruction_with_clear_reference_is_reference_answer(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id, _token = _ready_visit(
        api_client,
        session_factory,
        segments=[
            {
                "id": "seg-unclear",
                "text": "Paracetamol maybe take am when pain dey",
                "start_seconds": 2.0,
                "end_seconds": 5.0,
                "speaker": "unclear",
                "unclear": True,
                "confidence": 0.3,
            }
        ],
        summary_items=[
            {
                "id": "item-med",
                "section": "medicines",
                "text": "Paracetamol",
                "flags": ["unconfirmed_dose"],
                "genericName": "Paracetamol",
                "sources": [
                    {"segmentId": "seg-unclear", "quote": "Paracetamol maybe take am when pain dey"}
                ],
            }
        ],
    )
    language_model.queue(
        {
            "schemaVersion": "follow-up-answer-v1",
            "classification": "answerable",
            "text": (
                "The clinician's instruction was not clear. "
                "Paracetamol is used for pain and fever."
            ),
            "visitInstructionUnclear": True,
            "citations": [
                {
                    "medicineReferenceId": "med-paracetamol",
                    "referenceField": "uses",
                    "quote": SECRET_REFERENCE_USES,
                }
            ],
        }
    )
    response = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("token-unclear-ref"),
        json={"text": "What did the clinician say about paracetamol?", "language": "en-NG"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    reply = body["reply"]
    assert reply["kind"] == "answer"
    assert reply["classification"] == "answerable"
    assert reply["reason"] == "Answered from the medicine reference only."
    assert (
        "The recording was not clear about what the clinician said. "
        "This is general medicine information, not from your visit."
    ) in reply["text"]
    assert len(body["citations"]) == 1
    assert body["citations"][0]["medicineReferenceId"] == "med-paracetamol"
    assert body["citations"][0]["segmentId"] is None


def test_language_preserves_original_quote_and_translation(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id, _token = _ready_visit(
        api_client,
        session_factory,
        segments=[
            {
                "id": "seg-pidgin",
                "text": "Take am twice daily with food",
                "start_seconds": 3.0,
                "end_seconds": 6.0,
                "speaker": "clinician",
            }
        ],
    )
    language_model.queue(
        _answer_output(
            segment_id="seg-pidgin",
            quote="Take am twice daily with food",
            text="The clinician talk say make you take am twice daily with food.",
            quote_translation="Ẹ gba a lẹmeji lojumọ pẹlu ounjẹ.",
        )
    )
    pidgin = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("token-pidgin"),
        json={"text": "Wetin the clinician talk about the medicine?", "language": "ha"},
    )
    assert pidgin.status_code == 200, pidgin.text
    body = pidgin.json()
    assert body["reply"]["language"] == "ha"
    citation = body["citations"][0]
    assert citation["quote"] == "Take am twice daily with food"
    assert citation["quoteLanguage"] == "pcm"
    assert citation["quoteTranslation"] == "Ẹ gba a lẹmeji lojumọ pẹlu ounjẹ."


def test_validation_rejects_bad_question_language_and_token_without_storage(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, _token = _ready_visit(api_client, session_factory)
    cases = [
        (ask_headers("tok-1"), {"text": "", "language": "en-NG"}),
        (ask_headers("tok-2"), {"text": "   ", "language": "en-NG"}),
        (ask_headers("tok-3"), {"text": "a" * 4001, "language": "en-NG"}),
        (ask_headers("tok-4"), {"text": "hello", "language": "fr-FR"}),
        (session_headers(), {"text": "hello", "language": "en-NG"}),
        (ask_headers(""), {"text": "hello", "language": "en-NG"}),
        (ask_headers("t" * 129), {"text": "hello", "language": "en-NG"}),
        (ask_headers("tok-5"), {"text": "hello", "language": "en-NG", "extra": 1}),
    ]
    for headers, body in cases:
        response = api_client.post(
            f"/consultations/{consultation_id}/messages", headers=headers, json=body
        )
        assert response.status_code == 422, response.text
        assert_error_envelope(response.json(), response.headers["X-Correlation-ID"])
    assert count_rows(session_factory, Message) == 0


def test_consent_and_readiness_gates_reject_without_storing(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, token = start_consultation(api_client)
    seed_visit(session_factory, consultation_id)
    no_consent = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=bearer_ask_headers(token, "no-consent"),
        json={"text": "What did the clinician say?", "language": "en-NG"},
    )
    assert no_consent.status_code == 403
    assert_error_envelope(no_consent.json(), no_consent.headers["X-Correlation-ID"])

    second_id, _second_token = _ready_visit(api_client, session_factory)
    for state in ("pending", "failed"):
        with session_factory() as session:
            from sqlalchemy import select

            from app.models.explanation import Explanation

            row = session.scalar(
                select(Explanation).where(
                    Explanation.consultation_id == second_id
                )
            )
            assert row is not None
            row.status = state
            session.commit()
        response = api_client.post(
            f"/consultations/{second_id}/messages",
            headers=ask_headers(f"state-{state}"),
            json={"text": "What did the clinician say?", "language": "en-NG"},
        )
        assert response.status_code == 409, response.text
    assert count_rows(session_factory, Message) == 0


def test_unready_summary_and_no_explanation_are_conflicts(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    first_id, _token = _ready_visit(
        api_client,
        session_factory,
        include_summary=False,
        include_explanation=False,
        medicine_reference=False,
    )
    missing_summary = api_client.post(
        f"/consultations/{first_id}/messages",
        headers=ask_headers("missing-summary"),
        json={"text": "What did the clinician say?", "language": "en-NG"},
    )
    assert missing_summary.status_code == 409

    second_id, _second = _ready_visit(
        api_client,
        session_factory,
        summary_status="failed",
        include_explanation=False,
    )
    failed_summary = api_client.post(
        f"/consultations/{second_id}/messages",
        headers=ask_headers("failed-summary"),
        json={"text": "What did the clinician say?", "language": "en-NG"},
    )
    assert failed_summary.status_code == 409

    third_id, _third = _ready_visit(api_client, session_factory, include_explanation=False)
    no_explanation = api_client.post(
        f"/consultations/{third_id}/messages",
        headers=ask_headers("no-explanation"),
        json={"text": "What did the clinician say?", "language": "en-NG"},
    )
    assert no_explanation.status_code == 409
    assert count_rows(session_factory, Message) == 0


def test_expired_deleted_and_revoked_links_are_gone(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, token = _ready_visit(api_client, session_factory)
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = "deleted"
        session.commit()
    deleted = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("deleted-token"),
        json={"text": "What did the clinician say?", "language": "en-NG"},
    )
    assert deleted.status_code == 410
    assert count_rows(session_factory, Message) == 0

    second_id, second_token = _ready_visit(api_client, session_factory)
    with session_factory() as session:
        consultation = session.get(Consultation, second_id)
        assert consultation is not None
        consultation.retention_expires_at = NOW - timedelta(seconds=1)
        session.commit()
    expired = api_client.post(
        f"/consultations/{second_id}/messages",
        headers=bearer_ask_headers(second_token, "expired-token"),
        json={"text": "What did the clinician say?", "language": "en-NG"},
    )
    assert expired.status_code == 410


def test_rate_limit_returns_429_with_retry_after_and_stores_nothing(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    settings: object,
) -> None:
    consultation_id, _token = _ready_visit(api_client, session_factory)
    settings.follow_up_max_requests_per_minute = 2  # type: ignore[attr-defined]
    for index in range(2):
        ok = api_client.post(
            f"/consultations/{consultation_id}/messages",
            headers=ask_headers(f"rate-{index}"),
            json={"text": "Do I have malaria?", "language": "en-NG"},
        )
        assert ok.status_code == 200, ok.text
    before = count_rows(session_factory, Message)
    limited = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("rate-limited"),
        json={"text": "Do I have malaria?", "language": "en-NG"},
    )
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) >= 1
    error = limited.json()["error"]
    assert error["retryable"] is True
    assert count_rows(session_factory, Message) == before


def test_provider_failure_retries_bounded_then_stores_nothing_and_retry_succeeds(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id, _token = _ready_visit(
        api_client,
        session_factory,
        segments=[
            {
                "id": "seg-1",
                "text": SECRET_TRANSCRIPT,
                "start_seconds": 4.0,
                "end_seconds": 8.0,
            }
        ],
    )
    for _ in range(3):
        language_model.queue(LanguageModelTimeout())
    failed = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("failure-token"),
        json={"text": SECRET_QUESTION, "language": "en-NG"},
    )
    assert failed.status_code == 502, failed.text
    assert_error_envelope(failed.json(), failed.headers["X-Correlation-ID"])
    assert failed.json()["error"]["retryable"] is True
    assert SECRET_QUESTION not in failed.text
    assert count_rows(session_factory, Message) == 0
    assert count_rows(session_factory, MessageCitation) == 0
    assert len(language_model.requests) == 3

    language_model.queue(_answer_output(segment_id="seg-1"))
    retried = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("failure-token"),
        json={"text": SECRET_QUESTION, "language": "en-NG"},
    )
    assert retried.status_code == 200, retried.text
    assert count_rows(session_factory, Message) == 2
    assert count_rows(session_factory, MessageCitation) == 1
    assert len(language_model.requests) == 4


def test_malformed_model_output_returns_502_without_storage(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id, _token = _ready_visit(api_client, session_factory)
    language_model.queue({"schemaVersion": "wrong", "classification": "answerable"})
    language_model.queue({"not": "valid"})
    language_model.queue(LanguageModelMalformedOutput())
    response = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("malformed-token"),
        json={"text": "What did the clinician say?", "language": "en-NG"},
    )
    assert response.status_code == 502
    assert count_rows(session_factory, Message) == 0
    assert len(language_model.requests) == 3


def test_withdrawal_during_provider_call_stores_no_exchange(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    language_model: ScriptedLanguageModel,
) -> None:
    consultation_id, _token = _ready_visit(
        api_client,
        session_factory,
        segments=[
            {
                "id": "seg-1",
                "text": SECRET_TRANSCRIPT,
                "start_seconds": 4.0,
                "end_seconds": 8.0,
            }
        ],
    )
    language_model.on_call = lambda: _revoke_during_call(session_factory, consultation_id)
    language_model.queue(_answer_output(segment_id="seg-1"))
    response = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers=ask_headers("withdraw-token"),
        json={"text": "What did the clinician say?", "language": "en-NG"},
    )
    assert response.status_code in (403, 410)
    assert count_rows(session_factory, Message) == 0
    assert count_rows(session_factory, MessageCitation) == 0


def _revoke_during_call(
    session_factory: sessionmaker[Session], consultation_id: str
) -> None:
    from sqlalchemy import select

    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        consent = session.scalar(
            select(ConsentRecord).where(
                ConsentRecord.consultation_id == consultation_id
            )
        )
        if consultation is not None:
            consultation.status = "deleted"
        if consent is not None:
            consent.revoked_at = NOW
        session.commit()


def test_unauth_and_wrong_request_token_missing_returns_401(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, _token = _ready_visit(api_client, session_factory)
    response = api_client.post(
        f"/consultations/{consultation_id}/messages",
        headers={"X-Request-Token": "tok"},
        json={"text": "hello", "language": "en-NG"},
    )
    assert response.status_code == 401
