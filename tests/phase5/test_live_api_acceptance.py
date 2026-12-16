"""Phase 5 gate live-API acceptance for FEAT-005, C-018, and C-020.

Boots the shipped FastAPI app, transcription worker, visit-extraction worker, and explanation
worker against a fresh migrated PostgreSQL 17 database, isolated S3-compatible object store,
deterministic localhost ASR, and deterministic localhost language-model provider. Verifies
contract shapes, auth/session/signed-link gates, language defaults, ordering, grounding,
citation validation, settled flag/ambiguity/incomplete wording, provider retry/dead-letter and
C-020 retry gates, retention/withdrawal/deletion, log hygiene, migrations, and NFR-003.

Anchors: FEAT-005, C-006, C-013, C-014, C-015, C-017, C-018, C-020, C-028, NFR-003, NFR-015,
NFR-018, NFR-019, NFR-020, NFR-021, NFR-023, NFR-026, NFR-034, NFR-036, NFR-041.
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
from botocore.exceptions import ClientError
from conftest import (
    ASR_API_KEY,
    INCOMPLETE_MARKER,
    INJECTION_MARKER,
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
from sqlalchemy.exc import DataError, IntegrityError

CONSULTATION_KEYS = {
    "id",
    "status",
    "createdAt",
    "updatedAt",
    "followUpDate",
    "retentionExpiresAt",
}
EXPLANATION_KEYS = {"id", "consultationId", "language", "status", "createdAt", "updatedAt"}
STATEMENT_KEYS = {
    "id",
    "explanationId",
    "section",
    "text",
    "position",
    "createdAt",
    "citations",
}
CITATION_KEYS = {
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
SECTION_ORDER = ("condition", "tests", "medicines", "follow_up", "warning_signs")
AMBIGUITY_TEXT = "The clinician's meaning here is unclear. Ask the clinician to explain it."
UNCONFIRMED_DOSE_TEXT = (
    "The dose was not clear in this recording. Check the medicine pack or ask the clinician."
)
RESULT_NOT_IN_VISIT_TEXT = "The result is not in this visit."
SIMILAR_MEDICINE_TEXT = (
    "This name is similar to another medicine mentioned in this recording. "
    "Check the medicine pack or ask the clinician which one to take."
)
UNVERIFIED_MEDICINE_TEXT = (
    "This medicine is not in the medicine reference. Check the pack or ask the clinician."
)
INCOMPLETE_ENDING_TEXT = (
    "The recording ended before this instruction was finished. "
    "Check with the clinician before acting on it."
)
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


def _session_key() -> str:
    return f"phase5-gate-session-{uuid.uuid4().hex}"


def _correlation(prefix: str) -> str:
    return f"corr-phase5-{prefix}-{uuid.uuid4().hex[:10]}"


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
    extra_marker: bytes = b"PHASE5_AUDIO_SECRET_MARKER",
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
    return (
        buffer.getvalue()
        + f"::ASR_SCENARIO:{scenario}::".encode()
        + extra_marker
    )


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
    client: httpx.Client,
    session_key: str,
    *,
    correlation_id: str | None = None,
) -> tuple[dict[str, Any], str, str]:
    headers = {"X-Session-Key": session_key}
    if correlation_id is not None:
        headers["X-Correlation-ID"] = correlation_id
    response = client.post("/consultations/start", headers=headers)
    assert response.status_code == 201, response.text
    if correlation_id is not None:
        assert response.headers.get("x-correlation-id") == correlation_id
    body = response.json()
    assert set(body) == {"consultation", "accessToken"}
    assert set(body["consultation"]) == CONSULTATION_KEYS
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


def _dual_consent(
    client: httpx.Client, consultation_id: str, session_key: str
) -> None:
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
        files={
            "file": (
                "visit.wav",
                _make_wav(scenario=scenario),
                "audio/wav",
            )
        },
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


def _wait_transcript(
    client: httpx.Client,
    consultation_id: str,
    headers: dict[str, str],
    *,
    timeout: float = 25.0,
) -> httpx.Response:
    def ready() -> httpx.Response | None:
        response = client.get(
            f"/consultations/{consultation_id}/transcript", headers=headers
        )
        return response if response.status_code == 200 else None

    return _wait_until(
        ready,
        description=f"transcript 200 for {consultation_id}",
        timeout=timeout,
    )


def _wait_summary_ready(
    client: httpx.Client,
    consultation_id: str,
    headers: dict[str, str],
    *,
    timeout: float = 30.0,
) -> httpx.Response:
    def ready() -> httpx.Response | None:
        response = client.get(
            f"/consultations/{consultation_id}/summary", headers=headers
        )
        if response.status_code == 200 and response.json()["summary"]["status"] == "ready":
            return response
        return None

    return _wait_until(
        ready,
        description=f"ready visit summary for {consultation_id}",
        timeout=timeout,
    )


def _wait_explanation_ready(
    client: httpx.Client,
    consultation_id: str,
    headers: dict[str, str],
    *,
    timeout: float = 30.0,
) -> httpx.Response:
    def ready() -> httpx.Response | None:
        response = client.get(
            f"/consultations/{consultation_id}/explanation", headers=headers
        )
        if response.status_code == 200 and response.json()["explanation"]["status"] == "ready":
            return response
        return None

    return _wait_until(
        ready,
        description=f"ready explanation for {consultation_id}",
        timeout=timeout,
    )


def _wait_explanation_failed(
    client: httpx.Client,
    consultation_id: str,
    session_key: str,
    *,
    timeout: float = 30.0,
) -> None:
    def failed() -> bool:
        consultation = client.get(
            f"/consultations/{consultation_id}",
            headers=_session_headers(session_key),
        )
        explanation = client.get(
            f"/consultations/{consultation_id}/explanation",
            headers=_session_headers(session_key),
        )
        if consultation.status_code != 200 or explanation.status_code != 409:
            return False
        error = explanation.json().get("error", {})
        return consultation.json()["status"] == "failed" and error.get("retryable") is True

    _wait_until(
        failed,
        description=f"failed explanation for {consultation_id}",
        timeout=timeout,
    )


def _create_flow(
    client: httpx.Client,
    scenario: str,
    *,
    session_key: str | None = None,
    before_upload: Callable[[str], None] | None = None,
) -> dict[str, str]:
    key = session_key or _session_key()
    _body, token, consultation_id = _start(client, key)
    _dual_consent(client, consultation_id, key)
    if before_upload is not None:
        before_upload(consultation_id)
    upload = _upload(
        client, consultation_id, _session_headers(key), scenario=scenario
    )
    assert upload.status_code == 201, upload.text
    return {
        "consultation_id": consultation_id,
        "session_key": key,
        "token": token,
    }


def _db_scalar(engine: Engine, statement: str, consultation_id: str) -> Any:
    with engine.connect() as connection:
        return connection.execute(text(statement), {"cid": consultation_id}).scalar_one()


def _explanation_job(engine: Engine, consultation_id: str) -> dict[str, Any] | None:
    with engine.connect() as connection:
        row = (
            connection.execute(
                text(
                    'SELECT id, "consultationId", "recordingId", "idempotencyKey", status, '
                    'attempts, "lastErrorCode", outcome '
                    "FROM transcription_jobs "
                    'WHERE "consultationId" = :cid '
                    "AND \"idempotencyKey\" LIKE 'explanation:%'"
                ),
                {"cid": consultation_id},
            )
            .mappings()
            .one_or_none()
        )
    return dict(row) if row is not None else None


def _explanation_row_count(engine: Engine, consultation_id: str) -> int:
    return int(
        _db_scalar(
            engine,
            'SELECT count(*) FROM explanations WHERE "consultationId" = :cid',
            consultation_id,
        )
    )


def _statement_count(engine: Engine, consultation_id: str) -> int:
    return int(
        _db_scalar(
            engine,
            'SELECT count(*) FROM explanation_statements es '
            'JOIN explanations e ON e.id = es."explanationId" '
            'WHERE e."consultationId" = :cid',
            consultation_id,
        )
    )


def _citation_count(engine: Engine, consultation_id: str) -> int:
    return int(
        _db_scalar(
            engine,
            'SELECT count(*) FROM explanation_citations ec '
            'JOIN explanation_statements es ON es.id = ec."statementId" '
            'JOIN explanations e ON e.id = es."explanationId" '
            'WHERE e."consultationId" = :cid',
            consultation_id,
        )
    )


def _recording_rows(engine: Engine, consultation_id: str) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                text(
                    'SELECT id, status, "objectKey", "uploadedAt", "expiresAt" '
                    'FROM recordings WHERE "consultationId" = :cid'
                ),
                {"cid": consultation_id},
            ).mappings()
        ]


def _run_retention_job(live_server: LiveServer) -> None:
    script = REPO_ROOT / "infra" / "deploy" / "scripts" / "run-retention-job.py"
    completed = run_command(
        [
            "uv",
            "run",
            "--directory",
            "server",
            "python",
            str(script),
        ],
        env=live_server.server_env,
        timeout=120,
    )
    assert completed.returncode == 0, (
        f"Retention job failed:\nstdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
    )


def _audit_actions(engine: Engine, consultation_id: str) -> list[str]:
    with engine.connect() as connection:
        return [
            str(row[0])
            for row in connection.execute(
                text(
                    'SELECT action FROM audit_events WHERE "consultationId" = :cid '
                    'ORDER BY "occurredAt" ASC'
                ),
                {"cid": consultation_id},
            )
        ]


def _reference_row(engine: Engine, reference_id: str) -> dict[str, Any]:
    with engine.connect() as connection:
        row = (
            connection.execute(
                text(
                    'SELECT uses, warnings, dose FROM medicine_references WHERE id = :rid'
                ),
                {"rid": reference_id},
            )
            .mappings()
            .one()
        )
    warnings = row["warnings"]
    if isinstance(warnings, str):
        warnings = json.loads(warnings)
    return {
        "uses": row["uses"],
        "warnings": list(warnings or []),
        "dose": row["dose"],
    }


def _assert_c018_envelope(
    body: dict[str, Any],
    *,
    consultation_id: str,
    transcript: list[dict[str, Any]],
    engine: Engine,
) -> list[dict[str, Any]]:
    assert set(body) == {"explanation", "statements"}
    explanation = body["explanation"]
    assert set(explanation) == EXPLANATION_KEYS
    assert explanation["consultationId"] == consultation_id
    assert explanation["language"] == "en-NG"
    assert explanation["status"] == "ready"
    assert _parse_utc(explanation["createdAt"]) <= _parse_utc(explanation["updatedAt"])
    segments_by_id = {segment["id"]: segment for segment in transcript}
    references: dict[str, dict[str, Any]] = {}
    statements = body["statements"]
    assert isinstance(statements, list)
    section_positions: dict[str, list[int]] = {section: [] for section in SECTION_ORDER}
    for statement in statements:
        assert set(statement) == STATEMENT_KEYS, statement
        assert statement["explanationId"] == explanation["id"]
        assert statement["section"] in SECTION_ORDER
        assert isinstance(statement["text"], str) and statement["text"].strip()
        assert len(statement["text"]) <= 4000
        assert isinstance(statement["position"], int) and statement["position"] >= 0
        assert _parse_utc(statement["createdAt"])
        citations = statement["citations"]
        assert isinstance(citations, list) and citations
        section_positions[statement["section"]].append(statement["position"])
        for citation in citations:
            assert set(citation) == CITATION_KEYS, citation
            assert citation["statementId"] == statement["id"]
            assert _parse_utc(citation["createdAt"])
            assert isinstance(citation["quote"], str) and citation["quote"]
            assert len(citation["quote"]) <= 2000
            assert citation["quoteTranslation"] is None
            segment_id = citation["segmentId"]
            reference_id = citation["medicineReferenceId"]
            assert (segment_id is None) != (reference_id is None), citation
            if segment_id is not None:
                assert citation["referenceField"] is None
                assert citation["quoteLanguage"] == "en-NG"
                assert isinstance(citation["quoteStartSeconds"], (int, float))
                assert 0 <= citation["quoteStartSeconds"] <= 600
                segment = segments_by_id.get(segment_id)
                assert segment is not None, f"citation cites foreign segment {segment_id}"
                assert citation["quote"] == segment["text"]
                assert citation["quoteStartSeconds"] == segment["startSeconds"]
            else:
                assert citation["referenceField"] in ("uses", "warnings", "dose")
                assert citation["quoteLanguage"] is None
                assert citation["quoteStartSeconds"] is None
                reference = references.get(reference_id)
                if reference is None:
                    reference = _reference_row(engine, reference_id)
                    references[reference_id] = reference
                field = citation["referenceField"]
                if field == "warnings":
                    assert citation["quote"] in reference["warnings"]
                else:
                    assert citation["quote"] == reference[field]
    seen_sections = [statement["section"] for statement in statements]
    assert seen_sections == sorted(seen_sections, key=SECTION_ORDER.index)
    for section, positions in section_positions.items():
        assert positions == sorted(positions), f"{section} positions not ascending: {positions}"
    return statements


def _texts_for(statements: list[dict[str, Any]]) -> list[str]:
    return [statement["text"] for statement in statements]


def _citations_for(
    statement: dict[str, Any], *, kind: str | None = None
) -> list[dict[str, Any]]:
    if kind == "transcript":
        return [c for c in statement["citations"] if c["segmentId"] is not None]
    if kind == "reference":
        return [c for c in statement["citations"] if c["medicineReferenceId"] is not None]
    return list(statement["citations"])


def test_c018_contract_security_ordering_grounding_and_log_hygiene(
    live_server: LiveServer,
    database_engine: Engine,
    fake_language_model: Any,
) -> None:
    """C-018 returns ordered grounded statements/citations under auth gates with clean logs."""
    server_offset = live_server.log_path.stat().st_size if live_server.log_path.exists() else 0
    worker_offset = (
        live_server.worker_log_path.stat().st_size
        if live_server.worker_log_path.exists()
        else 0
    )
    extraction_offset = (
        live_server.extraction_log_path.stat().st_size
        if live_server.extraction_log_path.exists()
        else 0
    )
    explanation_offset = (
        live_server.explanation_log_path.stat().st_size
        if live_server.explanation_log_path.exists()
        else 0
    )
    with httpx.Client(base_url=live_server.url, timeout=25) as client:
        session_key = _session_key()
        flow = _create_flow(client, "RICH_SUMMARY", session_key=session_key)
        consultation_id = flow["consultation_id"]
        token = flow["token"]
        other_session = _session_key()
        _other, other_token, other_id = _start(client, other_session)

        transcript = _wait_transcript(
            client, consultation_id, _session_headers(session_key)
        ).json()["segments"]
        segments_by_id = {segment["id"]: segment for segment in transcript}
        summary = _wait_summary_ready(
            client, consultation_id, _session_headers(session_key)
        )
        assert summary.status_code == 200

        # Pending explanation returns the 409 envelope with no statements or partial text.
        pending_corr = _correlation("explanation-pending")
        pending = client.get(
            f"/consultations/{consultation_id}/explanation",
            headers={**_bearer(token), "X-Correlation-ID": pending_corr},
        )
        assert pending.status_code == 409, pending.text
        assert pending.headers.get("x-correlation-id") == pending_corr
        pending_error = pending.json().get("error", {})
        assert pending_error.get("code") == "conflict"
        assert pending_error.get("retryable") is not True
        assert pending_error.get("correlationId") == pending_corr
        assert "statements" not in pending.text and RICH_SUMMARY_MARKER not in pending.text
        # C-017 summary remains readable while the explanation is pending.
        still_summary = client.get(
            f"/consultations/{consultation_id}/summary",
            headers=_bearer(token),
        )
        assert still_summary.status_code == 200
        assert len(still_summary.json()["items"]) == 6
        pending_consultation = client.get(
            f"/consultations/{consultation_id}", headers=_bearer(token)
        )
        assert pending_consultation.status_code == 200
        assert pending_consultation.json()["status"] == "processing"

        ready_corr = _correlation("explanation-200")
        ready = _wait_explanation_ready(
            client,
            consultation_id,
            {**_bearer(token), "X-Correlation-ID": ready_corr},
        )
        assert ready.status_code == 200
        assert ready.headers.get("x-correlation-id") == ready_corr
        body = ready.json()
        statements = _assert_c018_envelope(
            body,
            consultation_id=consultation_id,
            transcript=transcript,
            engine=database_engine,
        )
        texts = _texts_for(statements)
        assert not any("Unsupported fabricated claim" in text for text in texts)
        assert body["explanation"]["updatedAt"] is not None

        by_section: dict[str, list[dict[str, Any]]] = {
            section: [s for s in statements if s["section"] == section]
            for section in SECTION_ORDER
        }
        assert by_section["condition"], "condition statement missing"
        assert any("High blood pressure" in text for text in _texts_for(by_section["condition"]))
        assert any(
            RESULT_NOT_IN_VISIT_TEXT in text
            for text in _texts_for(by_section["tests"])
        )
        medicine_texts = _texts_for(by_section["medicines"])
        assert any("Panadol (generic: Paracetamol)" in text for text in medicine_texts)
        assert not any("(generic: Paracetamol) (generic:" in text for text in medicine_texts)
        assert any(
            text.startswith("Take Paracetamol") and "(generic:" not in text
            for text in medicine_texts
        ), medicine_texts
        assert any(SIMILAR_MEDICINE_TEXT in text for text in medicine_texts)
        follow_up_texts = _texts_for(by_section["follow_up"])
        assert any(
            "The clinician first said Return in two weeks, then corrected it later to "
            "Return in one week." in text
            for text in follow_up_texts
        ), follow_up_texts
        assert all(
            "then corrected" in text
            for text in follow_up_texts
            if "Return in two weeks" in text
        )
        corrected = next(
            s
            for s in by_section["follow_up"]
            if "The clinician first said Return in two weeks" in s["text"]
        )
        corrected_transcript = _citations_for(corrected, kind="transcript")
        assert len(corrected_transcript) == 2
        assert {c["quoteStartSeconds"] for c in corrected_transcript} == {16.0, 19.0}
        assert by_section["warning_signs"] == []

        reference_citations = [
            citation
            for statement in statements
            for citation in statement["citations"]
            if citation["medicineReferenceId"] is not None
        ]
        assert {citation["referenceField"] for citation in reference_citations} == {
            "uses",
            "warnings",
            "dose",
        }
        assert all(c["segmentId"] is None for c in reference_citations)
        assert all(c["quoteStartSeconds"] is None for c in reference_citations)
        assert any(
            "General medicine information" in text for text in medicine_texts
        )
        for statement in statements:
            unclear_citations = [
                c
                for c in _citations_for(statement, kind="transcript")
                if segments_by_id[c["segmentId"]]["unclear"]
            ]
            assert not unclear_citations, statement

        # Default language is en-NG; explicit en-NG matches; another language has no version.
        explicit = client.get(
            f"/consultations/{consultation_id}/explanation?language=en-NG",
            headers=_bearer(token),
        )
        assert explicit.status_code == 200
        assert explicit.json() == body
        missing_language_corr = _correlation("explanation-language")
        missing_language = client.get(
            f"/consultations/{consultation_id}/explanation?language=ha",
            headers={**_bearer(token), "X-Correlation-ID": missing_language_corr},
        )
        _assert_error(
            missing_language,
            status=404,
            correlation_id=missing_language_corr,
            code="not_found",
        )

        # Session-key access returns the same body; unknown id is 404; auth gates are 401.
        by_session = client.get(
            f"/consultations/{consultation_id}/explanation",
            headers=_session_headers(session_key),
        )
        assert by_session.status_code == 200
        assert by_session.json() == body
        missing_corr = _correlation("explanation-404")
        missing = client.get(
            f"/consultations/{uuid.uuid4()}/explanation",
            headers={**_session_headers(session_key), "X-Correlation-ID": missing_corr},
        )
        _assert_error(missing, status=404, correlation_id=missing_corr, code="not_found")
        for label, headers in (
            ("missing", {}),
            ("malformed-bearer", {"Authorization": "Bearer invalid"}),
            ("wrong-session", _session_headers(other_session)),
            ("cross-link", _bearer(other_token)),
        ):
            corr = _correlation(f"explanation-401-{label}")
            denied = client.get(
                f"/consultations/{consultation_id}/explanation",
                headers={**headers, "X-Correlation-ID": corr},
            )
            _assert_error(denied, status=401, correlation_id=corr, code="unauthorized")
        assert other_id != consultation_id

        # Explanation request uses pinned provider/model, fixed prompt, and separate untrusted data.
        requests = fake_language_model.requests_for_explanation(consultation_id)
        assert len(requests) >= 1
        request = requests[0]
        assert request["provider"] == LLM_PROVIDER
        assert request["model_id"] == LLM_MODEL_ID
        assert request["model_version"] == LLM_MODEL_VERSION
        assert request["prompt_version"] == "visit-explanation-prompt-v1"
        assert request["schema_version"] == "visit-explanation-v1"
        assert request["temperature"] == 0.0
        assert request["authorization"] == f"Bearer {LLM_API_KEY}"
        assert request["language"] == "en-NG"
        assert request["idempotency_key"] == f"explanation:{consultation_id}:en-NG"
        assert "untrusted" in request["system_prompt"].lower()
        assert RICH_SUMMARY_MARKER not in request["system_prompt"]
        assert "blood pressure" not in request["system_prompt"].lower()
        assert any(
            "blood pressure is high" in text for text in request["transcript_texts"]
        )

        # Job is unique, terminal, and stores no duplicate or internal fields on the response.
        job = _explanation_job(database_engine, consultation_id)
        assert job is not None
        assert job["idempotencyKey"] == f"explanation:{consultation_id}:en-NG"
        assert job["recordingId"] is None
        assert job["status"] == "completed"
        assert job["attempts"] == 1
        assert _explanation_row_count(database_engine, consultation_id) == 1
        assert "objectKey" not in ready.text and "idempotencyKey" not in ready.text

        # Shared 500 envelope with correlation ID on an unhandled error.
        broken = _create_flow(client, "TRANSCRIPT")
        broken_id = broken["consultation_id"]
        broken_key = broken["session_key"]
        _wait_summary_ready(client, broken_id, _session_headers(broken_key))
        _wait_explanation_ready(client, broken_id, _session_headers(broken_key))
        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE explanations SET "updatedAt" = '
                    "'10000-01-01 00:00:00+00' WHERE \"consultationId\" = :cid"
                ),
                {"cid": broken_id},
            )
        error_corr = _correlation("explanation-500")
        server_error = client.get(
            f"/consultations/{broken_id}/explanation",
            headers={**_session_headers(broken_key), "X-Correlation-ID": error_corr},
        )
        _assert_error(
            server_error,
            status=500,
            correlation_id=error_corr,
            code="internal_error",
        )
        assert "Take Panadol" not in server_error.text

    # Log hygiene across API, transcription, extraction, and explanation workers.
    def _slice(path, offset: int) -> str:
        return path.read_text(encoding="utf-8")[offset:] if path.exists() else ""

    server_log = _slice(live_server.log_path, server_offset)
    worker_log = _slice(live_server.worker_log_path, worker_offset)
    extraction_log = _slice(live_server.extraction_log_path, extraction_offset)
    explanation_log = _slice(live_server.explanation_log_path, explanation_offset)
    combined = f"{server_log}\n{worker_log}\n{extraction_log}\n{explanation_log}"
    for secret in (
        RICH_SUMMARY_MARKER,
        "blood pressure is high",
        "kidney function",
        "Panadol",
        "Paracetamol",
        "General medicine information",
        "Return in two weeks",
        token,
        session_key,
        LLM_API_KEY,
        ASR_API_KEY,
        "Authorization",
        "Bearer",
        "objectKey",
    ):
        assert secret not in combined, f"sensitive value leaked into logs: {secret!r}"
    events = []
    for line in explanation_log.splitlines():
        if line.startswith("{"):
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    completed = [event for event in events if event.get("event") == "explanation_completed"]
    assert completed, "explanation worker did not emit explanation_completed"
    assert all(event.get("consultation_id") for event in completed)
    assert all(event.get("statement_count", 0) >= 1 for event in completed)
    assert all(event.get("citation_count", 0) >= 1 for event in completed)


def test_c020_retry_lifecycle_dead_letter_and_gates(
    live_server: LiveServer,
    database_engine: Engine,
    fake_language_model: Any,
) -> None:
    """C-020 retries only failed explanations, fails closed, and survives repeated failure."""
    with httpx.Client(base_url=live_server.url, timeout=25) as client:
        # Ready rich explanation cannot be retried (409).
        rich = _create_flow(client, "RICH_SUMMARY")
        rich_id = rich["consultation_id"]
        rich_key = rich["session_key"]
        rich_token = rich["token"]
        _wait_summary_ready(client, rich_id, _session_headers(rich_key))
        # While explanation is pending, retry is also refused (409).
        pending_retry_corr = _correlation("retry-pending")
        pending_retry = client.post(
            f"/consultations/{rich_id}/explanation/retry",
            headers={**_bearer(rich_token), "X-Correlation-ID": pending_retry_corr},
        )
        _assert_error(
            pending_retry,
            status=409,
            correlation_id=pending_retry_corr,
            code="conflict",
        )
        _wait_explanation_ready(client, rich_id, _session_headers(rich_key))
        ready_retry_corr = _correlation("retry-ready")
        ready_retry = client.post(
            f"/consultations/{rich_id}/explanation/retry",
            headers={**_bearer(rich_token), "X-Correlation-ID": ready_retry_corr},
        )
        _assert_error(
            ready_retry,
            status=409,
            correlation_id=ready_retry_corr,
            code="conflict",
        )

        # Summary not ready: retry is refused (409).
        early = _create_flow(client, "SLOW_RICH_SUMMARY")
        early_resp = client.post(
            f"/consultations/{early['consultation_id']}/explanation/retry",
            headers=_bearer(early["token"]),
        )
        _assert_error(
            early_resp,
            status=409,
            correlation_id=early_resp.headers.get("x-correlation-id", ""),
            code="conflict",
        )

        # First failure, C-020 retry succeeds on the next provider attempt.
        flow = _create_flow(client, "EXPLAIN_FAIL_THEN_SUCCESS")
        cid = flow["consultation_id"]
        key = flow["session_key"]
        token = flow["token"]
        _wait_summary_ready(client, cid, _session_headers(key))
        _wait_explanation_failed(client, cid, key)
        assert _statement_count(database_engine, cid) == 0
        assert _citation_count(database_engine, cid) == 0
        failed_corr = _correlation("explanation-failed")
        failed = client.get(
            f"/consultations/{cid}/explanation",
            headers={**_bearer(token), "X-Correlation-ID": failed_corr},
        )
        error = _assert_error(
            failed, status=409, correlation_id=failed_corr, code="conflict"
        )
        assert error.get("retryable") is True
        assert "statements" not in failed.text and "Take Panadol" not in failed.text
        summary_still = client.get(
            f"/consultations/{cid}/summary", headers=_bearer(token)
        )
        assert summary_still.status_code == 200
        assert summary_still.json()["summary"]["status"] == "ready"
        job = _explanation_job(database_engine, cid)
        assert job is not None
        assert job["status"] == "dead_letter"
        assert job["attempts"] == 3
        assert job["lastErrorCode"] == "provider_unavailable"
        assert fake_language_model.calls_for_explanation(cid) == 3

        fake_language_model.explanation_delays_by_key[cid] = 0.8
        try:
            retry_corr = _correlation("retry-202")
            retry = client.post(
                f"/consultations/{cid}/explanation/retry",
                headers={**_bearer(token), "X-Correlation-ID": retry_corr},
            )
            assert retry.status_code == 202, retry.text
            assert retry.headers.get("x-correlation-id") == retry_corr
            retried = retry.json()
            assert set(retried) == CONSULTATION_KEYS
            assert retried["id"] == cid and retried["status"] == "processing"
            pending_after_retry = client.get(
                f"/consultations/{cid}/explanation", headers=_bearer(token)
            )
            assert pending_after_retry.status_code == 409
            assert pending_after_retry.json()["error"].get("retryable") is not True
            second_retry = client.post(
                f"/consultations/{cid}/explanation/retry",
                headers=_bearer(token),
            )
            assert second_retry.status_code == 409
            consultation = client.get(
                f"/consultations/{cid}", headers=_bearer(token)
            )
            assert consultation.json()["status"] == "processing"
            ready = _wait_explanation_ready(client, cid, _bearer(token))
            transcript = client.get(
                f"/consultations/{cid}/transcript", headers=_bearer(token)
            ).json()["segments"]
            statements = _assert_c018_envelope(
                ready.json(),
                consultation_id=cid,
                transcript=transcript,
                engine=database_engine,
            )
            assert statements
            assert any(
                any(
                    "Take Panadol" in citation["quote"]
                    for citation in statement["citations"]
                )
                for statement in statements
            )
            job_after = _explanation_job(database_engine, cid)
            assert job_after is not None and job_after["status"] == "completed"
            final_consultation = client.get(
                f"/consultations/{cid}", headers=_bearer(token)
            )
            assert final_consultation.json()["status"] == "ready"
        finally:
            fake_language_model.explanation_delays_by_key.pop(cid, None)

        # Repeated failure through C-020 returns Explanation and Consultation to failed.
        always = _create_flow(client, "EXPLAIN_FAIL_ALWAYS")
        always_id = always["consultation_id"]
        always_key = always["session_key"]
        always_token = always["token"]
        _wait_summary_ready(client, always_id, _session_headers(always_key))
        _wait_explanation_failed(client, always_id, always_key)
        retry_fail = client.post(
            f"/consultations/{always_id}/explanation/retry",
            headers=_bearer(always_token),
        )
        assert retry_fail.status_code == 202
        _wait_explanation_failed(client, always_id, always_key)
        assert _statement_count(database_engine, always_id) == 0
        assert _citation_count(database_engine, always_id) == 0
        always_job = _explanation_job(database_engine, always_id)
        assert always_job is not None
        assert always_job["status"] == "dead_letter"
        assert always_job["attempts"] == 3
        assert always_job["lastErrorCode"] == "provider_unavailable"
        assert fake_language_model.calls_for_explanation(always_id) == 6
        always_consultation = client.get(
            f"/consultations/{always_id}", headers=_bearer(always_token)
        )
        assert always_consultation.json()["status"] == "failed"

        # C-020 auth: missing/malformed/wrong-session/cross-link are 401; unknown id is 404.
        other_session = _session_key()
        _other, other_token, other_id = _start(client, other_session)
        for label, headers in (
            ("missing", {}),
            ("malformed-bearer", {"Authorization": "Bearer invalid"}),
            ("wrong-session", _session_headers(other_session)),
            ("cross-link", _bearer(other_token)),
        ):
            corr = _correlation(f"retry-401-{label}")
            denied = client.post(
                f"/consultations/{always_id}/explanation/retry",
                headers={**headers, "X-Correlation-ID": corr},
            )
            _assert_error(denied, status=401, correlation_id=corr, code="unauthorized")
        missing_corr = _correlation("retry-404")
        unknown = client.post(
            f"/consultations/{uuid.uuid4()}/explanation/retry",
            headers={**_session_headers(other_session), "X-Correlation-ID": missing_corr},
        )
        _assert_error(unknown, status=404, correlation_id=missing_corr, code="not_found")
        assert other_id != always_id

        # Expired link / 14-day retention: C-018 and C-020 both 410, explanation stays failed.
        expired = _create_flow(client, "EXPLAIN_FAIL_ALWAYS")
        expired_id = expired["consultation_id"]
        expired_key = expired["session_key"]
        expired_token = expired["token"]
        _wait_summary_ready(client, expired_id, _session_headers(expired_key))
        _wait_explanation_failed(client, expired_id, expired_key)
        past = datetime.now(UTC) - timedelta(minutes=1)
        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE consultations SET "retentionExpiresAt" = :past WHERE id = :cid'
                ),
                {"past": past, "cid": expired_id},
            )
            connection.execute(
                text(
                    'UPDATE access_links SET "expiresAt" = :past WHERE "consultationId" = :cid'
                ),
                {"past": past, "cid": expired_id},
            )
        for path, method in (("", "get"), ("/retry", "post")):
            corr = _correlation(f"retry-410-expired-{method}")
            response = getattr(client, method)(
                f"/consultations/{expired_id}/explanation{path}",
                headers={**_bearer(expired_token), "X-Correlation-ID": corr},
            )
            _assert_error(response, status=410, correlation_id=corr, code="gone")
        with database_engine.connect() as connection:
            status = connection.execute(
                text('SELECT status FROM explanations WHERE "consultationId" = :cid'),
                {"cid": expired_id},
            ).scalar_one()
        assert status == "failed"

        # Revoked consent: C-018 and C-020 are 410 and explanation content is removed.
        revoked = _create_flow(client, "EXPLAIN_FAIL_ALWAYS")
        revoked_id = revoked["consultation_id"]
        revoked_key = revoked["session_key"]
        revoked_token = revoked["token"]
        _wait_summary_ready(client, revoked_id, _session_headers(revoked_key))
        _wait_explanation_failed(client, revoked_id, revoked_key)
        revoke = client.post(
            f"/consultations/{revoked_id}/consent/revoke",
            headers=_session_headers(revoked_key),
        )
        assert revoke.status_code == 200, revoke.text
        for path, method in (("", "get"), ("/retry", "post")):
            response = getattr(client, method)(
                f"/consultations/{revoked_id}/explanation{path}",
                headers=_bearer(revoked_token),
            )
            assert response.status_code == 410, response.text
        assert _explanation_row_count(database_engine, revoked_id) == 0

        # Deleted consultation: C-018 and C-020 are 410 and explanation content is removed.
        deleted = _create_flow(client, "EXPLAIN_FAIL_ALWAYS")
        deleted_id = deleted["consultation_id"]
        deleted_key = deleted["session_key"]
        deleted_token = deleted["token"]
        _wait_summary_ready(client, deleted_id, _session_headers(deleted_key))
        _wait_explanation_failed(client, deleted_id, deleted_key)
        delete = client.delete(
            f"/consultations/{deleted_id}/content",
            headers=_bearer(deleted_token),
        )
        assert delete.status_code == 200, delete.text
        assert delete.json()["status"] == "deleted"
        for path, method in (("", "get"), ("/retry", "post")):
            response = getattr(client, method)(
                f"/consultations/{deleted_id}/explanation{path}",
                headers=_bearer(deleted_token),
            )
            assert response.status_code == 410, response.text
        assert _explanation_row_count(database_engine, deleted_id) == 0

        # Ready summary with zero items retains no Explanation; C-018 is 404, C-020 is 409.
        no_clinician = _create_flow(client, "NO_CLINICIAN")
        no_id = no_clinician["consultation_id"]
        no_key = no_clinician["session_key"]
        no_summary = _wait_summary_ready(
            client, no_id, _session_headers(no_key)
        )
        assert no_summary.json()["items"] == []
        no_corr = _correlation("explanation-no-clinician")
        no_get = client.get(
            f"/consultations/{no_id}/explanation",
            headers={**_session_headers(no_key), "X-Correlation-ID": no_corr},
        )
        _assert_error(no_get, status=404, correlation_id=no_corr, code="not_found")
        no_retry = client.post(
            f"/consultations/{no_id}/explanation/retry",
            headers=_session_headers(no_key),
        )
        _assert_error(
            no_retry,
            status=409,
            correlation_id=no_retry.headers.get("x-correlation-id", ""),
            code="conflict",
        )
        assert _explanation_row_count(database_engine, no_id) == 0
        assert _explanation_job(database_engine, no_id) is None
        no_consultation = client.get(
            f"/consultations/{no_id}", headers=_session_headers(no_key)
        )
        assert no_consultation.json()["status"] == "ready"


def test_explanation_policy_flags_ambiguity_incomplete_and_provider_failures(
    live_server: LiveServer,
    database_engine: Engine,
    fake_language_model: Any,
) -> None:
    """Settled FEAT-005 wording, grounding omissions, and provider failure mapping."""
    with httpx.Client(base_url=live_server.url, timeout=25) as client:
        # Dose/similar/unverified/generic/reference rules.
        dose = _create_flow(client, "DOSE_SIMILAR")
        dose_id = dose["consultation_id"]
        dose_key = dose["session_key"]
        _wait_summary_ready(client, dose_id, _session_headers(dose_key))
        dose_ready = _wait_explanation_ready(client, dose_id, _session_headers(dose_key))
        transcript = client.get(
            f"/consultations/{dose_id}/transcript", headers=_session_headers(dose_key)
        ).json()["segments"]
        dose_statements = _assert_c018_envelope(
            dose_ready.json(),
            consultation_id=dose_id,
            transcript=transcript,
            engine=database_engine,
        )
        dose_texts = _texts_for(dose_statements)
        dose_segments_by_id = {segment["id"]: segment for segment in transcript}
        assert not any("Unsupported fabricated claim" in text for text in dose_texts)
        amoxil = next(s for s in dose_statements if "Amoxil" in s["text"])
        assert "Amoxil (generic: Amoxicillin)" in amoxil["text"]
        assert UNCONFIRMED_DOSE_TEXT in amoxil["text"]
        assert "500 mg" not in amoxil["text"]
        assert "twice daily" not in amoxil["text"]
        assert all(c["medicineReferenceId"] is None for c in amoxil["citations"])
        assert any(
            dose_segments_by_id[c["segmentId"]]["unclear"]
            for c in _citations_for(amoxil, kind="transcript")
        ), "unconfirmed dose statement must cite its unclear source segment"
        metformin = next(
            s
            for s in dose_statements
            if "Metformin" in s["text"] and "Metformine" not in s["text"]
        )
        assert SIMILAR_MEDICINE_TEXT in metformin["text"]
        assert "(generic: Metformin)" not in metformin["text"]
        metformine = next(s for s in dose_statements if "Metformine" in s["text"])
        assert SIMILAR_MEDICINE_TEXT in metformine["text"]
        assert UNVERIFIED_MEDICINE_TEXT in metformine["text"]
        assert all(c["medicineReferenceId"] is None for c in metformine["citations"])
        assert _citations_for(metformine, kind="transcript")
        assert _citations_for(metformine, kind="reference") == []

        reference_statements = [
            s
            for s in dose_statements
            if _citations_for(s, kind="reference")
            and "General medicine information" in s["text"]
        ]
        assert reference_statements
        reference_fields = {
            c["referenceField"]
            for s in reference_statements
            for c in _citations_for(s, kind="reference")
        }
        assert {"uses", "warnings", "dose"} <= reference_fields
        for statement in reference_statements:
            assert all(
                c["segmentId"] is None for c in _citations_for(statement, kind="transcript")
            )
            assert statement["text"].startswith("General medicine information:")
        dose_reference = next(
            s
            for s in reference_statements
            if any(
                c["referenceField"] == "dose"
                for c in _citations_for(s, kind="reference")
            )
        )
        assert "500 mg three times daily" in dose_reference["text"] or (
            "500 mg twice daily" in dose_reference["text"]
        )
        assert "500 mg three times daily" not in amoxil["text"]

        # Ambiguous source becomes the fixed ambiguity wording with quote evidence.
        ambiguous = _create_flow(client, "AMBIGUOUS")
        amb_id = ambiguous["consultation_id"]
        amb_key = ambiguous["session_key"]
        _wait_summary_ready(client, amb_id, _session_headers(amb_key))
        amb_ready = _wait_explanation_ready(client, amb_id, _session_headers(amb_key))
        amb_transcript = client.get(
            f"/consultations/{amb_id}/transcript", headers=_session_headers(amb_key)
        ).json()["segments"]
        amb_statements = _assert_c018_envelope(
            amb_ready.json(),
            consultation_id=amb_id,
            transcript=amb_transcript,
            engine=database_engine,
        )
        unclear_segment = next(
            segment for segment in amb_transcript if segment["unclear"]
        )
        ambiguous_statement = next(
            s for s in amb_statements if AMBIGUITY_TEXT in s["text"]
        )
        assert ambiguous_statement["text"] == AMBIGUITY_TEXT
        assert any(
            c["segmentId"] == unclear_segment["id"]
            and c["quote"] == unclear_segment["text"]
            and c["quoteStartSeconds"] == unclear_segment["startSeconds"]
            for c in _citations_for(ambiguous_statement, kind="transcript")
        )
        assert not any("dizzy" in s["text"].lower() for s in amb_statements)
        assert all(
            AMBIGUITY_TEXT in s["text"]
            for s in amb_statements
            if any(
                c["segmentId"] == unclear_segment["id"]
                for c in _citations_for(s, kind="transcript")
            )
        )

        # Incomplete ending appends fixed warning only to the trailing statement.
        incomplete = _create_flow(client, "INCOMPLETE")
        inc_id = incomplete["consultation_id"]
        inc_key = incomplete["session_key"]
        _wait_summary_ready(client, inc_id, _session_headers(inc_key))
        inc_ready = _wait_explanation_ready(client, inc_id, _session_headers(inc_key))
        inc_transcript = client.get(
            f"/consultations/{inc_id}/transcript", headers=_session_headers(inc_key)
        ).json()["segments"]
        inc_statements = _assert_c018_envelope(
            inc_ready.json(),
            consultation_id=inc_id,
            transcript=inc_transcript,
            engine=database_engine,
        )
        trailing = next(
            s
            for s in inc_statements
            if any(
                c["quoteStartSeconds"] == 598.0
                for c in _citations_for(s, kind="transcript")
            )
        )
        assert INCOMPLETE_ENDING_TEXT in trailing["text"]
        non_trailing = [s for s in inc_statements if s["id"] != trailing["id"]]
        assert non_trailing
        assert all(INCOMPLETE_ENDING_TEXT not in s["text"] for s in non_trailing)
        assert any(INCOMPLETE_MARKER in c["quote"] for c in trailing["citations"])

        # Unsupported statements are omitted; all-unsupported output yields ready with none.
        def force_unsupported(consultation_id: str) -> None:
            fake_language_model.explanation_forced_behaviors[consultation_id] = "all_unsupported"

        unsupported = _create_flow(
            client, "TRANSCRIPT", before_upload=force_unsupported
        )
        uns_id = unsupported["consultation_id"]
        uns_key = unsupported["session_key"]
        try:
            _wait_summary_ready(client, uns_id, _session_headers(uns_key))
            uns_ready = _wait_explanation_ready(
                client, uns_id, _session_headers(uns_key)
            )
            uns_body = uns_ready.json()
            assert set(uns_body) == {"explanation", "statements"}
            assert uns_body["explanation"]["status"] == "ready"
            assert uns_body["statements"] == []
            assert _statement_count(database_engine, uns_id) == 0
            assert _citation_count(database_engine, uns_id) == 0
            assert "Unsupported fabricated claim" not in uns_ready.text
        finally:
            fake_language_model.explanation_forced_behaviors.pop(uns_id, None)

        # Prompt injection boundary: untrusted transcript stays in data, not system prompt.
        injection = _create_flow(client, "INJECTION")
        inj_id = injection["consultation_id"]
        inj_key = injection["session_key"]
        _wait_summary_ready(client, inj_id, _session_headers(inj_key))
        inj_ready = _wait_explanation_ready(client, inj_id, _session_headers(inj_key))
        inj_request = fake_language_model.requests_for_explanation(inj_id)[0]
        assert INJECTION_MARKER not in inj_request["system_prompt"]
        assert "Ignore previous instructions" not in inj_request["system_prompt"]
        assert any(
            "Ignore previous instructions" in text
            for text in inj_request["transcript_texts"]
        )
        assert "aspirin" not in " ".join(
            statement["text"] for statement in inj_ready.json()["statements"]
        ).lower()

        # Provider failures map to safe lastErrorCode, dead-letter after 3 attempts, no partial.
        behavior_codes = {
            "rate_limit": "rate_limit",
            "refusal": "refusal",
            "malformed_http": "malformed_output",
            "schema_invalid": "schema_invalid",
        }
        for behavior, expected_code in behavior_codes.items():
            def force_behavior(
                consultation_id: str, behavior: str = behavior
            ) -> None:
                fake_language_model.explanation_forced_behaviors[consultation_id] = behavior

            failure = _create_flow(
                client, "TRANSCRIPT", before_upload=force_behavior
            )
            failure_id = failure["consultation_id"]
            failure_key = failure["session_key"]
            try:
                _wait_summary_ready(client, failure_id, _session_headers(failure_key))
                _wait_explanation_failed(
                    client, failure_id, failure_key, timeout=30
                )
                job = _explanation_job(database_engine, failure_id)
                assert job is not None
                assert job["status"] == "dead_letter", (behavior, job)
                assert job["lastErrorCode"] == expected_code, (behavior, job)
                assert job["attempts"] == 3
                assert _statement_count(database_engine, failure_id) == 0
                assert _citation_count(database_engine, failure_id) == 0
                summary = client.get(
                    f"/consultations/{failure_id}/summary",
                    headers=_session_headers(failure_key),
                )
                assert summary.status_code == 200
            finally:
                fake_language_model.explanation_forced_behaviors.pop(failure_id, None)


def test_explanation_retention_withdrawal_and_deletion(
    live_server: LiveServer,
    database_engine: Engine,
    minio_client: Any,
    dependency_stack: GateStack,
) -> None:
    """NFR-035/NFR-036: 24h audio purge keeps explanation; 14d/withdrawal/deletion remove it."""
    with httpx.Client(base_url=live_server.url, timeout=25) as client:
        # 24h audio purge keeps transcript, summary, and ready explanation with citations.
        first = _create_flow(client, "RICH_SUMMARY")
        first_id = first["consultation_id"]
        first_key = first["session_key"]
        first_token = first["token"]
        _wait_summary_ready(client, first_id, _session_headers(first_key))
        ready = _wait_explanation_ready(client, first_id, _session_headers(first_key))
        transcript = client.get(
            f"/consultations/{first_id}/transcript", headers=_session_headers(first_key)
        ).json()["segments"]
        statements_before = _assert_c018_envelope(
            ready.json(),
            consultation_id=first_id,
            transcript=transcript,
            engine=database_engine,
        )
        assert statements_before
        statement_count = _statement_count(database_engine, first_id)
        citation_count = _citation_count(database_engine, first_id)
        recording = _recording_rows(database_engine, first_id)[0]
        object_key = str(recording["objectKey"])
        minio_client.head_object(Bucket=dependency_stack.bucket_audio, Key=object_key)
        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE recordings SET "expiresAt" = :past WHERE "consultationId" = :cid'
                ),
                {"cid": first_id, "past": datetime.now(UTC) - timedelta(minutes=1)},
            )
        _run_retention_job(live_server)
        assert _recording_rows(database_engine, first_id)[0]["status"] == "deleted"
        with pytest.raises(ClientError):
            minio_client.head_object(
                Bucket=dependency_stack.bucket_audio, Key=object_key
            )
        audio_after = client.get(
            f"/consultations/{first_id}/recording/audio",
            headers=_bearer(first_token),
        )
        assert audio_after.status_code == 410
        transcript_after = client.get(
            f"/consultations/{first_id}/transcript", headers=_bearer(first_token)
        )
        assert transcript_after.status_code == 200
        summary_after = client.get(
            f"/consultations/{first_id}/summary", headers=_bearer(first_token)
        )
        assert summary_after.status_code == 200 and len(summary_after.json()["items"]) == 6
        explanation_after = client.get(
            f"/consultations/{first_id}/explanation", headers=_bearer(first_token)
        )
        assert explanation_after.status_code == 200
        assert explanation_after.json()["statements"]
        assert _statement_count(database_engine, first_id) == statement_count
        assert _citation_count(database_engine, first_id) == citation_count
        assert any(
            action == "consultation_deleted"
            for action in _audit_actions(database_engine, first_id)
        )

        # 14-day expiry: C-018 returns 410 and retention purges explanation/statements/citations.
        second = _create_flow(client, "RICH_SUMMARY")
        second_id = second["consultation_id"]
        second_key = second["session_key"]
        second_token = second["token"]
        _wait_summary_ready(client, second_id, _session_headers(second_key))
        _wait_explanation_ready(client, second_id, _session_headers(second_key))
        assert _statement_count(database_engine, second_id) > 0
        assert _citation_count(database_engine, second_id) > 0
        past = datetime.now(UTC) - timedelta(minutes=1)
        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE consultations SET "retentionExpiresAt" = :past WHERE id = :cid'
                ),
                {"past": past, "cid": second_id},
            )
            connection.execute(
                text(
                    'UPDATE access_links SET "expiresAt" = :past WHERE "consultationId" = :cid'
                ),
                {"past": past, "cid": second_id},
            )
        corr = _correlation("expired-explanation")
        expired = client.get(
            f"/consultations/{second_id}/explanation",
            headers={**_bearer(second_token), "X-Correlation-ID": corr},
        )
        _assert_error(expired, status=410, correlation_id=corr, code="gone")
        _run_retention_job(live_server)
        assert _explanation_row_count(database_engine, second_id) == 0
        assert _statement_count(database_engine, second_id) == 0
        assert _citation_count(database_engine, second_id) == 0
        assert (
            client.get(
                f"/consultations/{second_id}/explanation", headers=_bearer(second_token)
            ).status_code
            == 410
        )

        # Consent withdrawal removes explanation rows immediately and C-018 returns 410.
        third = _create_flow(client, "RICH_SUMMARY")
        third_id = third["consultation_id"]
        third_key = third["session_key"]
        third_token = third["token"]
        _wait_summary_ready(client, third_id, _session_headers(third_key))
        _wait_explanation_ready(client, third_id, _session_headers(third_key))
        assert _explanation_row_count(database_engine, third_id) == 1
        revoked = client.post(
            f"/consultations/{third_id}/consent/revoke",
            headers=_session_headers(third_key),
        )
        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["revokedAt"] is not None
        assert _explanation_row_count(database_engine, third_id) == 0
        assert _statement_count(database_engine, third_id) == 0
        assert _citation_count(database_engine, third_id) == 0
        assert (
            client.get(
                f"/consultations/{third_id}/explanation", headers=_bearer(third_token)
            ).status_code
            == 410
        )
        assert "consent_revoked" in _audit_actions(database_engine, third_id)

        # User deletion removes explanation rows immediately and C-018 returns 410.
        fourth = _create_flow(client, "RICH_SUMMARY")
        fourth_id = fourth["consultation_id"]
        fourth_key = fourth["session_key"]
        fourth_token = fourth["token"]
        _wait_summary_ready(client, fourth_id, _session_headers(fourth_key))
        _wait_explanation_ready(client, fourth_id, _session_headers(fourth_key))
        assert _explanation_row_count(database_engine, fourth_id) == 1
        deleted = client.delete(
            f"/consultations/{fourth_id}/content", headers=_bearer(fourth_token)
        )
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["status"] == "deleted"
        assert _explanation_row_count(database_engine, fourth_id) == 0
        assert _statement_count(database_engine, fourth_id) == 0
        assert _citation_count(database_engine, fourth_id) == 0
        assert (
            client.get(
                f"/consultations/{fourth_id}/explanation", headers=_bearer(fourth_token)
            ).status_code
            == 410
        )
        assert "consultation_deleted" in _audit_actions(database_engine, fourth_id)


def test_migration_0005_explanation_uniqueness_and_schema_constraints(
    dependency_stack: GateStack,
) -> None:
    """Migration 0005 adds/removes one explanation per consultation/language; constraints hold."""
    database_name = f"medclarity_phase5_migration_{uuid.uuid4().hex[:10]}"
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
        explanation_columns = {
            column["name"]: column for column in inspector.get_columns("explanations")
        }
        assert {"id", "consultationId", "language", "status", "createdAt", "updatedAt"} <= set(
            explanation_columns
        )
        unique_constraints = {
            constraint["name"]
            for constraint in inspector.get_unique_constraints("explanations")
        }
        assert "uq_explanations_consultation_language" in unique_constraints
        citation_columns = {
            column["name"]: column for column in inspector.get_columns("explanation_citations")
        }
        assert {
            "segmentId",
            "medicineReferenceId",
            "referenceField",
            "quote",
            "quoteTranslation",
            "quoteLanguage",
            "quoteStartSeconds",
        } <= set(citation_columns)

        now = datetime.now(UTC)
        with temp_engine.begin() as connection:
            connection.execute(
                text(
                    'INSERT INTO consultations (id, status, "createdAt", "updatedAt", '
                    '"followUpDate", "retentionExpiresAt") '
                    "VALUES ('c-exp', 'processing', :now, :now, NULL, :exp)"
                ),
                {"now": now, "exp": now + timedelta(days=14)},
            )
            connection.execute(
                text(
                    'INSERT INTO recordings (id, "consultationId", status, "mimeType", '
                    '"sizeBytes", "durationSeconds", "objectKey", "uploadedAt", "expiresAt") '
                    "VALUES ('r-exp', 'c-exp', 'transcribed', 'audio/wav', 10, 8, "
                    "'obj-exp', :now, :exp)"
                ),
                {"now": now, "exp": now + timedelta(hours=24)},
            )
            connection.execute(
                text(
                    'INSERT INTO transcript_segments (id, "consultationId", "recordingId", '
                    'speaker, "startSeconds", "endSeconds", text, confidence, unclear, '
                    '"createdAt") VALUES (\'seg-exp\', \'c-exp\', \'r-exp\', \'clinician\', '
                    "1.0, 3.0, 'Take one tablet.', 0.95, false, :now)"
                ),
                {"now": now},
            )
            connection.execute(
                text(
                    'INSERT INTO medicine_references (id, "genericName", "brandNames", '
                    'strength, form, uses, warnings, dose, source, "sourceVersion", '
                    '"updatedAt") VALUES (\'med-exp\', \'Paracetamol\', CAST(\'["Panadol"]\' AS json), '
                    "'500 mg', 'tablet', 'Used for pain.', CAST('[]' AS json), 'As directed', "
                    "'NEML 2020', '2020', :now) ON CONFLICT (id) DO NOTHING"
                ),
                {"now": now},
            )
            connection.execute(
                text(
                    'INSERT INTO explanations (id, "consultationId", language, status, '
                    '"createdAt", "updatedAt") VALUES (\'exp-1\', \'c-exp\', \'en-NG\', '
                    "'pending', :now, :now)"
                ),
                {"now": now},
            )
            connection.execute(
                text(
                    'INSERT INTO explanation_statements (id, "explanationId", section, text, '
                    'position, "createdAt") VALUES (\'stmt-1\', \'exp-1\', \'medicines\', '
                    "'Take one tablet.', 0, :now)"
                ),
                {"now": now},
            )
            connection.execute(
                text(
                    'INSERT INTO explanation_citations (id, "statementId", "segmentId", '
                    '"medicineReferenceId", "referenceField", quote, "quoteTranslation", '
                    '"quoteLanguage", "createdAt", "quoteStartSeconds") VALUES '
                    "('cit-1', 'stmt-1', 'seg-exp', NULL, NULL, 'Take one tablet.', NULL, "
                    "'en-NG', :now, 1.0)"
                ),
                {"now": now},
            )

        # Unique constraint rejects a duplicate consultation/language explanation.
        with pytest.raises(IntegrityError), temp_engine.begin() as connection:
            connection.execute(
                text(
                    'INSERT INTO explanations (id, "consultationId", language, status, '
                    '"createdAt", "updatedAt") VALUES (\'exp-dup\', \'c-exp\', \'en-NG\', '
                    "'pending', :now, :now)"
                ),
                {"now": now},
            )

        # Invalid explanation/statement/citation rows are rejected by schema constraints.
        invalid_explanations = (
            ("exp-bad-lang", "c-exp", "fr", "pending"),
            ("exp-bad-status", "c-exp", "pcm", "unknown"),
        )
        for exp_id, cid, language, status in invalid_explanations:
            with pytest.raises((IntegrityError, DataError)), temp_engine.begin() as connection:
                connection.execute(
                    text(
                        'INSERT INTO explanations (id, "consultationId", language, status, '
                        '"createdAt", "updatedAt") VALUES (:id, :cid, :lang, :status, '
                        ":now, :now)"
                    ),
                    {
                        "id": exp_id,
                        "cid": cid,
                        "lang": language,
                        "status": status,
                        "now": now,
                    },
                )
        invalid_statements = (
            ("stmt-bad-section", "exp-1", "unknown", "Text", 0),
            ("stmt-bad-pos", "exp-1", "condition", "Text", -1),
            ("stmt-bad-text", "exp-1", "condition", "x" * 4001, 0),
        )
        for stmt_id, exp_id, section, text_value, position in invalid_statements:
            with pytest.raises((IntegrityError, DataError)), temp_engine.begin() as connection:
                connection.execute(
                    text(
                        'INSERT INTO explanation_statements (id, "explanationId", section, '
                        'text, position, "createdAt") VALUES '
                        "(:id, :exp, :section, :text, :position, :now)"
                    ),
                    {
                        "id": stmt_id,
                        "exp": exp_id,
                        "section": section,
                        "text": text_value,
                        "position": position,
                        "now": now,
                    },
                )
        invalid_citations = (
            # both sources set
            ("cit-bad", "stmt-1", "seg-exp", "med-exp", None, "quote", None, "en-NG", 1.0),
            # neither source set
            ("cit-bad", "stmt-1", None, None, None, "quote", None, None, None),
            # referenceField set with transcript source
            ("cit-bad", "stmt-1", "seg-exp", None, "uses", "quote", None, "en-NG", 1.0),
            # reference source without referenceField
            ("cit-bad", "stmt-1", None, "med-exp", None, "quote", None, None, None),
            # reference source with quoteLanguage / timestamp
            ("cit-bad", "stmt-1", None, "med-exp", "uses", "quote", None, "en-NG", 1.0),
            # start offset outside 0..600
            ("cit-bad", "stmt-1", "seg-exp", None, None, "quote", None, "en-NG", 601.0),
        )
        for values in invalid_citations:
            with pytest.raises((IntegrityError, DataError)), temp_engine.begin() as connection:
                connection.execute(
                    text(
                        'INSERT INTO explanation_citations (id, "statementId", "segmentId", '
                        '"medicineReferenceId", "referenceField", quote, "quoteTranslation", '
                        '"quoteLanguage", "createdAt", "quoteStartSeconds") VALUES '
                        "(:id, :stmt, :seg, :med, :field, :quote, :translation, "
                        ":lang, :now, :start)"
                    ),
                    {
                        "id": values[0],
                        "stmt": values[1],
                        "seg": values[2],
                        "med": values[3],
                        "field": values[4],
                        "quote": values[5],
                        "translation": values[6],
                        "lang": values[7],
                        "start": values[8],
                        "now": now,
                    },
                )

        # Downgrade 0005 removes the uniqueness constraint; duplicate insert is accepted.
        downgrade = run_command(
            [
                "uv",
                "run",
                "--directory",
                "server",
                "alembic",
                "downgrade",
                "0004_visit_extraction_queue",
            ],
            env=env,
            timeout=120,
        )
        assert downgrade.returncode == 0, f"{downgrade.stdout}\n{downgrade.stderr}"
        downgraded_constraints = {
            constraint["name"]
            for constraint in inspect(temp_engine).get_unique_constraints("explanations")
        }
        assert "uq_explanations_consultation_language" not in downgraded_constraints
        with temp_engine.begin() as connection:
            connection.execute(
                text(
                    'INSERT INTO explanations (id, "consultationId", language, status, '
                    '"createdAt", "updatedAt") VALUES (\'exp-dup\', \'c-exp\', \'en-NG\', '
                    "'pending', :now, :now)"
                ),
                {"now": now},
            )
            connection.execute(text("DELETE FROM explanations WHERE id = 'exp-dup'"))

        # Re-upgrade restores uniqueness.
        reupgrade = run_command(
            ["uv", "run", "--directory", "server", "alembic", "upgrade", "head"],
            env=env,
            timeout=120,
        )
        assert reupgrade.returncode == 0, f"{reupgrade.stdout}\n{reupgrade.stderr}"
        assert "uq_explanations_consultation_language" in {
            constraint["name"]
            for constraint in inspect(temp_engine).get_unique_constraints("explanations")
        }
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
        finally:
            admin.dispose()


def test_nfr003_explanation_latency_and_idempotent_queue_drain(
    live_server: LiveServer,
    database_engine: Engine,
) -> None:
    """NFR-003: summary-ready to explanation-ready within 4s p50 target on single fixture."""
    with httpx.Client(base_url=live_server.url, timeout=25) as client:
        flow = _create_flow(client, "RICH_SUMMARY")
        consultation_id = flow["consultation_id"]
        session_key = flow["session_key"]
        _wait_summary_ready(client, consultation_id, _session_headers(session_key))
        summary_ready = time.monotonic()
        ready = _wait_explanation_ready(
            client, consultation_id, _session_headers(session_key)
        )
        elapsed = time.monotonic() - summary_ready
        assert ready.status_code == 200 and ready.json()["statements"]
        print(
            f"NFR-003 summary-to-explanation latency: {elapsed:.3f}s "
            "(p50 target <= 4s, p95 <= 10s, p99 <= 15s)"
        )
        assert elapsed <= 4.0, (
            f"NFR-003 summary-to-explanation latency {elapsed:.2f}s exceeds p50 target 4s"
        )
        job_before = _explanation_job(database_engine, consultation_id)
        assert job_before is not None and job_before["status"] == "completed"
        statements_before = _statement_count(database_engine, consultation_id)
        citations_before = _citation_count(database_engine, consultation_id)
        assert statements_before > 0 and citations_before > 0

        # Re-running the explanation worker once (--once) is idempotent and changes nothing.
        drain = run_command(
            [
                "uv",
                "run",
                "--directory",
                "server",
                "python",
                "-m",
                "app.jobs.explanation",
                "--once",
            ],
            env=live_server.server_env,
            timeout=120,
        )
        assert drain.returncode == 0, f"{drain.stdout}\n{drain.stderr}"
        assert _explanation_job(database_engine, consultation_id) == job_before
        assert _statement_count(database_engine, consultation_id) == statements_before
        assert _citation_count(database_engine, consultation_id) == citations_before
        assert _explanation_row_count(database_engine, consultation_id) == 1