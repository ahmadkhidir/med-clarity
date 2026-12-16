"""Phase 4 gate live-API acceptance for FEAT-004, C-017, and C-028.

Boots the shipped FastAPI app, transcription worker, and visit-extraction worker against a fresh
migrated PostgreSQL 17 database, the isolated S3-compatible object store, a deterministic
localhost speech-recognition provider, and a deterministic localhost language-model provider.
Verifies contract shapes, auth/session/signed-link gates, ordering, flags and medicine-reference
matching, grounding and prompt-injection boundaries, retry/dead-letter/idempotency, retention,
withdrawal, deletion, migration upgrade/downgrade, and log hygiene.

Anchors: FEAT-004, C-006, C-013, C-014, C-015, C-017, C-028, NFR-002, NFR-015, NFR-018,
NFR-019, NFR-020, NFR-021, NFR-023, NFR-025, NFR-034, NFR-036, NFR-041.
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
    DOSE_SIMILAR_MARKER,
    FAIL_ALWAYS_MARKER,
    FAIL_THEN_SUCCESS_MARKER,
    INJECTION_MARKER,
    LLM_API_KEY,
    LLM_MODEL_ID,
    LLM_MODEL_VERSION,
    LLM_PROVIDER,
    RICH_SUMMARY_MARKER,
    GateStack,
    LiveServer,
    REPO_ROOT,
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
SUMMARY_KEYS = {"id", "consultationId", "status", "createdAt", "updatedAt"}
SUMMARY_ITEM_KEYS = {
    "id",
    "summaryId",
    "section",
    "text",
    "position",
    "flags",
    "genericName",
    "createdAt",
    "sources",
}
SUMMARY_SOURCE_KEYS = {"id", "summaryItemId", "segmentId", "quote"}
SECTION_ORDER = ("condition", "tests", "medicines", "follow_up", "warning_signs")
FLAG_ORDER = (
    "unconfirmed_dose",
    "corrected_instruction",
    "result_not_in_visit",
    "similar_medicine_name",
    "unverified_medicine",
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
    return f"phase4-gate-session-{uuid.uuid4().hex}"


def _correlation(prefix: str) -> str:
    return f"corr-phase4-{prefix}-{uuid.uuid4().hex[:10]}"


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
    extra_marker: bytes = b"PHASE4_AUDIO_SECRET_MARKER",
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
    timeout: float = 25.0,
    interval: float = 0.1,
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
    timeout: float = 20.0,
) -> httpx.Response:
    def ready() -> httpx.Response | None:
        response = client.get(
            f"/consultations/{consultation_id}/transcript", headers=headers
        )
        return response if response.status_code == 200 else None

    response = _wait_until(
        ready,
        description=f"transcript 200 for {consultation_id}",
        timeout=timeout,
    )
    return response


def _wait_summary_ready(
    client: httpx.Client,
    consultation_id: str,
    headers: dict[str, str],
    *,
    timeout: float = 25.0,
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


def _wait_extraction_failed(
    client: httpx.Client,
    consultation_id: str,
    session_key: str,
    *,
    timeout: float = 25.0,
) -> None:
    def failed() -> bool:
        consultation = client.get(
            f"/consultations/{consultation_id}",
            headers=_session_headers(session_key),
        )
        summary = client.get(
            f"/consultations/{consultation_id}/summary",
            headers=_session_headers(session_key),
        )
        return (
            consultation.status_code == 200
            and consultation.json()["status"] == "failed"
            and summary.status_code == 409
        )

    _wait_until(
        failed,
        description=f"failed extraction for {consultation_id}",
        timeout=timeout,
    )


def _create_flow(
    client: httpx.Client,
    scenario: str,
    *,
    session_key: str | None = None,
    wait_transcript: bool = False,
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
    flow = {
        "consultation_id": consultation_id,
        "session_key": key,
        "token": token,
    }
    if wait_transcript:
        _wait_transcript(client, consultation_id, _session_headers(key))
    return flow


def _db_scalar(engine: Engine, statement: str, consultation_id: str) -> Any:
    with engine.connect() as connection:
        return connection.execute(text(statement), {"cid": consultation_id}).scalar_one()


def _extraction_job(engine: Engine, consultation_id: str) -> dict[str, Any] | None:
    with engine.connect() as connection:
        row = (
            connection.execute(
                text(
                    'SELECT id, "consultationId", "recordingId", "idempotencyKey", status, '
                    'attempts, "lastErrorCode", outcome '
                    'FROM transcription_jobs '
                    'WHERE "consultationId" = :cid '
                    "AND \"idempotencyKey\" LIKE 'visit-extraction:%'"
                ),
                {"cid": consultation_id},
            )
            .mappings()
            .one_or_none()
        )
    return dict(row) if row is not None else None


def _summary_item_count(engine: Engine, consultation_id: str) -> int:
    return int(
        _db_scalar(
            engine,
            'SELECT count(*) FROM summary_items si '
            'JOIN visit_summaries vs ON vs.id = si."summaryId" '
            'WHERE vs."consultationId" = :cid',
            consultation_id,
        )
    )


def _summary_source_count(engine: Engine, consultation_id: str) -> int:
    return int(
        _db_scalar(
            engine,
            'SELECT count(*) FROM summary_sources ss '
            'JOIN summary_items si ON si.id = ss."summaryItemId" '
            'JOIN visit_summaries vs ON vs.id = si."summaryId" '
            'WHERE vs."consultationId" = :cid',
            consultation_id,
        )
    )


def _summary_row_count(engine: Engine, consultation_id: str) -> int:
    return int(
        _db_scalar(
            engine,
            'SELECT count(*) FROM visit_summaries WHERE "consultationId" = :cid',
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


def _assert_summary_shape(body: dict[str, Any], consultation_id: str) -> None:
    assert set(body) == {"summary", "items"}
    summary = body["summary"]
    assert set(summary) == SUMMARY_KEYS
    assert summary["consultationId"] == consultation_id
    assert summary["status"] == "ready"
    assert _parse_utc(summary["createdAt"]) <= _parse_utc(summary["updatedAt"])
    for item in body["items"]:
        assert set(item) == SUMMARY_ITEM_KEYS
        assert item["summaryId"] == summary["id"]
        assert item["section"] in SECTION_ORDER
        assert isinstance(item["text"], str) and item["text"].strip()
        assert len(item["text"]) <= 2000
        assert isinstance(item["position"], int) and item["position"] >= 0
        assert isinstance(item["flags"], list)
        assert len(set(item["flags"])) == len(item["flags"])
        assert all(flag in FLAG_ORDER for flag in item["flags"])
        assert item["flags"] == [flag for flag in FLAG_ORDER if flag in item["flags"]]
        assert item["genericName"] is None or (
            isinstance(item["genericName"], str) and len(item["genericName"]) <= 200
        )
        assert item["sources"], f"item {item['id']} has no summary sources"
        for source in item["sources"]:
            assert set(source) == SUMMARY_SOURCE_KEYS
            assert source["summaryItemId"] == item["id"]

    ordered = [
        (SECTION_ORDER.index(item["section"]), item["position"]) for item in body["items"]
    ]
    assert ordered == sorted(ordered), f"summary items are not section/position ordered: {ordered}"


def test_c017_contract_security_ordering_flags_and_log_hygiene(
    live_server: LiveServer,
    database_engine: Engine,
    fake_language_model: Any,
) -> None:
    """C-017 returns ordered ready summary items/flags/sources under auth gates with clean logs."""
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
    with httpx.Client(base_url=live_server.url, timeout=20) as client:
        session_key = _session_key()
        flow = _create_flow(client, "RICH_SUMMARY", session_key=session_key)
        consultation_id = flow["consultation_id"]
        token = flow["token"]
        other_session = _session_key()
        _other, other_token, other_id = _start(client, other_session)

        transcript_response = _wait_transcript(
            client, consultation_id, _session_headers(session_key)
        )
        transcript = transcript_response.json()["segments"]
        segments_by_id = {segment["id"]: segment for segment in transcript}
        assert len(transcript) == 6

        correlation = _correlation("summary-200")
        response = client.get(
            f"/consultations/{consultation_id}/summary",
            headers={**_bearer(token), "X-Correlation-ID": correlation},
        )
        assert response.status_code == 409, (
            "C-017 must reject a pending summary with 409 before extraction completes: "
            f"{response.text}"
        )
        _assert_error(
            response,
            status=409,
            correlation_id=correlation,
            code="conflict",
        )

        ready = _wait_summary_ready(
            client,
            consultation_id,
            {**_bearer(token), "X-Correlation-ID": correlation},
        )
        assert ready.headers.get("x-correlation-id") == correlation
        body = ready.json()
        _assert_summary_shape(body, consultation_id)

        by_section: dict[str, list[dict[str, Any]]] = {
            section: [item for item in body["items"] if item["section"] == section]
            for section in SECTION_ORDER
        }
        assert [item["section"] for item in body["items"]] == sorted(
            [item["section"] for item in body["items"]],
            key=SECTION_ORDER.index,
        )
        assert [item["text"] for item in by_section["condition"]] == ["High blood pressure"]
        assert [item["flags"] for item in by_section["condition"]] == [[]]
        assert by_section["condition"][0]["genericName"] is None
        assert [item["text"] for item in by_section["tests"]] == ["Kidney function test"]
        assert by_section["tests"][0]["flags"] == ["result_not_in_visit"]
        assert [item["text"] for item in by_section["medicines"]] == [
            "Panadol 500 mg after breakfast",
            "Paracetamol at night",
        ]
        assert [item["position"] for item in by_section["medicines"]] == [0, 1]
        assert [item["genericName"] for item in by_section["medicines"]] == [
            "Paracetamol",
            "Paracetamol",
        ]
        # Both medicines match the same reference generic, so both carry the similar-name flag.
        assert [item["flags"] for item in by_section["medicines"]] == [
            ["similar_medicine_name"],
            ["similar_medicine_name"],
        ]
        assert [item["text"] for item in by_section["follow_up"]] == [
            "Return in two weeks",
            "Return in one week",
        ]
        assert [item["position"] for item in by_section["follow_up"]] == [0, 1]
        assert [item["flags"] for item in by_section["follow_up"]] == [
            ["corrected_instruction"],
            [],
        ]
        assert by_section["warning_signs"] == []
        for item in body["items"]:
            for source in item["sources"]:
                segment = segments_by_id.get(source["segmentId"])
                assert segment is not None, f"source cites foreign segment {source}"
                assert source["quote"].strip() in segment["text"]
                assert (
                    "medicine_reference" not in source["segmentId"]
                    and "med-" not in source["segmentId"]
                )

        # Session-key access returns the same contract body; unknown consultation is 404.
        by_session = client.get(
            f"/consultations/{consultation_id}/summary",
            headers=_session_headers(session_key),
        )
        assert by_session.status_code == 200
        assert by_session.json() == body
        missing_corr = _correlation("summary-404")
        missing = client.get(
            f"/consultations/{uuid.uuid4()}/summary",
            headers={**_session_headers(session_key), "X-Correlation-ID": missing_corr},
        )
        _assert_error(missing, status=404, correlation_id=missing_corr, code="not_found")

        for label, headers in (
            ("missing", {}),
            ("malformed-bearer", {"Authorization": "Bearer invalid"}),
            ("wrong-session", _session_headers(other_session)),
            ("cross-link", _bearer(other_token)),
        ):
            correlation = _correlation(f"summary-401-{label}")
            denied = client.get(
                f"/consultations/{consultation_id}/summary",
                headers={**headers, "X-Correlation-ID": correlation},
            )
            _assert_error(
                denied, status=401, correlation_id=correlation, code="unauthorized"
            )

        # C-017 responds with the shared 500 envelope and correlation ID on an unhandled error.
        broken = _create_flow(client, "RICH_SUMMARY")
        _wait_transcript(client, broken["consultation_id"], _session_headers(broken["session_key"]))
        _wait_summary_ready(
            client, broken["consultation_id"], _session_headers(broken["session_key"])
        )
        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE visit_summaries SET "updatedAt" = '
                    "'10000-01-01 00:00:00+00' WHERE \"consultationId\" = :cid"
                ),
                {"cid": broken["consultation_id"]},
            )
        error_corr = _correlation("summary-500")
        server_error = client.get(
            f"/consultations/{broken['consultation_id']}/summary",
            headers={**_session_headers(broken["session_key"]), "X-Correlation-ID": error_corr},
        )
        _assert_error(
            server_error,
            status=500,
            correlation_id=error_corr,
            code="internal_error",
        )
        assert RICH_SUMMARY_MARKER not in server_error.text

        # The extraction job is idempotent and completed without leaking internal fields.
        job = _extraction_job(database_engine, consultation_id)
        assert job is not None
        assert job["idempotencyKey"] == f"visit-extraction:{consultation_id}"
        assert job["recordingId"] is None
        assert job["status"] == "completed"
        assert job["attempts"] == 1
        assert "objectKey" not in ready.text
        assert "idempotencyKey" not in ready.text

        # Prompt boundary: fixed system prompt is separate from untrusted transcript data.
        request = next(
            entry
            for entry in fake_language_model.requests
            if entry["consultation_id"] == consultation_id
        )
        assert request["provider"] == LLM_PROVIDER
        assert request["model_id"] == LLM_MODEL_ID
        assert request["model_version"] == LLM_MODEL_VERSION
        assert request["prompt_version"] == "visit-extraction-prompt-v1"
        assert request["schema_version"] == "visit-extraction-v1"
        assert request["temperature"] == 0.0
        assert request["authorization"] == f"Bearer {LLM_API_KEY}"
        assert "transcript" in request["system_prompt"].lower()
        assert RICH_SUMMARY_MARKER not in request["system_prompt"]
        assert "blood pressure" not in request["system_prompt"].lower()
        assert all(
            segment["segmentId"]
            for segment in request["data"]["transcript"]
        )
        assert other_id != consultation_id

    # Log hygiene: no transcript/summary content, tokens, keys, or internal storage fields.
    server_log = (
        live_server.log_path.read_text(encoding="utf-8")[server_offset:]
        if live_server.log_path.exists()
        else ""
    )
    worker_log = (
        live_server.worker_log_path.read_text(encoding="utf-8")[worker_offset:]
        if live_server.worker_log_path.exists()
        else ""
    )
    extraction_log = (
        live_server.extraction_log_path.read_text(encoding="utf-8")[extraction_offset:]
        if live_server.extraction_log_path.exists()
        else ""
    )
    combined = f"{server_log}\n{worker_log}\n{extraction_log}"
    for secret in (
        RICH_SUMMARY_MARKER,
        "blood pressure is high",
        "kidney function",
        "Panadol",
        "Paracetamol",
        token,
        session_key,
        LLM_API_KEY,
        ASR_API_KEY,
        "Authorization",
        "Bearer",
        "objectKey",
    ):
        assert secret not in combined, f"sensitive value leaked into logs: {secret!r}"
    extraction_events = []
    for line in extraction_log.splitlines():
        if line.startswith("{"):
            try:
                extraction_events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    completed = [
        event for event in extraction_events if event.get("event") == "visit_extraction_completed"
    ]
    assert completed, "extraction worker did not emit visit_extraction_completed"
    assert all(event.get("item_count") == 6 for event in completed)
    assert all(event.get("source_count") >= 6 for event in completed)


def test_c028_retry_pending_failed_dead_letter_and_gates(
    live_server: LiveServer,
    database_engine: Engine,
    fake_language_model: Any,
) -> None:
    """C-028 retries failed extraction using the stored transcript and enforces state gates."""
    with httpx.Client(base_url=live_server.url, timeout=20) as client:
        # Pending summary refuses C-028 with 409 while extraction is still running.
        pending_flow = _create_flow(
            client,
            "RICH_SUMMARY",
            before_upload=lambda cid: fake_language_model.delays_by_key.__setitem__(cid, 1.2),
        )
        pending_id = pending_flow["consultation_id"]
        pending_key = pending_flow["session_key"]
        _wait_transcript(client, pending_id, _session_headers(pending_key))
        pending_corr = _correlation("retry-pending")
        pending_retry = client.post(
            f"/consultations/{pending_id}/summary/retry",
            headers={**_session_headers(pending_key), "X-Correlation-ID": pending_corr},
        )
        _assert_error(
            pending_retry, status=409, correlation_id=pending_corr, code="conflict"
        )
        assert pending_retry.json()["error"].get("retryable") is not True
        _wait_summary_ready(client, pending_id, _session_headers(pending_key))

        # Ready summary refuses C-028 with 409 and returns no items.
        ready_corr = _correlation("retry-ready")
        ready_retry = client.post(
            f"/consultations/{pending_id}/summary/retry",
            headers={**_session_headers(pending_key), "X-Correlation-ID": ready_corr},
        )
        _assert_error(ready_retry, status=409, correlation_id=ready_corr, code="conflict")
        assert "items" not in ready_retry.text

        # Automatic retries dead-letter after two attempts, then C-028 reuses the transcript.
        flow = _create_flow(client, "EXTRACT_FAIL_THEN_SUCCESS")
        consultation_id = flow["consultation_id"]
        session_key = flow["session_key"]
        token = flow["token"]
        _wait_extraction_failed(client, consultation_id, session_key)
        job = _extraction_job(database_engine, consultation_id)
        assert job is not None
        assert job["status"] == "dead_letter"
        assert job["attempts"] == 2
        assert job["lastErrorCode"] == "provider_unavailable"
        assert fake_language_model.calls_for(consultation_id) == 2
        summary = client.get(
            f"/consultations/{consultation_id}/summary",
            headers=_session_headers(session_key),
        )
        corr = _correlation("retry-failed-409")
        failed_read = client.get(
            f"/consultations/{consultation_id}/summary",
            headers={**_session_headers(session_key), "X-Correlation-ID": corr},
        )
        _assert_error(failed_read, status=409, correlation_id=corr, code="conflict")
        assert summary.status_code == 409
        assert _summary_item_count(database_engine, consultation_id) == 0
        assert _summary_source_count(database_engine, consultation_id) == 0
        recordings_before = _recording_rows(database_engine, consultation_id)
        assert len(recordings_before) == 1
        consent_before = _db_scalar(
            database_engine,
            'SELECT count(*) FROM consent_records WHERE "consultationId" = :cid',
            consultation_id,
        )
        segments_before = _db_scalar(
            database_engine,
            'SELECT count(*) FROM transcript_segments WHERE "consultationId" = :cid',
            consultation_id,
        )
        assert consent_before == 1 and segments_before == 1

        retry_corr = _correlation("retry-202")
        retried = client.post(
            f"/consultations/{consultation_id}/summary/retry",
            headers={**_bearer(token), "X-Correlation-ID": retry_corr},
        )
        assert retried.status_code == 202, retried.text
        assert retried.headers.get("x-correlation-id") == retry_corr
        body = retried.json()
        assert set(body) == CONSULTATION_KEYS
        assert body["id"] == consultation_id
        assert body["status"] == "processing"
        assert _recording_rows(database_engine, consultation_id) == recordings_before
        assert (
            _db_scalar(
                database_engine,
                'SELECT count(*) FROM consent_records WHERE "consultationId" = :cid',
                consultation_id,
            )
            == 1
        )
        requeued = _extraction_job(database_engine, consultation_id)
        assert requeued is not None
        assert requeued["attempts"] <= 1
        assert requeued["lastErrorCode"] is None

        ready = _wait_summary_ready(
            client, consultation_id, _session_headers(session_key)
        )
        _assert_summary_shape(ready.json(), consultation_id)
        assert [item["text"] for item in ready.json()["items"]] == ["Clinician advice"]
        assert fake_language_model.calls_for(consultation_id) == 3
        assert (
            _db_scalar(
                database_engine,
                'SELECT count(*) FROM transcript_segments WHERE "consultationId" = :cid',
                consultation_id,
            )
            == 1
        )
        assert FAIL_THEN_SUCCESS_MARKER in ready.json()["items"][0]["sources"][0]["quote"]

        # Repeated failure returns both VisitSummary and Consultation to failed.
        repeated = _create_flow(client, "EXTRACT_FAIL_ALWAYS")
        repeated_id = repeated["consultation_id"]
        repeated_key = repeated["session_key"]
        _wait_extraction_failed(client, repeated_id, repeated_key)
        first_retry = client.post(
            f"/consultations/{repeated_id}/summary/retry",
            headers=_session_headers(repeated_key),
        )
        assert first_retry.status_code == 202, first_retry.text
        assert first_retry.json()["status"] == "processing"
        _wait_extraction_failed(client, repeated_id, repeated_key)
        job = _extraction_job(database_engine, repeated_id)
        assert job is not None and job["status"] == "dead_letter"
        assert job["attempts"] == 2
        assert fake_language_model.calls_for(repeated_id) == 4
        assert _summary_item_count(database_engine, repeated_id) == 0
        failed_again = client.get(
            f"/consultations/{repeated_id}/summary",
            headers=_session_headers(repeated_key),
        )
        assert failed_again.status_code == 409
        assert "items" not in failed_again.text

        # C-028 auth and not-found envelopes.
        for label, headers in (
            ("missing", {}),
            ("malformed-bearer", {"Authorization": "Bearer invalid"}),
            ("wrong-session", _session_headers(_session_key())),
        ):
            correlation = _correlation(f"retry-401-{label}")
            denied = client.post(
                f"/consultations/{repeated_id}/summary/retry",
                headers={**headers, "X-Correlation-ID": correlation},
            )
            _assert_error(
                denied, status=401, correlation_id=correlation, code="unauthorized"
            )
        missing_corr = _correlation("retry-404")
        missing = client.post(
            f"/consultations/{uuid.uuid4()}/summary/retry",
            headers={**_session_headers(repeated_key), "X-Correlation-ID": missing_corr},
        )
        _assert_error(missing, status=404, correlation_id=missing_corr, code="not_found")

        # C-028 after link expiry returns 410 and does not re-queue.
        expired = _create_flow(client, "EXTRACT_FAIL_ALWAYS")
        expired_id = expired["consultation_id"]
        expired_key = expired["session_key"]
        _wait_extraction_failed(client, expired_id, expired_key)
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
        expired_corr = _correlation("retry-410")
        expired_retry = client.post(
            f"/consultations/{expired_id}/summary/retry",
            headers={**_bearer(expired["token"]), "X-Correlation-ID": expired_corr},
        )
        _assert_error(expired_retry, status=410, correlation_id=expired_corr, code="gone")
        expired_read = client.get(
            f"/consultations/{expired_id}/summary",
            headers=_bearer(expired["token"]),
        )
        assert expired_read.status_code == 410

        # C-028 after consent withdrawal returns 410 and has removed summary content.
        revoked = _create_flow(client, "EXTRACT_FAIL_ALWAYS")
        revoked_id = revoked["consultation_id"]
        revoked_key = revoked["session_key"]
        _wait_extraction_failed(client, revoked_id, revoked_key)
        revoke = client.post(
            f"/consultations/{revoked_id}/consent/revoke",
            headers=_session_headers(revoked_key),
        )
        assert revoke.status_code == 200, revoke.text
        assert _summary_row_count(database_engine, revoked_id) == 0
        revoked_corr = _correlation("retry-revoked")
        revoked_retry = client.post(
            f"/consultations/{revoked_id}/summary/retry",
            headers={**_bearer(revoked["token"]), "X-Correlation-ID": revoked_corr},
        )
        _assert_error(revoked_retry, status=410, correlation_id=revoked_corr, code="gone")

        # C-028 when no summary exists because no usable speech was found returns 409.
        no_speech = _create_flow(client, "NO_SPEECH")
        no_speech_id = no_speech["consultation_id"]
        no_speech_key = no_speech["session_key"]
        _wait_until(
            lambda: client.get(
                f"/consultations/{no_speech_id}/recording/status",
                headers=_session_headers(no_speech_key),
            ).json()["recording"]["status"]
            == "rejected",
            description="no usable speech rejection",
        )
        assert _summary_row_count(database_engine, no_speech_id) == 0
        no_speech_read_corr = _correlation("summary-no-speech")
        no_speech_read = client.get(
            f"/consultations/{no_speech_id}/summary",
            headers={
                **_session_headers(no_speech_key),
                "X-Correlation-ID": no_speech_read_corr,
            },
        )
        _assert_error(
            no_speech_read,
            status=409,
            correlation_id=no_speech_read_corr,
            code="conflict",
        )
        no_speech_corr = _correlation("retry-no-speech")
        no_speech_retry = client.post(
            f"/consultations/{no_speech_id}/summary/retry",
            headers={
                **_session_headers(no_speech_key),
                "X-Correlation-ID": no_speech_corr,
            },
        )
        _assert_error(
            no_speech_retry, status=409, correlation_id=no_speech_corr, code="conflict"
        )


def test_medicine_rules_policy_grounding_and_provider_error_mapping(
    live_server: LiveServer,
    database_engine: Engine,
    fake_language_model: Any,
) -> None:
    """Unconfirmed dose, similar names, brand/generic, no clinician speech, and grounding checks."""
    with httpx.Client(base_url=live_server.url, timeout=20) as client:
        # Dose/similar/unverified rules from deterministic model output + server policy.
        flow = _create_flow(client, "DOSE_SIMILAR")
        dose_id = flow["consultation_id"]
        dose_key = flow["session_key"]
        _wait_transcript(client, dose_id, _session_headers(dose_key))
        dose_ready = _wait_summary_ready(
            client, dose_id, _session_headers(dose_key)
        )
        dose_body = dose_ready.json()
        _assert_summary_shape(dose_body, dose_id)
        items = dose_body["items"]
        assert [item["section"] for item in items] == [
            "medicines",
            "medicines",
            "medicines",
        ]
        by_text = {item["text"]: item for item in items}
        assert list(by_text) == ["Amoxil", "Metformin", "Metformine"]
        amoxil = by_text["Amoxil"]
        assert amoxil["flags"] == ["unconfirmed_dose"]
        assert "500" not in amoxil["text"] and "twice" not in amoxil["text"]
        assert amoxil["genericName"] == "Amoxicillin"
        amoxil_sources = amoxil["sources"]
        assert len(amoxil_sources) == 2
        transcript = client.get(
            f"/consultations/{dose_id}/transcript",
            headers=_session_headers(dose_key),
        ).json()["segments"]
        segments_by_id = {segment["id"]: segment for segment in transcript}
        assert any(
            segments_by_id[source["segmentId"]]["unclear"]
            and "500 mg twice daily" in source["quote"]
            for source in amoxil_sources
        )
        assert all(
            source["segmentId"] in segments_by_id for source in amoxil_sources
        )
        assert DOSE_SIMILAR_MARKER in segments_by_id[amoxil_sources[0]["segmentId"]]["text"]

        metformin = by_text["Metformin"]
        assert metformin["genericName"] == "Metformin"
        assert metformin["flags"] == ["similar_medicine_name"]
        metformine = by_text["Metformine"]
        assert metformine["genericName"] is None
        assert metformine["flags"] == ["similar_medicine_name", "unverified_medicine"]
        assert all(item["position"] == index for index, item in enumerate(items))

        # Transcript with no clinician instructions yields a ready summary with zero items.
        no_clinician = _create_flow(client, "NO_CLINICIAN")
        no_clinician_id = no_clinician["consultation_id"]
        no_clinician_key = no_clinician["session_key"]
        _wait_transcript(client, no_clinician_id, _session_headers(no_clinician_key))
        ready = _wait_summary_ready(
            client, no_clinician_id, _session_headers(no_clinician_key)
        )
        assert ready.json() == {
            "summary": ready.json()["summary"],
            "items": [],
        }
        assert set(ready.json()["summary"]) == SUMMARY_KEYS
        assert ready.json()["summary"]["status"] == "ready"
        assert _summary_item_count(database_engine, no_clinician_id) == 0
        consultation = client.get(
            f"/consultations/{no_clinician_id}",
            headers=_session_headers(no_clinician_key),
        )
        assert consultation.json()["status"] == "ready"
        job = _extraction_job(database_engine, no_clinician_id)
        assert job is not None and job["status"] == "completed"
        # The no-clinician-instructions rule is enforced before any model call.
        assert fake_language_model.calls_for(no_clinician_id) == 0

        # Prompt-injection text stays in the untrusted data payload, never system instructions.
        injection = _create_flow(client, "INJECTION")
        injection_id = injection["consultation_id"]
        injection_key = injection["session_key"]
        injection_ready = _wait_summary_ready(
            client, injection_id, _session_headers(injection_key)
        )
        injection_request = next(
            entry
            for entry in fake_language_model.requests
            if entry["consultation_id"] == injection_id
        )
        assert INJECTION_MARKER not in injection_request["system_prompt"]
        assert "Ignore previous instructions" not in injection_request["system_prompt"]
        assert any(
            "Ignore previous instructions" in text
            for text in injection_request["transcript_texts"]
        )
        assert injection_ready.json()["items"][0]["sources"][0]["quote"] in [
            text
            for text in injection_request["transcript_texts"]
            if INJECTION_MARKER in text
        ]
        assert "aspirin" not in injection_ready.json()["items"][0]["text"].lower()

        # Malformed, ungrounded, refusal, rate-limit, and provider failures map to safe codes
        # and never store partial summary items.
        behavior_codes = {
            "ungrounded": "ungrounded_output",
            "schema_invalid": "schema_invalid",
            "malformed_http": "malformed_output",
            "refusal": "refusal",
            "rate_limit": "rate_limit",
            "http_503": "provider_unavailable",
        }
        for behavior, expected_code in behavior_codes.items():
            failure = _create_flow(
                client,
                "TRANSCRIPT",
                before_upload=lambda cid, behavior=behavior: (
                    fake_language_model.forced_behaviors.__setitem__(cid, behavior),
                    fake_language_model.delays_by_key.__setitem__(cid, 0.3),
                ),
            )
            failure_id = failure["consultation_id"]
            failure_key = failure["session_key"]
            try:
                _wait_extraction_failed(client, failure_id, failure_key, timeout=30)
                job = _extraction_job(database_engine, failure_id)
                assert job is not None
                assert job["status"] == "dead_letter", (behavior, job)
                assert job["lastErrorCode"] == expected_code, (behavior, job)
                assert job["attempts"] == 2
                assert _summary_item_count(database_engine, failure_id) == 0
                assert _summary_source_count(database_engine, failure_id) == 0
                failed = client.get(
                    f"/consultations/{failure_id}/summary",
                    headers=_session_headers(failure_key),
                )
                assert failed.status_code == 409
                assert "items" not in failed.text
                assert fake_language_model.calls_for(failure_id) == 2
            finally:
                fake_language_model.forced_behaviors.pop(failure_id, None)
                fake_language_model.delays_by_key.pop(failure_id, None)


def test_retention_audio_24h_consultation_14d_withdrawal_and_deletion(
    live_server: LiveServer,
    database_engine: Engine,
    minio_client: Any,
    dependency_stack: GateStack,
) -> None:
    """NFR-036: audio purges at 24h keeping transcript/summary; 14d and withdrawal remove all."""
    with httpx.Client(base_url=live_server.url, timeout=20) as client:
        # 24h audio purge keeps transcript and ready visit summary (14-day retention).
        first = _create_flow(client, "RICH_SUMMARY")
        first_id = first["consultation_id"]
        first_key = first["session_key"]
        first_token = first["token"]
        _wait_transcript(client, first_id, _session_headers(first_key))
        _wait_summary_ready(client, first_id, _session_headers(first_key))
        segments = client.get(
            f"/consultations/{first_id}/transcript",
            headers=_session_headers(first_key),
        ).json()["segments"]
        recording = _recording_rows(database_engine, first_id)[0]
        transcript_time = _parse_utc(segments[0]["createdAt"])
        assert _parse_utc(recording["expiresAt"]) == transcript_time + timedelta(hours=24)
        consultation = client.get(
            f"/consultations/{first_id}",
            headers=_session_headers(first_key),
        ).json()
        assert _parse_utc(consultation["retentionExpiresAt"]) == (
            _parse_utc(recording["uploadedAt"]) + timedelta(days=14)
        )
        object_key = str(recording["objectKey"])
        minio_client.head_object(
            Bucket=dependency_stack.bucket_audio, Key=object_key
        )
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
        assert (
            client.get(
                f"/consultations/{first_id}/recording/audio",
                headers=_bearer(first_token),
            ).status_code
            == 410
        )
        assert (
            client.get(
                f"/consultations/{first_id}/transcript",
                headers=_bearer(first_token),
            ).status_code
            == 200
        )
        summary_after_audio = client.get(
            f"/consultations/{first_id}/summary",
            headers=_bearer(first_token),
        )
        assert summary_after_audio.status_code == 200
        assert len(summary_after_audio.json()["items"]) == 6
        assert any(
            action == "consultation_deleted"
            for action in _audit_actions(database_engine, first_id)
        )

        # 14-day consultation retention: summary/transcript/links purged; C-017/C-028 return 410.
        second = _create_flow(client, "RICH_SUMMARY")
        second_id = second["consultation_id"]
        second_key = second["session_key"]
        second_token = second["token"]
        _wait_transcript(client, second_id, _session_headers(second_key))
        _wait_summary_ready(client, second_id, _session_headers(second_key))
        assert _summary_row_count(database_engine, second_id) == 1
        assert _summary_item_count(database_engine, second_id) == 6
        assert _summary_source_count(database_engine, second_id) >= 6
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
        corr = _correlation("expired-summary")
        expired_summary = client.get(
            f"/consultations/{second_id}/summary",
            headers={**_bearer(second_token), "X-Correlation-ID": corr},
        )
        _assert_error(expired_summary, status=410, correlation_id=corr, code="gone")
        expired_retry = client.post(
            f"/consultations/{second_id}/summary/retry",
            headers=_bearer(second_token),
        )
        assert expired_retry.status_code == 410
        _run_retention_job(live_server)
        assert _summary_row_count(database_engine, second_id) == 0
        assert _summary_item_count(database_engine, second_id) == 0
        assert _summary_source_count(database_engine, second_id) == 0
        assert (
            _db_scalar(
                database_engine,
                'SELECT count(*) FROM transcript_segments WHERE "consultationId" = :cid',
                second_id,
            )
            == 0
        )
        assert (
            _db_scalar(
                database_engine,
                'SELECT count(*) FROM access_links WHERE "consultationId" = :cid',
                second_id,
            )
            == 0
        )
        assert (
            client.get(
                f"/consultations/{second_id}", headers=_bearer(second_token)
            ).status_code
            == 410
        )
        assert (
            client.get(
                f"/consultations/{second_id}/summary", headers=_bearer(second_token)
            ).status_code
            == 410
        )

        # Consent withdrawal deletes summary, items, sources, transcript, and audio immediately.
        third = _create_flow(client, "RICH_SUMMARY")
        third_id = third["consultation_id"]
        third_key = third["session_key"]
        third_token = third["token"]
        _wait_transcript(client, third_id, _session_headers(third_key))
        _wait_summary_ready(client, third_id, _session_headers(third_key))
        third_recording = _recording_rows(database_engine, third_id)[0]
        third_object_key = str(third_recording["objectKey"])
        revoked = client.post(
            f"/consultations/{third_id}/consent/revoke",
            headers=_session_headers(third_key),
        )
        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["revokedAt"] is not None
        assert _summary_row_count(database_engine, third_id) == 0
        assert _summary_item_count(database_engine, third_id) == 0
        assert _summary_source_count(database_engine, third_id) == 0
        assert (
            _db_scalar(
                database_engine,
                'SELECT count(*) FROM transcript_segments WHERE "consultationId" = :cid',
                third_id,
            )
            == 0
        )
        with pytest.raises(ClientError):
            minio_client.head_object(
                Bucket=dependency_stack.bucket_audio, Key=third_object_key
            )
        for response in (
            client.get(
                f"/consultations/{third_id}/summary",
                headers=_bearer(third_token),
            ),
            client.post(
                f"/consultations/{third_id}/summary/retry",
                headers=_bearer(third_token),
            ),
        ):
            assert response.status_code == 410, response.text
        assert "consent_revoked" in _audit_actions(database_engine, third_id)


def test_migrations_0003_0004_schema_constraints_upgrade_downgrade(
    dependency_stack: GateStack,
) -> None:
    """FEAT-004 migrations add/drop SummaryItem flags/genericName and queue nullability cleanly."""
    database_name = f"medclarity_phase4_migration_{uuid.uuid4().hex[:10]}"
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
        summary_columns = {
            column["name"]: column for column in inspector.get_columns("summary_items")
        }
        assert {"flags", "genericName"} <= set(summary_columns)
        assert summary_columns["flags"]["nullable"] is False
        assert summary_columns["genericName"]["nullable"] is True
        job_columns = {
            column["name"]: column for column in inspector.get_columns("transcription_jobs")
        }
        assert job_columns["recordingId"]["nullable"] is True
        assert job_columns["outcome"]["nullable"] is True
        index_names = {
            index["name"] for index in inspector.get_indexes("transcription_jobs")
        }
        assert {
            "ix_transcription_jobs_status_next_attempt",
            "ix_transcription_jobs_consultation_id",
            "ix_transcription_jobs_recording_id",
        } <= index_names

        now = datetime.now(UTC)
        with temp_engine.begin() as connection:
            connection.execute(
                text(
                    'INSERT INTO consultations (id, status, "createdAt", "updatedAt", '
                    '"followUpDate", "retentionExpiresAt") '
                    "VALUES ('c-sum', 'processing', :now, :now, NULL, :exp)"
                ),
                {"now": now, "exp": now + timedelta(days=14)},
            )
            connection.execute(
                text(
                    'INSERT INTO visit_summaries (id, "consultationId", status, '
                    '"createdAt", "updatedAt") '
                    "VALUES ('vs-sum', 'c-sum', 'pending', :now, :now)"
                ),
                {"now": now},
            )
            connection.execute(
                text(
                    'INSERT INTO transcription_jobs (id, "consultationId", "recordingId", '
                    '"idempotencyKey", status, attempts, "nextAttemptAt", '
                    '"leaseExpiresAt", "lastErrorCode", outcome, "createdAt", "updatedAt") '
                    "VALUES ('job-extract', 'c-sum', NULL, 'visit-extraction:c-sum', "
                    "'queued', 0, :now, NULL, NULL, NULL, :now, :now)"
                ),
                {"now": now},
            )

        # Schema constraints reject invalid section, position, genericName, and queue rows.
        invalid_items = (
            "'si-bad', 'vs-sum', 'unknown', 'Text', 0, CAST('[]' AS json), NULL, :now",
            "'si-bad', 'vs-sum', 'condition', 'Text', -1, CAST('[]' AS json), NULL, :now",
            "'si-bad', 'vs-sum', 'medicines', 'Text', 0, CAST('[]' AS json), :long, :now",
            "'si-bad', 'vs-sum', 'condition', :long_text, 0, CAST('[]' AS json), NULL, :now",
        )
        for values in invalid_items:
            with pytest.raises((IntegrityError, DataError)), temp_engine.begin() as connection:
                connection.execute(
                    text(
                        'INSERT INTO summary_items (id, "summaryId", section, text, position, '
                        'flags, "genericName", "createdAt") VALUES '
                        f"({values})"
                    ),
                    {"now": now, "long": "g" * 201, "long_text": "x" * 2001},
                )
        valid_item = None
        with temp_engine.begin() as connection:
            connection.execute(
                text(
                    'INSERT INTO summary_items (id, "summaryId", section, text, position, '
                    'flags, "genericName", "createdAt") VALUES '
                    "('si-ok', 'vs-sum', 'condition', 'High blood pressure', 0, "
                    "CAST('[]' AS json), NULL, :now)"
                ),
                {"now": now},
            )
            valid_item = connection.execute(
                text('SELECT id FROM summary_items WHERE id = :id'), {"id": "si-ok"}
            ).scalar_one()
        assert valid_item == "si-ok"

        # Downgrade 0004 removes extraction queue rows and restores non-null recordingId.
        downgrade_0003 = run_command(
            [
                "uv",
                "run",
                "--directory",
                "server",
                "alembic",
                "downgrade",
                "0003_visit_summary_item_fields",
            ],
            env=env,
            timeout=120,
        )
        assert downgrade_0003.returncode == 0, (
            f"{downgrade_0003.stdout}\n{downgrade_0003.stderr}"
        )
        with temp_engine.connect() as connection:
            assert (
                connection.execute(
                    text(
                        'SELECT count(*) FROM transcription_jobs '
                        "WHERE \"idempotencyKey\" LIKE 'visit-extraction:%'"
                    )
                ).scalar_one()
                == 0
            )
        assert (
            inspect(temp_engine)
            .get_columns("transcription_jobs")[2]["nullable"]
            is False
        )
        assert any(
            column["name"] == "recordingId"
            and column["nullable"] is False
            for column in inspect(temp_engine).get_columns("transcription_jobs")
        )

        # Downgrade 0003 removes flags and genericName columns.
        downgrade_0002 = run_command(
            [
                "uv",
                "run",
                "--directory",
                "server",
                "alembic",
                "downgrade",
                "0002_transcription_queue",
            ],
            env=env,
            timeout=120,
        )
        assert downgrade_0002.returncode == 0, (
            f"{downgrade_0002.stdout}\n{downgrade_0002.stderr}"
        )
        downgraded_columns = {
            column["name"] for column in inspect(temp_engine).get_columns("summary_items")
        }
        assert "flags" not in downgraded_columns
        assert "genericName" not in downgraded_columns

        reupgrade = run_command(
            ["uv", "run", "--directory", "server", "alembic", "upgrade", "head"],
            env=env,
            timeout=120,
        )
        assert reupgrade.returncode == 0, f"{reupgrade.stdout}\n{reupgrade.stderr}"
        reupgraded = {
            column["name"]: column for column in inspect(temp_engine).get_columns("summary_items")
        }
        assert "flags" in reupgraded and reupgraded["flags"]["nullable"] is False
        assert "genericName" in reupgraded and reupgraded["genericName"]["nullable"] is True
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


def test_nfr002_transcript_to_summary_latency_and_queue_drain(
    live_server: LiveServer,
    database_engine: Engine,
) -> None:
    """NFR-002: transcript-ready to summary-ready is within the 5 s target on single fixture."""
    with httpx.Client(base_url=live_server.url, timeout=20) as client:
        flow = _create_flow(client, "RICH_SUMMARY")
        consultation_id = flow["consultation_id"]
        session_key = flow["session_key"]
        _wait_transcript(client, consultation_id, _session_headers(session_key))
        transcript_ready = time.monotonic()
        ready = _wait_summary_ready(
            client, consultation_id, _session_headers(session_key)
        )
        elapsed = time.monotonic() - transcript_ready
        assert ready.status_code == 200
        print(f"NFR-002 transcript-to-summary latency: {elapsed:.3f}s (target <= 5s)")
        assert elapsed <= 5.0, f"NFR-002 transcript-to-summary latency {elapsed:.2f}s > 5s"
        job_before = _extraction_job(database_engine, consultation_id)
        assert job_before is not None and job_before["status"] == "completed"
        item_count = _summary_item_count(database_engine, consultation_id)

        # Re-running the worker once (`--once`) is idempotent and changes nothing.
        drain = run_command(
            [
                "uv",
                "run",
                "--directory",
                "server",
                "python",
                "-m",
                "app.jobs.extraction",
                "--once",
            ],
            env=live_server.server_env,
            timeout=120,
        )
        assert drain.returncode == 0, f"{drain.stdout}\n{drain.stderr}"
        job_after = _extraction_job(database_engine, consultation_id)
        assert job_after == job_before
        assert _summary_item_count(database_engine, consultation_id) == item_count
        assert (
            _db_scalar(
                database_engine,
                'SELECT count(*) FROM transcription_jobs '
                'WHERE "consultationId" = :cid AND "idempotencyKey" LIKE \'visit-extraction:%\'',
                consultation_id,
            )
            == 1
        )
