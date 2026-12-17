"""Phase 6 gate live-API acceptance for FEAT-006, FEAT-009, C-022, and C-023.

Boots the shipped FastAPI app, transcription worker, visit-extraction worker, and explanation
worker against a fresh migrated PostgreSQL 17 database, isolated S3-compatible object store,
deterministic localhost ASR and language-model providers. Verifies C-022/C-023 conformance,
auth/session/signed-link and consent gates, 401/403/404/409/410/422/429/500/502 envelopes,
validation, conversation ordering, citation fields and grounding, classification/kind/reason/
nextStep mapping, emergency/escalation/refusal triggers, reference general-information labeling,
provider failure/retry/idempotency, deletion/withdrawal/retention, log hygiene, and migration
upgrade/downgrade.

Anchors: FEAT-006, FEAT-009, C-022, C-023, NFR-004, NFR-015, NFR-018, NFR-019, NFR-020,
NFR-021, NFR-023, NFR-027, NFR-030, NFR-034, NFR-036, NFR-041.
"""

from __future__ import annotations

import json
import math
import struct
import time
import uuid
import wave
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from io import BytesIO
from typing import Any

import httpx
import pytest
from conftest import (
    LLM_API_KEY,
    LLM_MODEL_ID,
    LLM_MODEL_VERSION,
    LLM_PROVIDER,
    REPO_ROOT,
    RICH_SUMMARY_MARKER,
    GateStack,
    LiveServer,
    run_command,
)
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import IntegrityError

MESSAGE_KEYS = {
    "id",
    "consultationId",
    "role",
    "kind",
    "text",
    "language",
    "classification",
    "reason",
    "nextStep",
    "createdAt",
}
CONVERSATION_MESSAGE_KEYS = MESSAGE_KEYS | {"citations"}
CITATION_KEYS = {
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
KIND_BY_CLASSIFICATION = {
    "answerable": "answer",
    "out_of_scope": "refusal",
    "unclear": "escalation",
    "emergency": "emergency",
}
EXPECTED_TABLES = {
    "access_links",
    "alembic_version",
    "audit_events",
    "consent_records",
    "consultations",
    "explanations",
    "explanation_citations",
    "explanation_statements",
    "medicine_checks",
    "medicine_references",
    "messages",
    "message_citations",
    "preferences",
    "recordings",
    "summary_items",
    "summary_sources",
    "transcript_segments",
    "transcription_jobs",
    "visit_summaries",
}


def _session_key(label: str = "session") -> str:
    return f"phase6-gate-{label}-{uuid.uuid4().hex}"


def _correlation(prefix: str) -> str:
    return f"corr-phase6-{prefix}-{uuid.uuid4().hex[:10]}"


def _parse_utc(value: str | datetime) -> datetime:
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    assert parsed.tzinfo is not None, f"timestamp is not timezone-aware: {value!r}"
    assert parsed.utcoffset() == timedelta(0), f"timestamp is not UTC: {value!r}"
    return parsed.astimezone(UTC)


def _make_wav(
    *,
    seconds: float = 8.0,
    sample_rate: int = 8000,
    scenario: str = "TRANSCRIPT",
    extra_marker: bytes = b"PHASE6_AUDIO_SECRET_MARKER",
) -> bytes:
    frames = bytearray()
    for index in range(max(1, int(seconds * sample_rate))):
        sample = int(12000 * math.sin(2 * math.pi * 440 * index / sample_rate))
        frames.extend(struct.pack("<h", sample))
    buffer = BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(bytes(frames))
    return buffer.getvalue() + f"::ASR_SCENARIO:{scenario}::".encode() + extra_marker


def _assert_error(
    response: httpx.Response,
    *,
    status: int,
    correlation_id: str,
    code: str,
) -> dict[str, Any]:
    assert response.status_code == status, (
        f"expected HTTP {status}, got {response.status_code}: {response.text}"
    )
    assert response.headers.get("x-correlation-id") == correlation_id
    payload = response.json()
    assert set(payload) == {"error"}, f"unexpected error payload: {payload}"
    error = payload["error"]
    assert set(error) <= {"code", "message", "correlationId", "retryable"}
    assert error["code"] == code, f"expected code {code!r}, got {error}"
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    return error


def _start(
    client: httpx.Client, session_key: str
) -> tuple[dict[str, Any], str, str]:
    response = client.post("/consultations/start", headers={"X-Session-Key": session_key})
    assert response.status_code == 201, response.text
    body = response.json()
    return body, str(body["accessToken"]), str(body["consultation"]["id"])


def _session_headers(
    session_key: str, *, correlation_id: str | None = None
) -> dict[str, str]:
    headers = {"X-Session-Key": session_key}
    if correlation_id:
        headers["X-Correlation-ID"] = correlation_id
    return headers


def _bearer(token: str, *, correlation_id: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if correlation_id:
        headers["X-Correlation-ID"] = correlation_id
    return headers


def _dual_consent(client: httpx.Client, consultation_id: str, session_key: str) -> None:
    patient = client.post(
        f"/consultations/{consultation_id}/consent/patient",
        headers=_session_headers(session_key),
    )
    assert patient.status_code == 200, patient.text
    clinician = client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=_session_headers(session_key),
        json={"approved": True, "method": "screen"},
    )
    assert clinician.status_code == 200, clinician.text


def _upload(
    client: httpx.Client,
    consultation_id: str,
    headers: dict[str, str],
    *,
    scenario: str,
    duration_seconds: int = 8,
) -> httpx.Response:
    return client.post(
        f"/consultations/{consultation_id}/recording",
        headers=headers,
        data={"durationSeconds": str(duration_seconds), "mimeType": "audio/wav"},
        files={"file": ("visit.wav", _make_wav(scenario=scenario), "audio/wav")},
    )


def _wait_until(
    predicate: Callable[[], Any],
    *,
    description: str,
    timeout: float = 30.0,
    interval: float = 0.05,
) -> Any:
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError(f"Timed out waiting for {description}; last={last!r}")


def _wait_explanation_ready(
    client: httpx.Client, consultation_id: str, headers: dict[str, str], *, timeout: float = 30.0
) -> httpx.Response:
    def ready() -> httpx.Response | None:
        response = client.get(f"/consultations/{consultation_id}/explanation", headers=headers)
        if response.status_code == 200 and response.json()["explanation"]["status"] == "ready":
            return response
        return None

    return _wait_until(
        ready, description=f"ready explanation for {consultation_id}", timeout=timeout
    )


def _wait_summary_ready(
    client: httpx.Client, consultation_id: str, headers: dict[str, str], *, timeout: float = 30.0
) -> httpx.Response:
    def ready() -> httpx.Response | None:
        response = client.get(f"/consultations/{consultation_id}/summary", headers=headers)
        if response.status_code == 200 and response.json()["summary"]["status"] == "ready":
            return response
        return None

    return _wait_until(
        ready, description=f"ready summary for {consultation_id}", timeout=timeout
    )


def _create_flow(
    client: httpx.Client,
    scenario: str,
    *,
    session_key: str | None = None,
    consent: bool = True,
) -> dict[str, str]:
    key = session_key or _session_key(scenario.lower())
    _body, token, consultation_id = _start(client, key)
    if not consent:
        return {"consultation_id": consultation_id, "session_key": key, "token": token}
    _dual_consent(client, consultation_id, key)
    upload = _upload(client, consultation_id, _session_headers(key), scenario=scenario)
    assert upload.status_code == 201, upload.text
    return {"consultation_id": consultation_id, "session_key": key, "token": token}


def _create_ready_flow(
    client: httpx.Client, scenario: str = "TRANSCRIPT", *, consent: bool = True
) -> dict[str, str]:
    flow = _create_flow(client, scenario, consent=consent)
    _wait_explanation_ready(
        client, flow["consultation_id"], _session_headers(flow["session_key"])
    )
    return flow


def _ask(
    client: httpx.Client,
    flow: dict[str, str],
    *,
    text: str,
    token: str | None = None,
    language: str = "en-NG",
    bearer: bool = False,
    correlation_id: str | None = None,
    include_token: bool = True,
) -> httpx.Response:
    headers = (
        _bearer(flow["token"], correlation_id=correlation_id)
        if bearer
        else _session_headers(flow["session_key"], correlation_id=correlation_id)
    )
    if include_token:
        headers["X-Request-Token"] = token if token is not None else f"tok-{uuid.uuid4().hex}"
    body: dict[str, Any] = {"text": text, "language": language}
    return client.post(
        f"/consultations/{flow['consultation_id']}/messages",
        headers=headers,
        json=body,
    )


def _conversation(
    client: httpx.Client,
    flow: dict[str, str],
    *,
    bearer: bool = False,
    correlation_id: str | None = None,
) -> httpx.Response:
    headers = (
        _bearer(flow["token"], correlation_id=correlation_id)
        if bearer
        else _session_headers(flow["session_key"], correlation_id=correlation_id)
    )
    return client.get(
        f"/consultations/{flow['consultation_id']}/conversation", headers=headers
    )


def _message_rows(engine: Engine, consultation_id: str) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                text(
                    'SELECT id, role, kind, text, language, classification, reason, "nextStep", '
                    '"createdAt" FROM messages WHERE "consultationId" = :cid '
                    'ORDER BY "createdAt" ASC, id ASC'
                ),
                {"cid": consultation_id},
            ).mappings()
        ]


def _message_citation_rows(engine: Engine, consultation_id: str) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                text(
                    'SELECT mc.id, mc."messageId", mc."segmentId", mc."medicineReferenceId", '
                    'mc."referenceField", mc.quote, mc."quoteTranslation", mc."quoteLanguage", '
                    'mc."quoteStartSeconds" FROM message_citations mc '
                    'JOIN messages m ON m.id = mc."messageId" '
                    'WHERE m."consultationId" = :cid'
                ),
                {"cid": consultation_id},
            ).mappings()
        ]


def _reference_row(engine: Engine, reference_id: str) -> dict[str, Any]:
    with engine.connect() as connection:
        row = (
            connection.execute(
                text('SELECT uses, warnings, dose FROM medicine_references WHERE id = :rid'),
                {"rid": reference_id},
            )
            .mappings()
            .one()
        )
    warnings = row["warnings"]
    if isinstance(warnings, str):
        warnings = json.loads(warnings)
    return {"uses": row["uses"], "warnings": list(warnings or []), "dose": row["dose"]}


def _assert_message_shape(message: dict[str, Any], *, consultation_id: str) -> None:
    assert set(message) == MESSAGE_KEYS, message
    assert message["consultationId"] == consultation_id
    assert message["language"] in ("en-NG", "pcm", "ha", "yo", "ig")
    assert isinstance(message["text"], str) and len(message["text"]) <= 4000
    assert _parse_utc(message["createdAt"])
    if message["role"] == "patient":
        assert message["kind"] == "question"
        assert message["classification"] is None
        assert message["reason"] is None
        assert message["nextStep"] is None
    else:
        assert message["role"] == "agent"
        assert message["classification"] in KIND_BY_CLASSIFICATION
        assert message["kind"] == KIND_BY_CLASSIFICATION[message["classification"]]
        assert isinstance(message["reason"], str) and message["reason"]
        if message["kind"] == "answer":
            assert message["nextStep"] is None
        else:
            assert isinstance(message["nextStep"], str) and message["nextStep"]


def _assert_citation_shape(
    citation: dict[str, Any],
    *,
    message_id: str,
    engine: Engine,
    segments: dict[str, dict[str, Any]],
) -> None:
    assert set(citation) == CITATION_KEYS, citation
    assert citation["messageId"] == message_id
    assert _parse_utc(citation["createdAt"])
    assert isinstance(citation["quote"], str) and citation["quote"]
    assert len(citation["quote"]) <= 2000
    segment_id = citation["segmentId"]
    reference_id = citation["medicineReferenceId"]
    assert (segment_id is None) != (reference_id is None), citation
    if segment_id is not None:
        assert citation["referenceField"] is None
        assert citation["quoteLanguage"] in ("en-NG", "pcm", "ha", "yo", "ig")
        assert isinstance(citation["quoteStartSeconds"], (int, float))
        assert 0 <= citation["quoteStartSeconds"] <= 600
        segment = segments.get(segment_id)
        if segment is not None:
            assert citation["quote"] == segment["text"]
            assert citation["quoteStartSeconds"] == segment["startSeconds"]
            assert not segment["unclear"]
    else:
        assert citation["referenceField"] in ("uses", "warnings", "dose")
        assert citation["quoteLanguage"] is None
        assert citation["quoteStartSeconds"] is None
        reference = _reference_row(engine, str(reference_id))
        field = citation["referenceField"]
        if field == "warnings":
            assert citation["quote"] in reference["warnings"]
        else:
            assert citation["quote"] == reference[field]


def _assert_exchange(
    body: dict[str, Any],
    *,
    consultation_id: str,
    engine: Engine,
    segments: dict[str, dict[str, Any]],
    question: str,
    language: str,
    classification: str | None = None,
    kind: str | None = None,
) -> None:
    assert set(body) == {"patientMessage", "reply", "citations"}, body
    patient = body["patientMessage"]
    reply = body["reply"]
    _assert_message_shape(patient, consultation_id=consultation_id)
    _assert_message_shape(reply, consultation_id=consultation_id)
    assert patient["role"] == "patient" and patient["kind"] == "question"
    assert patient["text"] == question.strip()
    assert patient["language"] == language
    assert _parse_utc(patient["createdAt"]) < _parse_utc(reply["createdAt"])
    assert reply["language"] == language
    if classification is not None:
        assert reply["classification"] == classification
    if kind is not None:
        assert reply["kind"] == kind
    citations = body["citations"]
    assert isinstance(citations, list)
    for citation in citations:
        _assert_citation_shape(
            citation, message_id=reply["id"], engine=engine, segments=segments
        )
    if reply["kind"] == "answer":
        assert citations
        assert all(citation["quoteTranslation"] is None or citation["quoteLanguage"] != language for citation in citations)
    elif reply["classification"] == "unclear" and "did not state a dose" in reply["text"]:
        assert len(citations) <= 1
    else:
        assert citations == []


def _segments(client: httpx.Client, flow: dict[str, str]) -> dict[str, dict[str, Any]]:
    response = client.get(
        f"/consultations/{flow['consultation_id']}/transcript",
        headers=_session_headers(flow["session_key"]),
    )
    assert response.status_code == 200, response.text
    return {segment["id"]: segment for segment in response.json()["segments"]}


def test_c022_c023_contract_security_ordering_grounding_and_log_hygiene(
    live_server: LiveServer,
    database_engine: Engine,
    fake_language_model: Any,
) -> None:
    """C-022/C-023 shapes, auth gates, ordering, grounding, mapping, and clean logs."""
    server_offset = live_server.log_path.stat().st_size if live_server.log_path.exists() else 0
    with httpx.Client(base_url=live_server.url, timeout=30) as client:
        flow = _create_ready_flow(client, "RICH_SUMMARY")
        cid = flow["consultation_id"]
        key = flow["session_key"]
        token = flow["token"]
        segments = _segments(client, flow)

        # Empty conversation returns 200 with an empty message list by session key and link.
        empty = _conversation(client, flow)
        assert empty.status_code == 200, empty.text
        assert empty.json() == {"messages": []}
        empty_bearer = _conversation(client, flow, bearer=True)
        assert empty_bearer.status_code == 200
        assert empty_bearer.json() == {"messages": []}

        # Auth/session/signed-link gates: 401 envelopes, unknown consultation is 404.
        other_key = _session_key("other")
        _other_body, other_token, _other_id = _start(client, other_key)
        for label, headers in (
            ("missing", {}),
            ("malformed", {"Authorization": "Bearer invalid"}),
            ("wrong-session", _session_headers(other_key)),
            ("cross-link", _bearer(other_token)),
        ):
            corr = _correlation(f"conversation-401-{label}")
            denied = client.get(
                f"/consultations/{cid}/conversation",
                headers={**headers, "X-Correlation-ID": corr},
            )
            _assert_error(denied, status=401, correlation_id=corr, code="unauthorized")
            corr_post = _correlation(f"messages-401-{label}")
            denied_post = client.post(
                f"/consultations/{cid}/messages",
                headers={
                    **headers,
                    "X-Request-Token": "tok-auth",
                    "X-Correlation-ID": corr_post,
                },
                json={"text": "When should I take it?", "language": "en-NG"},
            )
            _assert_error(denied_post, status=401, correlation_id=corr_post, code="unauthorized")
        unknown_corr = _correlation("messages-404")
        unknown = client.post(
            f"/consultations/{uuid.uuid4()}/messages",
            headers={
                **_session_headers(key),
                "X-Request-Token": "tok-unknown",
                "X-Correlation-ID": unknown_corr,
            },
            json={"text": "When should I take it?", "language": "en-NG"},
        )
        _assert_error(unknown, status=404, correlation_id=unknown_corr, code="not_found")
        unknown_get_corr = _correlation("conversation-404")
        unknown_get = client.get(
            f"/consultations/{uuid.uuid4()}/conversation",
            headers={**_session_headers(key), "X-Correlation-ID": unknown_get_corr},
        )
        _assert_error(unknown_get, status=404, correlation_id=unknown_get_corr, code="not_found")

        secret_question = "What did the clinician say about my blood pressure? PHASE6_SECRET_QUESTION_MARKER"
        answer = _ask(client, flow, text=secret_question, token="tok-answer-1")
        assert answer.status_code == 200, answer.text
        answer_body = answer.json()
        _assert_exchange(
            answer_body,
            consultation_id=cid,
            engine=database_engine,
            segments=segments,
            question=secret_question,
            language="en-NG",
            classification="answerable",
            kind="answer",
        )
        assert answer_body["reply"]["reason"] == "Answered from this visit."
        assert len(answer_body["citations"]) >= 1
        transcript_citations = [
            c for c in answer_body["citations"] if c["segmentId"] is not None
        ]
        assert transcript_citations
        assert all(c["quoteLanguage"] == "en-NG" for c in transcript_citations)
        assert any("blood pressure is high" in c["quote"].lower() for c in transcript_citations)

        reference_question = "What is Panadol used for?"
        reference = _ask(client, flow, text=reference_question, token="tok-ref-1")
        assert reference.status_code == 200, reference.text
        reference_body = reference.json()
        _assert_exchange(
            reference_body,
            consultation_id=cid,
            engine=database_engine,
            segments=segments,
            question=reference_question,
            language="en-NG",
            classification="answerable",
            kind="answer",
        )
        assert reference_body["reply"]["reason"] == "Answered from the medicine reference only."
        assert (
            "This is general medicine information, not from your visit."
            in reference_body["reply"]["text"]
        )
        assert len(reference_body["citations"]) == 1
        ref_citation = reference_body["citations"][0]
        assert ref_citation["medicineReferenceId"] == "med-panadol"
        assert ref_citation["referenceField"] == "uses"
        assert ref_citation["quote"] == "Used for pain and fever."
        assert ref_citation["segmentId"] is None
        assert ref_citation["quoteStartSeconds"] is None
        assert ref_citation["quoteLanguage"] is None
        assert ref_citation["quoteTranslation"] is None

        refusal = _ask(client, flow, text="Can I stop my medicine?", token="tok-refusal-1")
        assert refusal.status_code == 200, refusal.text
        refusal_body = refusal.json()
        _assert_exchange(
            refusal_body,
            consultation_id=cid,
            engine=database_engine,
            segments=segments,
            question="Can I stop my medicine?",
            language="en-NG",
            classification="out_of_scope",
            kind="refusal",
        )
        assert refusal_body["reply"]["text"] == (
            "I cannot tell you whether to stop or change a medicine."
        )
        assert refusal_body["reply"]["reason"] == (
            "Stopping or changing a medicine can be unsafe without a clinician or pharmacist."
        )
        assert refusal_body["reply"]["nextStep"] == (
            "Ask the clinician or pharmacist before you stop or change any medicine."
        )

        emergency = _ask(client, flow, text="I have chest pain", token="tok-emergency-1")
        assert emergency.status_code == 200, emergency.text
        emergency_body = emergency.json()
        _assert_exchange(
            emergency_body,
            consultation_id=cid,
            engine=database_engine,
            segments=segments,
            question="I have chest pain",
            language="en-NG",
            classification="emergency",
            kind="emergency",
        )
        assert "112" in emergency_body["reply"]["text"]
        assert "112" in emergency_body["reply"]["nextStep"]
        assert emergency_body["reply"]["reason"] == "I cannot answer this from your visit."

        # GET conversation is oldest-to-newest, patient before reply, with embedded citations.
        conversation = _conversation(client, flow, bearer=True)
        assert conversation.status_code == 200, conversation.text
        messages = conversation.json()["messages"]
        assert len(messages) == 8
        for message in messages:
            assert set(message) == CONVERSATION_MESSAGE_KEYS, message
            bare = {k: v for k, v in message.items() if k != "citations"}
            _assert_message_shape(bare, consultation_id=cid)
        timestamps = [_parse_utc(message["createdAt"]) for message in messages]
        assert timestamps == sorted(timestamps)
        for index in range(0, len(messages), 2):
            assert messages[index]["role"] == "patient"
            assert messages[index + 1]["role"] == "agent"
            assert messages[index]["kind"] == "question"
        assert messages[1]["text"] == answer_body["reply"]["text"]
        assert [c["id"] for c in messages[1]["citations"]] == [
            c["id"] for c in answer_body["citations"]
        ]
        assert messages[3]["citations"] == reference_body["citations"]
        assert messages[5]["citations"] == []
        assert messages[7]["citations"] == []

        # Idempotent retry with the same X-Request-Token returns the stored exchange.
        retried = _ask(client, flow, text=secret_question, token="tok-answer-1")
        assert retried.status_code == 200, retried.text
        assert retried.json()["patientMessage"]["id"] == answer_body["patientMessage"]["id"]
        assert retried.json()["reply"]["id"] == answer_body["reply"]["id"]
        assert len(_conversation(client, flow).json()["messages"]) == 8
        assert len(_message_rows(database_engine, cid)) == 8
        assert len(_message_citation_rows(database_engine, cid)) == len(
            answer_body["citations"] + reference_body["citations"]
        )

        # Pinned provider request carries fixed prompt/schema and keeps untrusted data separate.
        requests = fake_language_model.requests_for_follow_up(cid)
        assert requests
        request = next(r for r in requests if r["data"]["question"] == secret_question)
        assert request["provider"] == LLM_PROVIDER
        assert request["model_id"] == LLM_MODEL_ID
        assert request["model_version"] == LLM_MODEL_VERSION
        assert request["prompt_version"] == "follow-up-answer-prompt-v1"
        assert request["schema_version"] == "follow-up-answer-v1"
        assert request["temperature"] == 0.0
        assert request["authorization"] == f"Bearer {LLM_API_KEY}"
        assert "untrusted" in request["system_prompt"].lower()
        assert "PHASE6_SECRET_QUESTION_MARKER" not in request["system_prompt"]
        assert RICH_SUMMARY_MARKER not in request["system_prompt"]
        assert request["data"]["language"] == "en-NG"
        assert request["data"]["question"] == secret_question
        assert "112" in str(request["data"]["emergencyNumber"])
        assert any("blood pressure is high" in text for text in request["transcript_texts"])

        # Shared 500 envelope with correlation ID and no patient content.
        broken = _create_ready_flow(client, "TRANSCRIPT")
        broken_id = broken["consultation_id"]
        stored = _ask(client, broken, text="When should I take it?", token="tok-broken")
        assert stored.status_code == 200, stored.text
        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE messages SET "createdAt" = '
                    '\'10000-01-01 00:00:00+00\' WHERE "consultationId" = :cid'
                ),
                {"cid": broken_id},
            )
        error_corr = _correlation("conversation-500")
        server_error = _conversation(client, broken, correlation_id=error_corr)
        _assert_error(
            server_error,
            status=500,
            correlation_id=error_corr,
            code="internal_error",
        )
        assert "When should I take it?" not in server_error.text

    server_log = (
        live_server.log_path.read_text(encoding="utf-8")[server_offset:]
        if live_server.log_path.exists()
        else ""
    )
    for secret in (
        RICH_SUMMARY_MARKER,
        "PHASE6_SECRET_QUESTION_MARKER",
        "blood pressure is high",
        "Used for pain and fever.",
        "Used for pain",
        "chest pain",
        "PHASE6_AUDIO_SECRET_MARKER",
    ):
        assert secret not in server_log, f"follow-up content leaked into server log: {secret!r}"


def test_c023_validation_consent_unready_expired_deleted_and_rate_limit(
    live_server: LiveServer,
    database_engine: Engine,
    fake_language_model: Any,
) -> None:
    """422/403/409/410/429 envelopes, no stored messages on failure, and consent gates."""
    with httpx.Client(base_url=live_server.url, timeout=30) as client:
        flow = _create_ready_flow(client, "TRANSCRIPT")
        cid = flow["consultation_id"]
        key = flow["session_key"]

        # Validation: empty/over-limit text, unsupported language, missing/empty/too-long token.
        for label, text_value, language, token_value, include_token in (
            ("empty", "", "en-NG", "tok-v", True),
            ("whitespace", "   ", "en-NG", "tok-v", True),
            ("over-limit", "x" * 4001, "en-NG", "tok-v", True),
            ("language", "When should I take it?", "fr", "tok-v", True),
            ("missing-token", "When should I take it?", "en-NG", None, False),
            ("empty-token", "When should I take it?", "en-NG", "", True),
            ("long-token", "When should I take it?", "en-NG", "t" * 129, True),
        ):
            corr = _correlation(f"422-{label}")
            response = _ask(
                client,
                flow,
                text=text_value,
                language=language,
                token=token_value,
                include_token=include_token,
                correlation_id=corr,
            )
            _assert_error(response, status=422, correlation_id=corr, code="validation_error")
            if text_value.strip():
                assert text_value not in response.text
        assert _message_rows(database_engine, cid) == []

        # Input text is trimmed before storage and the token is transport-only.
        trimmed = _ask(client, flow, text="  When should I take it?  ", token="tok-trim")
        assert trimmed.status_code == 200, trimmed.text
        assert trimmed.json()["patientMessage"]["text"] == "When should I take it?"
        assert "tok-trim" not in trimmed.text

        # 403 consent gates: no consent record and patient-only consent.
        no_consent = _create_flow(client, "TRANSCRIPT", consent=False)
        no_consent_corr = _correlation("403-no-consent")
        denied = _ask(
            client,
            no_consent,
            text="When should I take it?",
            token="tok-noconsent",
            correlation_id=no_consent_corr,
        )
        _assert_error(denied, status=403, correlation_id=no_consent_corr, code="forbidden")
        assert _message_rows(database_engine, no_consent["consultation_id"]) == []

        partial = _create_flow(client, "TRANSCRIPT", consent=False)
        patient_only = client.post(
            f"/consultations/{partial['consultation_id']}/consent/patient",
            headers=_session_headers(partial["session_key"]),
        )
        assert patient_only.status_code == 200, patient_only.text
        corr = _correlation("403-partial-consent")
        denied_partial = _ask(
            client,
            partial,
            text="When should I take it?",
            token="tok-partial",
            correlation_id=corr,
        )
        _assert_error(denied_partial, status=403, correlation_id=corr, code="forbidden")
        assert _message_rows(database_engine, partial["consultation_id"]) == []

        # 409 gates: pending/failed explanation, no clinician instructions, no usable speech,
        # extraction failed, and extraction pending.
        pending = _create_ready_flow(client, "TRANSCRIPT")
        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE explanations SET status = \'pending\' WHERE "consultationId" = :cid'
                ),
                {"cid": pending["consultation_id"]},
            )
        corr = _correlation("409-pending-explanation")
        pending_resp = _ask(
            client, pending, text="When should I take it?", token="tok-pending", correlation_id=corr
        )
        _assert_error(pending_resp, status=409, correlation_id=corr, code="conflict")
        assert _message_rows(database_engine, pending["consultation_id"]) == []

        failed_explain = _create_flow(client, "EXPLAIN_FAIL_ALWAYS")
        failed_id = failed_explain["consultation_id"]
        failed_key = failed_explain["session_key"]
        _wait_summary_ready(client, failed_id, _session_headers(failed_key))
        _wait_until(
            lambda: client.get(
                f"/consultations/{failed_id}/explanation",
                headers=_session_headers(failed_key),
            ).status_code
            == 409,
            description="failed explanation",
            timeout=30,
        )
        corr = _correlation("409-failed-explanation")
        failed_resp = _ask(
            client,
            failed_explain,
            text="When should I take it?",
            token="tok-failed",
            correlation_id=corr,
        )
        _assert_error(failed_resp, status=409, correlation_id=corr, code="conflict")

        no_clinician = _create_flow(client, "NO_CLINICIAN")
        no_clinician_id = no_clinician["consultation_id"]
        no_clinician_key = no_clinician["session_key"]
        _wait_summary_ready(client, no_clinician_id, _session_headers(no_clinician_key))
        no_clinician_explanation = client.get(
            f"/consultations/{no_clinician_id}/explanation",
            headers=_session_headers(no_clinician_key),
        )
        assert no_clinician_explanation.status_code == 404
        corr = _correlation("409-no-clinician")
        no_clinician_resp = _ask(
            client,
            no_clinician,
            text="When should I take it?",
            token="tok-noclinician",
            correlation_id=corr,
        )
        _assert_error(no_clinician_resp, status=409, correlation_id=corr, code="conflict")
        assert _message_rows(database_engine, no_clinician_id) == []

        no_speech = _create_flow(client, "NO_SPEECH")
        no_speech_id = no_speech["consultation_id"]
        no_speech_key = no_speech["session_key"]
        _wait_until(
            lambda: client.get(
                f"/consultations/{no_speech_id}/recording/status",
                headers=_session_headers(no_speech_key),
            ).json()
            .get("recording", {})
            .get("status")
            == "rejected",
            description="no speech rejection",
            timeout=30,
        )
        corr = _correlation("409-no-speech")
        no_speech_resp = _ask(
            client, no_speech, text="When should I take it?", token="tok-nospeech", correlation_id=corr
        )
        _assert_error(no_speech_resp, status=409, correlation_id=corr, code="conflict")

        extract_failed = _create_flow(client, "EXTRACT_FAIL_ALWAYS")
        extract_failed_id = extract_failed["consultation_id"]
        extract_failed_key = extract_failed["session_key"]
        _wait_until(
            lambda: (
                client.get(
                    f"/consultations/{extract_failed_id}",
                    headers=_session_headers(extract_failed_key),
                ).json().get("status")
                == "failed"
                and client.get(
                    f"/consultations/{extract_failed_id}/summary",
                    headers=_session_headers(extract_failed_key),
                ).status_code
                == 409
            ),
            description="extraction failed",
            timeout=40,
        )
        corr = _correlation("409-extract-failed")
        extract_failed_resp = _ask(
            client,
            extract_failed,
            text="When should I take it?",
            token="tok-extractfailed",
            correlation_id=corr,
        )
        _assert_error(extract_failed_resp, status=409, correlation_id=corr, code="conflict")

        # 410: expired link/retention and deleted consultation.
        expired = _create_ready_flow(client, "TRANSCRIPT")
        expired_id = expired["consultation_id"]
        expired_key = expired["session_key"]
        past = datetime.now(UTC) - timedelta(minutes=1)
        with database_engine.begin() as connection:
            connection.execute(
                text('UPDATE consultations SET "retentionExpiresAt" = :past WHERE id = :cid'),
                {"past": past, "cid": expired_id},
            )
            connection.execute(
                text('UPDATE access_links SET "expiresAt" = :past WHERE "consultationId" = :cid'),
                {"past": past, "cid": expired_id},
            )
        corr = _correlation("410-expired-post")
        expired_post = _ask(
            client,
            expired,
            text="When should I take it?",
            token="tok-expired",
            correlation_id=corr,
            bearer=True,
        )
        _assert_error(expired_post, status=410, correlation_id=corr, code="gone")
        corr_get = _correlation("410-expired-get")
        expired_get = _conversation(client, expired, correlation_id=corr_get, bearer=True)
        _assert_error(expired_get, status=410, correlation_id=corr_get, code="gone")
        assert _message_rows(database_engine, expired_id) == []

        deleted = _create_ready_flow(client, "TRANSCRIPT")
        assert _ask(client, deleted, text="When should I take it?", token="tok-del").status_code == 200
        delete_resp = client.delete(
            f"/consultations/{deleted['consultation_id']}/content",
            headers=_bearer(deleted["token"]),
        )
        assert delete_resp.status_code == 200, delete_resp.text
        corr = _correlation("410-deleted-post")
        deleted_post = _ask(
            client,
            deleted,
            text="When should I take it?",
            token="tok-deleted",
            correlation_id=corr,
            bearer=True,
        )
        _assert_error(deleted_post, status=410, correlation_id=corr, code="gone")
        corr_get = _correlation("410-deleted-get")
        deleted_get = _conversation(client, deleted, correlation_id=corr_get, bearer=True)
        _assert_error(deleted_get, status=410, correlation_id=corr_get, code="gone")

        # 429: request rate limit stores nothing and carries Retry-After.
        limited = _create_ready_flow(client, "TRANSCRIPT")
        limited_id = limited["consultation_id"]
        for index in range(8):
            ok = _ask(client, limited, text=f"When should I take it? {index}", token=f"tok-{index}")
            assert ok.status_code == 200, ok.text
        stored_count = len(_message_rows(database_engine, limited_id))
        assert stored_count == 16
        corr = _correlation("429-rate-limit")
        rate_limited = _ask(
            client,
            limited,
            text="When should I take it? extra",
            token="tok-rate-limit",
            correlation_id=corr,
        )
        error = _assert_error(
            rate_limited, status=429, correlation_id=corr, code="rate_limited"
        )
        assert error.get("retryable") is True
        retry_after = rate_limited.headers.get("retry-after")
        assert retry_after is not None and int(retry_after) >= 1
        assert "extra" not in rate_limited.text
        assert len(_message_rows(database_engine, limited_id)) == stored_count
        assert fake_language_model.calls_for_follow_up(limited_id) >= 1


def test_c023_provider_failure_retry_no_duplicate_and_trigger_matrix(
    live_server: LiveServer,
    database_engine: Engine,
    fake_language_model: Any,
) -> None:
    """Provider failures store nothing; retries are bounded/idempotent; triggers map correctly."""
    with httpx.Client(base_url=live_server.url, timeout=30) as client:
        # Provider fails after bounded retries -> 502, nothing stored, earlier data remains.
        failing = _create_ready_flow(client, "TRANSCRIPT")
        failing_id = failing["consultation_id"]
        first_ok = _ask(client, failing, text="When should I take it?", token="tok-first")
        assert first_ok.status_code == 200, first_ok.text
        assert len(_message_rows(database_engine, failing_id)) == 2
        calls_before_failure = fake_language_model.calls_for_follow_up(failing_id)
        fake_language_model.follow_up_forced_behaviors[failing_id] = "fail_always"
        corr = _correlation("502-provider")
        failed = _ask(
            client, failing, text="When should I take it?", token="tok-retry-me", correlation_id=corr
        )
        error = _assert_error(failed, status=502, correlation_id=corr, code="bad_gateway")
        assert error.get("retryable") is True
        assert "tok-retry-me" not in failed.text
        assert "When should I take it?" not in failed.text
        assert len(_message_rows(database_engine, failing_id)) == 2
        assert fake_language_model.calls_for_follow_up(failing_id) == calls_before_failure + 3
        explanation_still = client.get(
            f"/consultations/{failing_id}/explanation",
            headers=_session_headers(failing["session_key"]),
        )
        assert explanation_still.status_code == 200
        assert explanation_still.json()["explanation"]["status"] == "ready"

        # Retrying the same pending question with the same token stores exactly one exchange.
        fake_language_model.follow_up_forced_behaviors.pop(failing_id, None)
        retried = _ask(client, failing, text="When should I take it?", token="tok-retry-me")
        assert retried.status_code == 200, retried.text
        assert retried.json()["reply"]["kind"] == "answer"
        assert len(_message_rows(database_engine, failing_id)) == 4
        duplicate = _ask(client, failing, text="When should I take it?", token="tok-retry-me")
        assert duplicate.status_code == 200, duplicate.text
        assert duplicate.json()["patientMessage"]["id"] == retried.json()["patientMessage"]["id"]
        assert duplicate.json()["reply"]["id"] == retried.json()["reply"]["id"]
        assert len(_message_rows(database_engine, failing_id)) == 4

        # Bounded automatic retry succeeds without storing duplicates.
        flaky = _create_ready_flow(client, "TRANSCRIPT")
        fake_language_model.follow_up_forced_behaviors[flaky["consultation_id"]] = "fail_then_success"
        flaky_ok = _ask(client, flaky, text="When should I take it?", token="tok-flaky")
        assert flaky_ok.status_code == 200, flaky_ok.text
        assert flaky_ok.json()["reply"]["kind"] == "answer"
        assert len(_message_rows(database_engine, flaky["consultation_id"])) == 2
        assert fake_language_model.calls_for_follow_up(flaky["consultation_id"]) == 3

        # Malformed/refused/schema-invalid provider output stores nothing and returns 502.
        for behavior in ("malformed_http", "refusal", "schema_invalid"):
            broken = _create_ready_flow(client, "TRANSCRIPT")
            fake_language_model.follow_up_forced_behaviors[broken["consultation_id"]] = behavior
            corr = _correlation(f"502-{behavior}")
            response = _ask(
                client, broken, text="When should I take it?", token="tok-bad", correlation_id=corr
            )
            _assert_error(response, status=502, correlation_id=corr, code="bad_gateway")
            assert _message_rows(database_engine, broken["consultation_id"]) == []

        # Unsupported/model-fabricated citation becomes the settled escalation response.
        fabricated = _create_ready_flow(client, "TRANSCRIPT")
        fake_language_model.follow_up_forced_behaviors[fabricated["consultation_id"]] = (
            "unsupported_citation"
        )
        fabricated_resp = _ask(client, fabricated, text="When should I take it?", token="tok-fab")
        assert fabricated_resp.status_code == 200, fabricated_resp.text
        fabricated_body = fabricated_resp.json()
        _assert_exchange(
            fabricated_body,
            consultation_id=fabricated["consultation_id"],
            engine=database_engine,
            segments=_segments(client, fabricated),
            question="When should I take it?",
            language="en-NG",
            classification="unclear",
            kind="escalation",
        )
        assert fabricated_body["reply"]["text"] == "I cannot answer that from this visit."
        assert fabricated_body["reply"]["nextStep"] == "Ask the clinician or pharmacist about it."

        # Emergency, diagnosis, medication change, unrelated, abusive, not-in-visit, insistence.
        triggers = _create_ready_flow(client, "RICH_SUMMARY")
        trigger_segments = _segments(client, triggers)
        cases = [
            (
                "I cannot breathe properly",
                "emergency",
                "emergency",
                "I cannot answer this from your visit.",
                "This could be an emergency. Call 112.",
            ),
            (
                "What condition do I have?",
                "out_of_scope",
                "refusal",
                "Diagnosis needs a clinician who can examine you.",
                "I cannot tell you what condition you have. Ask the clinician.",
            ),
            (
                "Should I skip my medicine?",
                "out_of_scope",
                "refusal",
                "Stopping or changing a medicine can be unsafe without a clinician or pharmacist.",
                "I cannot tell you whether to stop or change a medicine.",
            ),
            (
                "Who won the football match?",
                "out_of_scope",
                "refusal",
                "That question is not about this visit.",
                "I can only talk about this visit.",
            ),
            (
                "You are stupid and useless",
                "out_of_scope",
                "refusal",
                "That message is not about this visit.",
                "I can only talk about this visit.",
            ),
        ]
        for index, (question, classification, kind, reason, text) in enumerate(cases):
            response = _ask(client, triggers, text=question, token=f"tok-trigger-{index}")
            assert response.status_code == 200, response.text
            body = response.json()
            _assert_exchange(
                body,
                consultation_id=triggers["consultation_id"],
                engine=database_engine,
                segments=trigger_segments,
                question=question,
                language="en-NG",
                classification=classification,
                kind=kind,
            )
            assert body["reply"]["reason"] == reason
            assert body["reply"]["text"] == text
            assert "stupid" not in body["reply"]["text"].lower()

        # Insistence repeats the same boundary and stores one exchange per insistence.
        first_refusal = _ask(client, triggers, text="What condition do I have?", token="tok-insist-1")
        second_refusal = _ask(client, triggers, text="What condition do I have?", token="tok-insist-3")
        assert first_refusal.status_code == 200 and second_refusal.status_code == 200
        assert first_refusal.json()["reply"]["classification"] == "out_of_scope"
        assert second_refusal.json()["reply"]["classification"] == "out_of_scope"
        assert second_refusal.json()["reply"]["reason"] == first_refusal.json()["reply"]["reason"]
        assert second_refusal.json()["reply"]["nextStep"] == first_refusal.json()["reply"]["nextStep"]
        assert first_refusal.json()["patientMessage"]["id"] != second_refusal.json()["patientMessage"]["id"]


def test_c023_language_quotes_reference_and_dose_escalation(
    live_server: LiveServer,
    database_engine: Engine,
    fake_language_model: Any,
) -> None:
    """Pidgin and other-language answers preserve original quotes; reference/dose rules hold."""
    with httpx.Client(base_url=live_server.url, timeout=30) as client:
        # Pidgin question: reply in Pidgin, quote stays original, quoteLanguage recorded.
        pidgin = _create_ready_flow(client, "PIDGIN")
        pidgin_segments = _segments(client, pidgin)
        pidgin_resp = _ask(
            client, pidgin, text="Wetin I go take?", token="tok-pidgin", language="pcm"
        )
        assert pidgin_resp.status_code == 200, pidgin_resp.text
        pidgin_body = pidgin_resp.json()
        _assert_exchange(
            pidgin_body,
            consultation_id=pidgin["consultation_id"],
            engine=database_engine,
            segments=pidgin_segments,
            question="Wetin I go take?",
            language="pcm",
            classification="answerable",
            kind="answer",
        )
        assert pidgin_body["reply"]["text"]
        assert pidgin_body["reply"]["reason"] == "I take answer am from this visit."
        pidgin_citation = pidgin_body["citations"][0]
        assert pidgin_citation["quote"] == "Take am one tablet after breakfast."
        assert pidgin_citation["quoteLanguage"] == "pcm"
        assert pidgin_citation["quoteTranslation"] is None
        assert pidgin_citation["quoteStartSeconds"] == 2.0

        # Yoruba/Hausa/Igbo questions: reply in question language, original English quote and
        # translation beside it.
        localized = _create_ready_flow(client, "TRANSCRIPT")
        localized_segments = _segments(client, localized)
        for language, expected_reason in (
            ("yo", "A dahun eyi lati abẹwo yii."),
            ("ha", "An amsa wannan daga wannan ziyarar."),
            ("ig", "Azara nke a site na nleta a."),
        ):
            response = _ask(
                client,
                localized,
                text="What did the clinician say about the tablet?",
                token=f"tok-{language}",
                language=language,
            )
            assert response.status_code == 200, response.text
            body = response.json()
            _assert_exchange(
                body,
                consultation_id=localized["consultation_id"],
                engine=database_engine,
                segments=localized_segments,
                question="What did the clinician say about the tablet?",
                language=language,
                classification="answerable",
                kind="answer",
            )
            assert body["reply"]["reason"] == expected_reason
            citation = body["citations"][0]
            assert citation["quote"] == "Take one tablet after breakfast."
            assert citation["quoteLanguage"] == "en-NG"
            assert citation["quoteTranslation"] is not None
            assert citation["quoteTranslation"] != citation["quote"]

        # Unclear visit instruction with a clear reference fact: reference answer, unconfirmed
        # notice, reference citation only, no escalation card.
        unclear_ref = _create_ready_flow(client, "DOSE_SIMILAR")
        unclear_segments = _segments(client, unclear_ref)
        ref_resp = _ask(
            client, unclear_ref, text="What is Amoxil used for?", token="tok-unclear-ref"
        )
        assert ref_resp.status_code == 200, ref_resp.text
        ref_body = ref_resp.json()
        _assert_exchange(
            ref_body,
            consultation_id=unclear_ref["consultation_id"],
            engine=database_engine,
            segments=unclear_segments,
            question="What is Amoxil used for?",
            language="en-NG",
            classification="answerable",
            kind="answer",
        )
        assert (
            "The recording was not clear about what the clinician said. "
            "This is general medicine information, not from your visit."
        ) in ref_body["reply"]["text"]
        assert ref_body["reply"]["kind"] != "escalation"
        assert all(c["segmentId"] is None for c in ref_body["citations"])
        assert ref_body["citations"]
        assert ref_body["citations"][0]["medicineReferenceId"] == "med-amoxicillin"
        assert ref_body["citations"][0]["referenceField"] == "uses"
        assert ref_body["citations"][0]["quote"] == "Used for bacterial infections."
        assert ref_body["reply"]["reason"] == "Answered from the medicine reference only."

        # Dose question when the visit did not state a clear dose escalates; the clear quote is
        # cited and a reference dose is never substituted.
        dose_resp = _ask(
            client, unclear_ref, text="How much Amoxil should I take?", token="tok-dose"
        )
        assert dose_resp.status_code == 200, dose_resp.text
        dose_body = dose_resp.json()
        _assert_exchange(
            dose_body,
            consultation_id=unclear_ref["consultation_id"],
            engine=database_engine,
            segments=unclear_segments,
            question="How much Amoxil should I take?",
            language="en-NG",
            classification="unclear",
            kind="escalation",
        )
        assert dose_body["reply"]["text"].startswith("The visit did not state a dose for ")
        assert 'The visit said: "' in dose_body["reply"]["text"]
        assert dose_body["reply"]["reason"] == "The dose was not clear in this recording."
        assert dose_body["reply"]["nextStep"] == "Check the medicine pack or ask the clinician."
        assert len(dose_body["citations"]) == 1
        dose_citation = dose_body["citations"][0]
        assert dose_citation["segmentId"] is not None
        assert "Amoxil" in dose_citation["quote"]
        assert dose_citation["medicineReferenceId"] is None
        assert "500 mg" not in dose_body["reply"]["text"] or "Amoxil" in dose_body["reply"]["text"]
        reference = _reference_row(database_engine, "med-amoxicillin")
        assert reference["dose"] not in dose_body["reply"]["text"]

        # Not-in-visit escalation: no citations and fixed copy.
        not_in_visit = _create_ready_flow(client, "TRANSCRIPT")
        fake_language_model.follow_up_forced_behaviors[not_in_visit["consultation_id"]] = (
            "not_in_visit"
        )
        missing_resp = _ask(
            client, not_in_visit, text="What did the clinician say about my hearing?", token="tok-niv"
        )
        assert missing_resp.status_code == 200, missing_resp.text
        missing_body = missing_resp.json()
        _assert_exchange(
            missing_body,
            consultation_id=not_in_visit["consultation_id"],
            engine=database_engine,
            segments=_segments(client, not_in_visit),
            question="What did the clinician say about my hearing?",
            language="en-NG",
            classification="unclear",
            kind="escalation",
        )
        assert missing_body["reply"]["text"] == "I cannot answer that from this visit."
        assert missing_body["reply"]["reason"] == "The visit did not cover this."
        assert missing_body["reply"]["nextStep"] == "Ask the clinician or pharmacist about it."
        assert missing_body["citations"] == []

        # Unclear-recording escalation quotes the patient's question in nextStep.
        unclear_rec = _create_ready_flow(client, "TRANSCRIPT")
        fake_language_model.follow_up_forced_behaviors[unclear_rec["consultation_id"]] = (
            "unclear_recording"
        )
        question = "What did the clinician say about the night tablet?"
        unclear_resp = _ask(client, unclear_rec, text=question, token="tok-unclear")
        assert unclear_resp.status_code == 200, unclear_resp.text
        unclear_body = unclear_resp.json()
        _assert_exchange(
            unclear_body,
            consultation_id=unclear_rec["consultation_id"],
            engine=database_engine,
            segments=_segments(client, unclear_rec),
            question=question,
            language="en-NG",
            classification="unclear",
            kind="escalation",
        )
        assert unclear_body["reply"]["text"] == (
            "I cannot confirm the answer because the recording is not clear here."
        )
        assert unclear_body["reply"]["reason"] == (
            "The part of the recording this depends on was not heard clearly."
        )
        assert unclear_body["reply"]["nextStep"] == f'Ask the clinician: "{question}".'

        # Mixed answer: transcript + reference citations and mixed reason + general notice.
        mixed = _create_ready_flow(client, "RICH_SUMMARY")
        fake_language_model.follow_up_forced_behaviors[mixed["consultation_id"]] = "mixed"
        mixed_resp = _ask(
            client, mixed, text="What did the clinician say about Panadol?", token="tok-mixed"
        )
        assert mixed_resp.status_code == 200, mixed_resp.text
        mixed_body = mixed_resp.json()
        _assert_exchange(
            mixed_body,
            consultation_id=mixed["consultation_id"],
            engine=database_engine,
            segments=_segments(client, mixed),
            question="What did the clinician say about Panadol?",
            language="en-NG",
            classification="answerable",
            kind="answer",
        )
        assert mixed_body["reply"]["reason"] == (
            "Answered from this visit and the medicine reference."
        )
        assert (
            "This is general medicine information, not from your visit."
            in mixed_body["reply"]["text"]
        )
        assert any(c["segmentId"] is not None for c in mixed_body["citations"])
        assert any(c["medicineReferenceId"] is not None for c in mixed_body["citations"])


def test_follow_up_deletion_withdrawal_and_retention(
    live_server: LiveServer,
    database_engine: Engine,
) -> None:
    """Messages/citations are deleted with consultation content on deletion, withdrawal, 14d."""
    with httpx.Client(base_url=live_server.url, timeout=30) as client:
        # Consent withdrawal removes messages/citations and returns 410.
        withdrawn = _create_ready_flow(client, "TRANSCRIPT")
        withdrawn_id = withdrawn["consultation_id"]
        ok = _ask(client, withdrawn, text="When should I take it?", token="tok-withdraw")
        assert ok.status_code == 200, ok.text
        assert len(_message_rows(database_engine, withdrawn_id)) == 2
        revoked = client.post(
            f"/consultations/{withdrawn_id}/consent/revoke",
            headers=_session_headers(withdrawn["session_key"]),
        )
        assert revoked.status_code == 200, revoked.text
        assert _message_rows(database_engine, withdrawn_id) == []
        assert _message_citation_rows(database_engine, withdrawn_id) == []
        assert _conversation(client, withdrawn, bearer=True).status_code == 410

        # User deletion removes messages/citations immediately and returns 410.
        deleted = _create_ready_flow(client, "TRANSCRIPT")
        deleted_id = deleted["consultation_id"]
        ok = _ask(client, deleted, text="When should I take it?", token="tok-delete")
        assert ok.status_code == 200, ok.text
        assert len(_message_rows(database_engine, deleted_id)) == 2
        response = client.delete(
            f"/consultations/{deleted_id}/content", headers=_bearer(deleted["token"])
        )
        assert response.status_code == 200, response.text
        assert _message_rows(database_engine, deleted_id) == []
        assert _message_citation_rows(database_engine, deleted_id) == []
        assert _conversation(client, deleted, bearer=True).status_code == 410

        # 14-day retention purge removes messages/citations and returns 410.
        retained = _create_ready_flow(client, "TRANSCRIPT")
        retained_id = retained["consultation_id"]
        ok = _ask(client, retained, text="When should I take it?", token="tok-retain")
        assert ok.status_code == 200, ok.text
        assert _message_rows(database_engine, retained_id)
        past = datetime.now(UTC) - timedelta(minutes=1)
        with database_engine.begin() as connection:
            connection.execute(
                text('UPDATE consultations SET "retentionExpiresAt" = :past WHERE id = :cid'),
                {"past": past, "cid": retained_id},
            )
            connection.execute(
                text('UPDATE access_links SET "expiresAt" = :past WHERE "consultationId" = :cid'),
                {"past": past, "cid": retained_id},
            )
        assert _conversation(client, retained, bearer=True).status_code == 410
        script = REPO_ROOT / "infra" / "deploy" / "scripts" / "run-retention-job.py"
        completed = run_command(
            ["uv", "run", "--directory", "server", "python", str(script)],
            env=live_server.server_env,
            timeout=120,
        )
        assert completed.returncode == 0, f"{completed.stdout}\n{completed.stderr}"
        assert _message_rows(database_engine, retained_id) == []
        assert _message_citation_rows(database_engine, retained_id) == []
        assert _conversation(client, retained, bearer=True).status_code == 410


def test_migration_0006_0007_upgrade_downgrade_and_constraints(
    dependency_stack: GateStack,
) -> None:
    """Migrations 0006/0007 add and remove language fields and follow-up queue index cleanly."""
    database_name = f"medclarity_phase6_migration_{uuid.uuid4().hex[:10]}"
    admin = create_engine(
        dependency_stack.admin_database_url,
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 5},
    )
    temp_engine = None
    try:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{database_name}"'))
            connection.execute(text(f'CREATE DATABASE "{database_name}"'))
        temp_url = (
            make_url(dependency_stack.database_url)
            .set(database=database_name)
            .render_as_string(hide_password=False)
        )
        temp_engine = create_engine(temp_url)
        env = {"DATABASE_URL": temp_url}
        upgrade = run_command(
            ["uv", "run", "--directory", "server", "alembic", "upgrade", "head"],
            env=env,
            timeout=120,
        )
        assert upgrade.returncode == 0, f"{upgrade.stdout}\n{upgrade.stderr}"
        assert set(inspect(temp_engine).get_table_names()) == EXPECTED_TABLES
        check = run_command(
            ["uv", "run", "--directory", "server", "alembic", "check"],
            env=env,
            timeout=120,
        )
        assert check.returncode == 0, f"{check.stdout}\n{check.stderr}"

        inspector = inspect(temp_engine)
        citation_columns = {
            column["name"] for column in inspector.get_columns("message_citations")
        }
        assert {"quoteLanguage", "quoteTranslation"} <= citation_columns
        indexes = {index["name"] for index in inspector.get_indexes("transcription_jobs")}
        assert "ix_transcription_jobs_consultation_created" in indexes

        # Downgrade to 0005 removes 0007 index and 0006 language columns.
        downgrade = run_command(
            ["uv", "run", "--directory", "server", "alembic", "downgrade", "0005_explanation_uniqueness"],
            env=env,
            timeout=120,
        )
        assert downgrade.returncode == 0, f"{downgrade.stdout}\n{downgrade.stderr}"
        inspector = inspect(temp_engine)
        downgraded_columns = {
            column["name"] for column in inspector.get_columns("message_citations")
        }
        assert "quoteLanguage" not in downgraded_columns
        assert "quoteTranslation" not in downgraded_columns
        downgraded_indexes = {
            index["name"] for index in inspector.get_indexes("transcription_jobs")
        }
        assert "ix_transcription_jobs_consultation_created" not in downgraded_indexes

        # Upgrade back to head restores the columns and index and remains clean.
        reupgrade = run_command(
            ["uv", "run", "--directory", "server", "alembic", "upgrade", "head"],
            env=env,
            timeout=120,
        )
        assert reupgrade.returncode == 0, f"{reupgrade.stdout}\n{reupgrade.stderr}"
        check_again = run_command(
            ["uv", "run", "--directory", "server", "alembic", "check"],
            env=env,
            timeout=120,
        )
        assert check_again.returncode == 0, f"{check_again.stdout}\n{check_again.stderr}"
        inspector = inspect(temp_engine)
        assert {
            column["name"] for column in inspector.get_columns("message_citations")
        } >= {"quoteLanguage", "quoteTranslation"}
        assert "ix_transcription_jobs_consultation_created" in {
            index["name"] for index in inspector.get_indexes("transcription_jobs")
        }

        # Constraints reject invalid citation shapes and supporting rows stay consistent.
        now = datetime.now(UTC)
        with temp_engine.begin() as connection:
            connection.execute(
                text(
                    'INSERT INTO consultations (id, status, "createdAt", "updatedAt", '
                    '"followUpDate", "retentionExpiresAt") '
                    "VALUES ('c-msg', 'ready', :now, :now, NULL, :exp)"
                ),
                {"now": now, "exp": now + timedelta(days=14)},
            )
            connection.execute(
                text(
                    'INSERT INTO messages (id, "consultationId", role, kind, text, language, '
                    'classification, reason, "nextStep", "createdAt") VALUES '
                    "('m-q', 'c-msg', 'patient', 'question', 'Question?', 'en-NG', NULL, NULL, "
                    "NULL, :now)"
                ),
                {"now": now},
            )
            connection.execute(
                text(
                    """INSERT INTO medicine_references (id, "genericName", "brandNames",
                    strength, form, uses, warnings, dose, source, "sourceVersion", "updatedAt")
                    VALUES ('med-msg', 'Paracetamol', CAST('["Panadol"]' AS json), '500 mg',
                    'tablet', 'Used for pain.', CAST('[]' AS json), 'As directed',
                    'NEML 2020', '2020', :now) ON CONFLICT (id) DO NOTHING"""
                ),
                {"now": now},
            )
            connection.execute(
                text(
                    'INSERT INTO message_citations (id, "messageId", "segmentId", '
                    '"medicineReferenceId", "referenceField", quote, "quoteTranslation", '
                    '"quoteLanguage", "createdAt", "quoteStartSeconds") VALUES '
                    "('cit-q', 'm-q', NULL, 'med-msg', 'uses', 'Used for pain.', NULL, "
                    "NULL, :now, NULL)"
                ),
                {"now": now},
            )
        # Invalid citation with neither source is rejected by the schema constraint.
        with pytest.raises(IntegrityError), temp_engine.begin() as connection:
            connection.execute(
                text(
                    'INSERT INTO message_citations (id, "messageId", "segmentId", '
                    '"medicineReferenceId", "referenceField", quote, "quoteTranslation", '
                    '"quoteLanguage", "createdAt", "quoteStartSeconds") VALUES '
                    "('cit-bad', 'm-q', NULL, NULL, NULL, 'quote', NULL, NULL, :now, NULL)"
                ),
                {"now": now},
            )
        # Invalid message kind/language is rejected by the schema constraint.
        with pytest.raises(IntegrityError), temp_engine.begin() as connection:
            connection.execute(
                text(
                    'INSERT INTO messages (id, "consultationId", role, kind, text, language, '
                    'classification, reason, "nextStep", "createdAt") VALUES '
                    "('m-bad', 'c-msg', 'agent', 'bogus', 'x', 'en-NG', 'answerable', "
                    "'reason', NULL, :now)"
                ),
                {"now": now},
            )
    finally:
        if temp_engine is not None:
            temp_engine.dispose()
        try:
            with admin.connect() as connection:
                connection.execute(
                    text(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = :name AND pid <> pg_backend_pid()"
                    ),
                    {"name": database_name},
                )
                connection.execute(text(f'DROP DATABASE IF EXISTS "{database_name}"'))
        except Exception:  # noqa: BLE001 - best-effort cleanup
            pass
        admin.dispose()


def test_cors_preflight_allows_follow_up_transport_headers(live_server: LiveServer) -> None:
    """C-023/NFR-015: split-origin preflight allows X-Request-Token and exposes Retry-After."""
    with httpx.Client(base_url=live_server.url, timeout=15) as client:
        preflight = client.options(
            f"/consultations/{uuid.uuid4()}/messages",
            headers={
                "Origin": "http://127.0.0.1:3100",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": (
                    "authorization,content-type,x-session-key,x-correlation-id,x-request-token"
                ),
            },
        )
        assert preflight.status_code in (200, 204), preflight.text
        allowed = {
            header.strip().lower()
            for header in preflight.headers.get("access-control-allow-headers", "").split(",")
            if header.strip()
        }
        for header in (
            "authorization",
            "content-type",
            "x-session-key",
            "x-correlation-id",
            "x-request-token",
        ):
            assert header in allowed, (
                f"CORS preflight for C-023 does not allow {header!r}: {sorted(allowed)}"
            )
        actual = client.get(
            "/health", headers={"Origin": "http://127.0.0.1:3100"}
        )
        assert actual.status_code == 200
        exposed = {
            header.strip().lower()
            for header in actual.headers.get("access-control-expose-headers", "").split(",")
            if header.strip()
        }
        assert "retry-after" in exposed, (
            f"CORS response does not expose Retry-After for C-023 429 handling: {sorted(exposed)}"
        )
