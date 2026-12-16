"""Phase 3 gate live-API acceptance for FEAT-003, C-012/C-015/C-016.

Runs the shipped FastAPI server and transcription worker against a fresh migrated PostgreSQL 17
database, the isolated S3-compatible object store, and a deterministic localhost speech provider.
Verifies contract shapes, auth/link/session gates, ordering and clarity policy, no-speech
replacement, provider-failure retry/dead-letter limits, retention/withdrawal/expiry semantics,
log hygiene, and the queue migration up/down path.

Anchors: FEAT-003, C-012, C-015, C-016, NFR-001, NFR-015, NFR-018, NFR-019, NFR-020, NFR-021,
NFR-024, NFR-035, NFR-036.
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
    ASR_LANGUAGE,
    ASR_MODEL_ID,
    ASR_MODEL_VERSION,
    ASR_PROVIDER,
    REPO_ROOT,
    TRANSCRIPT_MARKER,
    GateStack,
    LiveServer,
    run_command,
)
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import IntegrityError

CONSULTATION_KEYS = {
    "id",
    "status",
    "createdAt",
    "updatedAt",
    "followUpDate",
    "retentionExpiresAt",
}
RECORDING_KEYS = {
    "id",
    "status",
    "durationSeconds",
    "mimeType",
    "sizeBytes",
    "rejectionReason",
    "uploadedAt",
    "expiresAt",
}
TRANSCRIPT_KEYS = {
    "id",
    "consultationId",
    "recordingId",
    "speaker",
    "startSeconds",
    "endSeconds",
    "text",
    "confidence",
    "unclear",
    "createdAt",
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
AUDIO_SECRET_MARKER = b"PATIENT_AUDIO_SECRET_MARKER_BYTES"


def _session_key() -> str:
    return f"gate-session-{uuid.uuid4().hex}"


def _correlation(prefix: str) -> str:
    return f"corr-phase3-{prefix}-{uuid.uuid4().hex[:10]}"


def _parse_utc(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(value)
    assert parsed.tzinfo is not None, f"timestamp is not timezone-aware: {value!r}"
    assert parsed.utcoffset() == timedelta(0), f"timestamp is not UTC: {value!r}"
    return parsed.astimezone(UTC)


def _make_wav(
    *,
    seconds: float = 8.0,
    amplitude: float = 12000.0,
    sample_rate: int = 8000,
    scenario: str = "TRANSCRIPT",
    extra_marker: bytes = AUDIO_SECRET_MARKER,
) -> bytes:
    """Build an audible mono WAV with a trailing scenario marker for the fake ASR provider."""
    frame_count = max(1, int(seconds * sample_rate))
    frames = bytearray()
    for index in range(frame_count):
        if amplitude <= 0:
            sample = 0
        else:
            sample = int(amplitude * math.sin(2 * math.pi * 440 * index / sample_rate))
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
    assert response.headers.get("x-correlation-id") == correlation_id, (
        f"expected correlation header {correlation_id!r}, "
        f"got {response.headers.get('x-correlation-id')!r}"
    )
    payload = response.json()
    assert set(payload) == {"error"}, f"unexpected error envelope keys: {payload}"
    error = payload["error"]
    assert isinstance(error, dict)
    assert set(error) <= {"code", "message", "correlationId", "retryable"}
    assert error["code"] == code, f"expected error code {code!r}, got {error}"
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
    assert isinstance(body["accessToken"], str) and body["accessToken"]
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
    client: httpx.Client, consultation_id: str, session_key: str, *, method: str = "screen"
) -> None:
    patient = client.post(
        f"/consultations/{consultation_id}/consent/patient",
        headers=_session_headers(session_key),
    )
    assert patient.status_code == 200, patient.text
    clinician = client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=_session_headers(session_key),
        json={"approved": True, "method": method},
    )
    assert clinician.status_code == 200, clinician.text


def _upload(
    client: httpx.Client,
    consultation_id: str,
    headers: dict[str, str],
    *,
    scenario: str = "TRANSCRIPT",
    data: bytes | None = None,
    duration_seconds: int | str = 8,
    mime_type: str = "audio/wav",
    filename: str = "visit.wav",
    correlation_id: str | None = None,
) -> httpx.Response:
    request_headers = dict(headers)
    if correlation_id:
        request_headers["X-Correlation-ID"] = correlation_id
    payload = _make_wav(scenario=scenario) if data is None else data
    return client.post(
        f"/consultations/{consultation_id}/recording",
        headers=request_headers,
        data={
            "durationSeconds": str(duration_seconds),
            "mimeType": mime_type,
        },
        files={"file": (filename, payload, mime_type)},
    )


def _wait_until(
    predicate: Callable[[], Any],
    *,
    description: str,
    timeout: float = 20.0,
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
) -> tuple[httpx.Response, float]:
    started = time.monotonic()

    def ready() -> httpx.Response | None:
        response = client.get(
            f"/consultations/{consultation_id}/transcript", headers=headers
        )
        return response if response.status_code == 200 else None

    response = _wait_until(
        ready, description=f"transcript 200 for {consultation_id}", timeout=timeout
    )
    return response, time.monotonic() - started


def _recording_row(engine: Engine, consultation_id: str) -> dict[str, Any]:
    with engine.connect() as connection:
        row = (
            connection.execute(
                text(
                    'SELECT id, "consultationId", "objectKey", "durationSeconds", "mimeType", '
                    '"sizeBytes", status, "rejectionReason", "uploadedAt", "expiresAt" '
                    'FROM recordings WHERE "consultationId" = :cid'
                ),
                {"cid": consultation_id},
            )
            .mappings()
            .one_or_none()
        )
    assert row is not None, f"no recording for {consultation_id}"
    return dict(row)


def _recording_rows(engine: Engine, consultation_id: str) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                text(
                    'SELECT id, "consultationId", "objectKey", status, "rejectionReason", '
                    '"uploadedAt", "expiresAt" FROM recordings WHERE "consultationId" = :cid'
                ),
                {"cid": consultation_id},
            ).mappings()
        ]


def _job_row(engine: Engine, consultation_id: str) -> dict[str, Any] | None:
    with engine.connect() as connection:
        row = (
            connection.execute(
                text(
                    'SELECT id, "consultationId", "recordingId", "idempotencyKey", status, '
                    'attempts, "nextAttemptAt", "leaseExpiresAt", "lastErrorCode", outcome '
                    'FROM transcription_jobs WHERE "consultationId" = :cid'
                ),
                {"cid": consultation_id},
            )
            .mappings()
            .one_or_none()
        )
    return dict(row) if row is not None else None


def _segment_rows(engine: Engine, consultation_id: str) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                text(
                    'SELECT id, "consultationId", "recordingId", speaker, "startSeconds", '
                    '"endSeconds", text, confidence, unclear, "createdAt" '
                    'FROM transcript_segments WHERE "consultationId" = :cid '
                    'ORDER BY "startSeconds" ASC'
                ),
                {"cid": consultation_id},
            ).mappings()
        ]


def _consultation_row(engine: Engine, consultation_id: str) -> dict[str, Any]:
    with engine.connect() as connection:
        row = (
            connection.execute(
                text(
                    'SELECT id, status, "createdAt", "updatedAt", "retentionExpiresAt" '
                    "FROM consultations WHERE id = :cid"
                ),
                {"cid": consultation_id},
            )
            .mappings()
            .one_or_none()
        )
    assert row is not None, f"no consultation row for {consultation_id}"
    return dict(row)


def _object_keys(minio_client: Any, bucket: str, consultation_id: str) -> list[str]:
    response = minio_client.list_objects_v2(
        Bucket=bucket, Prefix=f"audio/{consultation_id}/"
    )
    return [str(item["Key"]) for item in response.get("Contents", [])]


def _created_transcript(
    client: httpx.Client,
    engine: Engine,
    *,
    scenario: str = "TRANSCRIPT",
) -> dict[str, Any]:
    session_key = _session_key()
    _body, token, consultation_id = _start(client, session_key)
    _dual_consent(client, consultation_id, session_key)
    upload = _upload(client, consultation_id, _session_headers(session_key), scenario=scenario)
    assert upload.status_code == 201, upload.text
    assert upload.json()["recording"]["status"] == "accepted"
    response, elapsed = _wait_transcript(
        client, consultation_id, _session_headers(session_key)
    )
    assert response.status_code == 200
    return {
        "session_key": session_key,
        "token": token,
        "consultation_id": consultation_id,
        "upload": upload,
        "transcript": response,
        "elapsed": elapsed,
    }


def _run_retention_job(live_server: LiveServer) -> None:
    script = REPO_ROOT / "infra" / "deploy" / "scripts" / "run-retention-job.py"
    completed = run_command(
        ["uv", "run", "--directory", "server", "python", str(script)],
        env=live_server.server_env,
        timeout=120,
    )
    assert completed.returncode == 0, (
        "Retention job failed:\n"
        f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
    )


def _audit_events(engine: Engine, consultation_id: str) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                text(
                    'SELECT "actorRole", action, "targetType", "targetId" '
                    'FROM audit_events WHERE "consultationId" = :cid ORDER BY "occurredAt" ASC'
                ),
                {"cid": consultation_id},
            ).mappings()
        ]



def test_c006_consultation_read_required_for_consultation_chat(
    live_server: LiveServer,
    database_engine: Engine,
) -> None:
    """C-006: Consultation Chat boots from GET /consultations/{id} with exact Consultation shape."""
    with httpx.Client(base_url=live_server.url, timeout=20) as client:
        session_key = _session_key()
        other_session = _session_key()
        _body, token, consultation_id = _start(client, session_key)
        _other_body, other_token, other_id = _start(client, other_session)

        by_link = client.get(
            f"/consultations/{consultation_id}",
            headers=_bearer(token, correlation_id=_correlation("c006-link")),
        )
        assert by_link.status_code == 200, (
            f"GET /consultations/{{id}} (C-006) expected 200, got "
            f"{by_link.status_code}: {by_link.text}"
        )
        body = by_link.json()
        assert set(body) == CONSULTATION_KEYS
        assert body["id"] == consultation_id
        assert body["status"] == "consent_pending"

        by_session = client.get(
            f"/consultations/{consultation_id}",
            headers=_session_headers(session_key),
        )
        assert by_session.status_code == 200, by_session.text
        assert by_session.json() == body

        for label, headers in (
            ("missing", {}),
            ("malformed-bearer", {"Authorization": "Bearer invalid"}),
            ("wrong-session", _session_headers(other_session)),
            ("cross-link", _bearer(other_token)),
        ):
            correlation = _correlation(f"c006-401-{label}")
            denied = client.get(
                f"/consultations/{consultation_id}",
                headers={**headers, "X-Correlation-ID": correlation},
            )
            _assert_error(
                denied, status=401, correlation_id=correlation, code="unauthorized"
            )

        correlation = _correlation("c006-404")
        missing = client.get(
            f"/consultations/{uuid.uuid4()}",
            headers={**_session_headers(session_key), "X-Correlation-ID": correlation},
        )
        _assert_error(missing, status=404, correlation_id=correlation, code="not_found")

        _dual_consent(client, consultation_id, session_key)
        upload = _upload(client, consultation_id, _bearer(token), scenario="SLOW_TRANSCRIPT")
        assert upload.status_code == 201
        processing = client.get(
            f"/consultations/{consultation_id}", headers=_bearer(token)
        )
        assert processing.status_code == 200
        assert processing.json()["status"] == "processing"
        _wait_transcript(client, consultation_id, _bearer(token))

        revoked = client.post(
            f"/consultations/{consultation_id}/consent/revoke",
            headers=_session_headers(session_key),
        )
        assert revoked.status_code == 200
        correlation = _correlation("c006-410")
        gone = client.get(
            f"/consultations/{consultation_id}",
            headers={**_bearer(token), "X-Correlation-ID": correlation},
        )
        _assert_error(gone, status=410, correlation_id=correlation, code="gone")
        assert other_id != consultation_id

def test_c015_transcript_contract_order_clarity_auth_and_log_hygiene(
    live_server: LiveServer,
    database_engine: Engine,
    minio_client: Any,
    dependency_stack: GateStack,
    fake_speech_provider: Any,
) -> None:
    """C-015: ordered normalized segments, auth/link/session gates, and no content leakage."""
    server_log_offset = (
        live_server.log_path.stat().st_size if live_server.log_path.exists() else 0
    )
    worker_log_offset = (
        live_server.worker_log_path.stat().st_size
        if live_server.worker_log_path.exists()
        else 0
    )
    with httpx.Client(base_url=live_server.url, timeout=20) as client:
        session_key = _session_key()
        other_session = _session_key()
        _body, token, consultation_id = _start(client, session_key)
        _other_body, other_token, other_id = _start(client, other_session)
        _dual_consent(client, consultation_id, session_key, method="spoken")

        upload_started = time.monotonic()
        correlation = _correlation("upload")
        upload = _upload(
            client,
            consultation_id,
            _session_headers(session_key),
            scenario="TRANSCRIPT",
            correlation_id=correlation,
        )
        assert upload.status_code == 201, upload.text
        assert upload.headers.get("x-correlation-id") == correlation
        recording = upload.json()["recording"]
        assert set(recording) == RECORDING_KEYS
        assert recording["status"] == "accepted"
        assert "objectKey" not in upload.text

        transcript_correlation = _correlation("transcript-200")
        response = _wait_transcript(
            client,
            consultation_id,
            {**_session_headers(session_key), "X-Correlation-ID": transcript_correlation},
        )[0]
        # NFR-001: a short local synthetic recording is ready well inside the 45 s p50 target.
        total_elapsed = time.monotonic() - upload_started
        assert total_elapsed < 45.0, f"NFR-001 queue latency {total_elapsed:.2f}s exceeded 45s"
        assert response.status_code == 200
        assert response.headers.get("x-correlation-id") == transcript_correlation
        body = response.json()
        assert set(body) == {"segments"}
        segments = body["segments"]
        assert len(segments) == 4
        assert all(set(segment) == TRANSCRIPT_KEYS for segment in segments)
        assert [segment["startSeconds"] for segment in segments] == [1.5, 3.5, 6.0, 7.5]
        assert all(segment["consultationId"] == consultation_id for segment in segments)
        assert all(segment["recordingId"] == recording["id"] for segment in segments)
        assert all(segment["speaker"] in {"clinician", "patient", "unclear"} for segment in segments)
        assert all(0.0 <= segment["confidence"] <= 1.0 for segment in segments)

        clear, unclear, overlap, empty = segments
        assert clear["speaker"] == "clinician"
        assert clear["text"] == "Take one tablet after breakfast."
        assert clear["confidence"] == 0.91
        assert clear["unclear"] is False

        assert unclear["speaker"] == "patient"
        assert unclear["confidence"] == 0.52
        assert unclear["unclear"] is True
        assert "should I take the other one at night?" in unclear["text"]
        assert TRANSCRIPT_MARKER in unclear["text"]

        assert overlap["speaker"] == "unclear"
        assert overlap["confidence"] == 0.95
        assert overlap["unclear"] is True
        assert overlap["text"] == "Both of us spoke together."

        assert empty["text"] == ""
        assert empty["confidence"] == 0.9

        with database_engine.connect() as connection:
            stored = dict(
                connection.execute(
                    text(
                        'SELECT "objectKey", status, "uploadedAt", "expiresAt" '
                        'FROM recordings WHERE "consultationId" = :cid'
                    ),
                    {"cid": consultation_id},
                )
                .mappings()
                .one()
            )
        object_key = str(stored["objectKey"])
        assert object_key not in response.text
        assert "objectKey" not in response.text

        # Signed-link, session-key, and both-credential access return the same transcript.
        via_session = client.get(
            f"/consultations/{consultation_id}/transcript",
            headers=_session_headers(session_key),
        )
        via_bearer = client.get(
            f"/consultations/{consultation_id}/transcript", headers=_bearer(token)
        )
        assert via_session.status_code == 200
        assert via_bearer.status_code == 200
        assert via_session.json() == body
        assert via_bearer.json() == body

        # NFR-018: stored audio is encrypted at rest with SSE-S3 AES-256 in the local stack.
        head = minio_client.head_object(
            Bucket=dependency_stack.bucket_audio, Key=object_key
        )
        assert head.get("ServerSideEncryption") == "AES256", head

        # NFR-001/NFR-035 persistence state: transcribed, expires 24h after transcript, one job.
        assert stored["status"] == "transcribed"
        segment_rows = _segment_rows(database_engine, consultation_id)
        assert len(segment_rows) == 4
        segment_created_at = _parse_utc(segment_rows[0]["createdAt"])
        assert _parse_utc(stored["expiresAt"]) == segment_created_at + timedelta(hours=24)
        consultation = _consultation_row(database_engine, consultation_id)
        assert consultation["status"] == "processing"
        assert _parse_utc(consultation["retentionExpiresAt"]) == (
            _parse_utc(stored["uploadedAt"]) + timedelta(days=14)
        )
        job = _job_row(database_engine, consultation_id)
        assert job is not None
        assert job["status"] == "completed"
        assert job["outcome"] == "transcribed"
        assert job["attempts"] == 1
        assert job["idempotencyKey"] == f"transcription:{recording['id']}"
        with database_engine.connect() as connection:
            assert (
                connection.execute(
                    text(
                        'SELECT count(*) FROM transcription_jobs WHERE "consultationId" = :cid'
                    ),
                    {"cid": consultation_id},
                ).scalar_one()
                == 1
            )

        # The provider request carried pinned model settings, the audio, and the idempotency key.
        provider_requests = [
            request
            for request in fake_speech_provider.requests
            if request["idempotency_key"] == f"transcription:{recording['id']}"
        ]
        assert len(provider_requests) == 1
        provider_request = provider_requests[0]
        assert provider_request["provider"] == ASR_PROVIDER
        assert provider_request["model_id"] == ASR_MODEL_ID
        assert provider_request["model_version"] == ASR_MODEL_VERSION
        assert provider_request["language"] == ASR_LANGUAGE
        assert provider_request["temperature"] == "0"
        assert provider_request["authorization"] == f"Bearer {ASR_API_KEY}"
        assert "multipart/form-data" in str(provider_request["content_type"])

        # Re-running the completed idempotency key does not duplicate segments.
        time.sleep(0.4)
        assert len(_segment_rows(database_engine, consultation_id)) == 4

        # Auth/session/link scope gates.
        for label, headers in (
            ("missing", {}),
            ("malformed-bearer", {"Authorization": "Bearer invalid"}),
            ("wrong-session", _session_headers(other_session)),
            ("cross-link", _bearer(other_token)),
            ("malformed-session", {"X-Session-Key": "bad key"}),
        ):
            correlation = _correlation(f"transcript-401-{label}")
            auth_response = client.get(
                f"/consultations/{consultation_id}/transcript",
                headers={**headers, "X-Correlation-ID": correlation},
            )
            _assert_error(
                auth_response,
                status=401,
                correlation_id=correlation,
                code="unauthorized",
            )

        correlation = _correlation("transcript-404")
        missing = client.get(
            f"/consultations/{uuid.uuid4()}/transcript",
            headers={**_session_headers(session_key), "X-Correlation-ID": correlation},
        )
        _assert_error(missing, status=404, correlation_id=correlation, code="not_found")

        # A pending transcription reports 409 with retryable false and no transcript content.
        pending_session = _session_key()
        _pb, _pt, pending_id = _start(client, pending_session)
        _dual_consent(client, pending_id, pending_session)
        pending_upload = _upload(
            client, pending_id, _session_headers(pending_session), scenario="SLOW_TRANSCRIPT"
        )
        assert pending_upload.status_code == 201
        correlation = _correlation("transcript-409-pending")
        pending = client.get(
            f"/consultations/{pending_id}/transcript",
            headers={**_session_headers(pending_session), "X-Correlation-ID": correlation},
        )
        pending_error = _assert_error(
            pending, status=409, correlation_id=correlation, code="conflict"
        )
        assert pending_error.get("retryable") is False
        _wait_transcript(client, pending_id, _session_headers(pending_session))

        # An unhandled server error returns the shared safe 500 envelope and correlation ID.
        broken = _created_transcript(client, database_engine)
        broken_id = broken["consultation_id"]
        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE transcript_segments SET "createdAt" = '
                    "'10000-01-01 00:00:00+00' WHERE \"consultationId\" = :cid"
                ),
                {"cid": broken_id},
            )
        correlation = _correlation("transcript-500")
        server_error = client.get(
            f"/consultations/{broken_id}/transcript",
            headers={
                **_session_headers(broken["session_key"]),
                "X-Correlation-ID": correlation,
            },
        )
        _assert_error(
            server_error,
            status=500,
            correlation_id=correlation,
            code="internal_error",
        )
        assert TRANSCRIPT_MARKER not in server_error.text
        assert "objectKey" not in server_error.text

    # Log hygiene: neither server nor worker logs may carry transcript/audio/token content.
    server_log = (
        live_server.log_path.read_text(encoding="utf-8")[server_log_offset:]
        if live_server.log_path.exists()
        else ""
    )
    worker_log = (
        live_server.worker_log_path.read_text(encoding="utf-8")[worker_log_offset:]
        if live_server.worker_log_path.exists()
        else ""
    )
    combined = f"{server_log}\n{worker_log}"
    for secret in (
        TRANSCRIPT_MARKER,
        AUDIO_SECRET_MARKER.decode("ascii", errors="ignore"),
        object_key,
        token,
        session_key,
        ASR_API_KEY,
        "Authorization",
        "Bearer",
    ):
        assert secret not in combined, f"sensitive value leaked into logs: {secret!r}"

    server_events = []
    worker_events = []
    for line in server_log.splitlines():
        if line.startswith("{"):
            try:
                server_events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    for line in worker_log.splitlines():
        if line.startswith("{"):
            try:
                worker_events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    completed = [
        event for event in worker_events if event.get("event") == "transcription_completed"
    ]
    assert completed, "worker did not emit transcription_completed"
    assert all(event.get("correlation_id") for event in completed)
    assert all("segment_count" in event for event in completed)
    assert all("text" not in event and "object_key" not in event for event in completed)
    assert any(
        event.get("event") == "http_request"
        and event.get("route") == "/consultations/{consultationId}/transcript"
        and event.get("status_code") == 200
        for event in server_events
    )
    assert other_id != consultation_id


def test_c016_retry_dead_letter_limits_and_no_speech_replacement(
    live_server: LiveServer,
    database_engine: Engine,
    minio_client: Any,
    dependency_stack: GateStack,
) -> None:
    """C-015/C-016: provider failure retry, dead-letter limits, refusals, and replacement."""
    with httpx.Client(base_url=live_server.url, timeout=20) as client:
        session_key = _session_key()
        other_session = _session_key()
        _body, token, consultation_id = _start(client, session_key)
        _other_body, other_token, other_id = _start(client, other_session)
        _dual_consent(client, consultation_id, session_key)

        upload = _upload(
            client,
            consultation_id,
            _session_headers(session_key),
            scenario="FAIL_THEN_SUCCESS",
        )
        assert upload.status_code == 201, upload.text
        recording = upload.json()["recording"]
        assert recording["status"] == "accepted"

        def dead_letter() -> dict[str, Any] | None:
            job = _job_row(database_engine, consultation_id)
            if job is not None and job["status"] == "dead_letter":
                return job
            return None

        job = _wait_until(dead_letter, description="dead-lettered transcription job")
        assert job["attempts"] == 3
        assert job["lastErrorCode"] == "provider_unavailable"
        stored = _recording_row(database_engine, consultation_id)
        assert stored["status"] == "accepted"
        assert _object_keys(minio_client, dependency_stack.bucket_audio, consultation_id)
        assert _consultation_row(database_engine, consultation_id)["status"] == "failed"

        correlation = _correlation("transcript-409-retryable")
        failed_read = client.get(
            f"/consultations/{consultation_id}/transcript",
            headers={**_session_headers(session_key), "X-Correlation-ID": correlation},
        )
        failed_error = _assert_error(
            failed_read, status=409, correlation_id=correlation, code="conflict"
        )
        assert failed_error.get("retryable") is True
        assert TRANSCRIPT_MARKER not in failed_read.text
        assert "objectKey" not in failed_read.text

        # Retry auth and scope gates.
        for label, headers in (
            ("missing", {}),
            ("wrong-session", _session_headers(other_session)),
            ("cross-link", _bearer(other_token)),
        ):
            correlation = _correlation(f"retry-401-{label}")
            denied = client.post(
                f"/consultations/{consultation_id}/transcription/retry",
                headers={**headers, "X-Correlation-ID": correlation},
            )
            _assert_error(
                denied, status=401, correlation_id=correlation, code="unauthorized"
            )
        correlation = _correlation("retry-404")
        unknown = client.post(
            f"/consultations/{uuid.uuid4()}/transcription/retry",
            headers={**_session_headers(session_key), "X-Correlation-ID": correlation},
        )
        _assert_error(unknown, status=404, correlation_id=correlation, code="not_found")

        correlation = _correlation("retry-202")
        retried = client.post(
            f"/consultations/{consultation_id}/transcription/retry",
            headers={**_bearer(token), "X-Correlation-ID": correlation},
        )
        assert retried.status_code == 202, retried.text
        assert retried.headers.get("x-correlation-id") == correlation
        retried_body = retried.json()
        assert set(retried_body) == CONSULTATION_KEYS
        assert retried_body["id"] == consultation_id
        assert retried_body["status"] == "processing"

        transcript, _elapsed = _wait_transcript(
            client, consultation_id, _session_headers(session_key)
        )
        segments = transcript.json()["segments"]
        assert len(segments) == 4
        assert all(segment["recordingId"] == recording["id"] for segment in segments)
        completed_job = _job_row(database_engine, consultation_id)
        assert completed_job is not None
        assert completed_job["status"] == "completed"
        assert completed_job["outcome"] == "transcribed"
        assert completed_job["attempts"] == 1
        time.sleep(0.4)
        assert len(_segment_rows(database_engine, consultation_id)) == 4

        after_complete = client.post(
            f"/consultations/{consultation_id}/transcription/retry",
            headers=_session_headers(session_key),
        )
        assert after_complete.status_code == 409
        assert transcript.json()["segments"] == segments

        # Retro is refused while transcription is already processing.
        processing_session = _session_key()
        _pb, _pt, processing_id = _start(client, processing_session)
        _dual_consent(client, processing_id, processing_session)
        slow = _upload(
            client,
            processing_id,
            _session_headers(processing_session),
            scenario="SLOW_TRANSCRIPT",
        )
        assert slow.status_code == 201
        correlation = _correlation("retry-409-processing")
        while_processing = client.post(
            f"/consultations/{processing_id}/transcription/retry",
            headers={
                **_session_headers(processing_session),
                "X-Correlation-ID": correlation,
            },
        )
        _assert_error(
            while_processing, status=409, correlation_id=correlation, code="conflict"
        )
        _wait_transcript(client, processing_id, _session_headers(processing_session))

        # Once the 24h audio-retention window passes, provider-failure retry is refused.
        expired_session = _session_key()
        _eb, _et, expired_id = _start(client, expired_session)
        _dual_consent(client, expired_id, expired_session)
        expired_upload = _upload(
            client,
            expired_id,
            _session_headers(expired_session),
            scenario="FAIL_THEN_SUCCESS",
        )
        assert expired_upload.status_code == 201
        _wait_until(
            lambda: (
                job
                if (job := _job_row(database_engine, expired_id)) is not None
                and job["status"] == "dead_letter"
                else None
            ),
            description="second dead-lettered job",
        )
        stale = datetime.now(UTC) - timedelta(hours=25)
        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE recordings SET "uploadedAt" = :stale, "expiresAt" = :stale '
                    'WHERE "consultationId" = :cid'
                ),
                {"cid": expired_id, "stale": stale},
            )
        correlation = _correlation("transcript-409-audio-expired")
        expired_read = client.get(
            f"/consultations/{expired_id}/transcript",
            headers={**_session_headers(expired_session), "X-Correlation-ID": correlation},
        )
        expired_error = _assert_error(
            expired_read, status=409, correlation_id=correlation, code="conflict"
        )
        assert expired_error.get("retryable") is False
        correlation = _correlation("retry-409-audio-expired")
        expired_retry = client.post(
            f"/consultations/{expired_id}/transcription/retry",
            headers={**_session_headers(expired_session), "X-Correlation-ID": correlation},
        )
        _assert_error(
            expired_retry, status=409, correlation_id=correlation, code="conflict"
        )
        still_dead = _job_row(database_engine, expired_id)
        assert still_dead is not None and still_dead["status"] == "dead_letter"

        # Settled no-usable-speech fallback: rejected no_speech, audio deleted, no transcript,
        # no retry, and replacement on the same consultation with the same consent/link.
        speech_session = _session_key()
        _sb, speech_token, speech_id = _start(client, speech_session)
        _dual_consent(client, speech_id, speech_session)
        no_speech_upload = _upload(
            client,
            speech_id,
            _session_headers(speech_session),
            scenario="NO_SPEECH",
        )
        assert no_speech_upload.status_code == 201
        rejected = no_speech_upload.json()["recording"]
        assert rejected["status"] == "accepted"
        old_object_key = _recording_row(database_engine, speech_id)["objectKey"]

        def rejected_no_speech() -> dict[str, Any] | None:
            row = _recording_row(database_engine, speech_id)
            return row if row["status"] == "rejected" else None

        rejected_row = _wait_until(
            rejected_no_speech, description="no_speech rejected recording"
        )
        assert rejected_row["rejectionReason"] == "no_speech"
        assert rejected_row["id"] == rejected["id"]
        assert _object_keys(minio_client, dependency_stack.bucket_audio, speech_id) == []
        with pytest.raises(ClientError):
            minio_client.head_object(
                Bucket=dependency_stack.bucket_audio, Key=str(old_object_key)
            )
        assert _segment_rows(database_engine, speech_id) == []
        with database_engine.connect() as connection:
            assert (
                connection.execute(
                    text('SELECT count(*) FROM explanations WHERE "consultationId" = :cid'),
                    {"cid": speech_id},
                ).scalar_one()
                == 0
            )
        assert _consultation_row(database_engine, speech_id)["status"] == "recording"
        rejected_time = datetime.now(UTC)
        assert abs(_parse_utc(rejected_row["expiresAt"]) - rejected_time) < timedelta(seconds=20)

        correlation = _correlation("transcript-409-no-speech")
        no_speech_read = client.get(
            f"/consultations/{speech_id}/transcript",
            headers={**_session_headers(speech_session), "X-Correlation-ID": correlation},
        )
        no_speech_error = _assert_error(
            no_speech_read, status=409, correlation_id=correlation, code="conflict"
        )
        assert no_speech_error.get("retryable") is False
        assert "segments" not in no_speech_read.text
        correlation = _correlation("retry-409-no-speech")
        no_speech_retry = client.post(
            f"/consultations/{speech_id}/transcription/retry",
            headers={**_session_headers(speech_session), "X-Correlation-ID": correlation},
        )
        _assert_error(
            no_speech_retry, status=409, correlation_id=correlation, code="conflict"
        )

        replacement_started = time.monotonic()
        replacement = _upload(
            client,
            speech_id,
            _bearer(speech_token),
            scenario="TRANSCRIPT",
        )
        assert replacement.status_code == 201, replacement.text
        replacement_recording = replacement.json()["recording"]
        assert replacement_recording["status"] == "accepted"
        assert replacement_recording["id"] != rejected["id"]
        assert replacement_recording["rejectionReason"] is None
        assert len(_recording_rows(database_engine, speech_id)) == 1
        new_row = _recording_row(database_engine, speech_id)
        assert new_row["id"] == replacement_recording["id"]
        assert _object_keys(minio_client, dependency_stack.bucket_audio, speech_id) == [
            str(new_row["objectKey"])
        ]
        consultation_after = _consultation_row(database_engine, speech_id)
        assert consultation_after["status"] == "processing"
        new_retention = _parse_utc(consultation_after["retentionExpiresAt"])
        assert abs(
            new_retention
            - (_parse_utc(new_row["uploadedAt"]) + timedelta(days=14))
        ) < timedelta(seconds=2)
        assert new_retention > rejected_time
        with database_engine.connect() as connection:
            link = dict(
                connection.execute(
                    text(
                        'SELECT "expiresAt", "revokedAt" FROM access_links '
                        'WHERE "consultationId" = :cid'
                    ),
                    {"cid": speech_id},
                )
                .mappings()
                .one()
            )
        assert _parse_utc(link["expiresAt"]) == new_retention
        assert link["revokedAt"] is None
        with database_engine.connect() as connection:
            jobs = [
                dict(row)
                for row in connection.execute(
                    text(
                        'SELECT "recordingId", status FROM transcription_jobs '
                        'WHERE "consultationId" = :cid'
                    ),
                    {"cid": speech_id},
                ).mappings()
            ]
        assert len(jobs) == 1
        assert jobs[0]["recordingId"] == replacement_recording["id"]
        assert jobs[0]["status"] in {"queued", "processing", "completed"}

        replacement_transcript, _elapsed = _wait_transcript(
            client, speech_id, _bearer(speech_token)
        )
        replacement_job = _job_row(database_engine, speech_id)
        assert replacement_job is not None
        assert replacement_job["status"] == "completed"
        assert replacement_job["outcome"] == "transcribed"
        replacement_segments = replacement_transcript.json()["segments"]
        assert len(replacement_segments) == 4
        assert all(
            segment["recordingId"] == replacement_recording["id"]
            for segment in replacement_segments
        )
        assert time.monotonic() - replacement_started < 45.0
        duplicate = _upload(client, speech_id, _bearer(speech_token))
        assert duplicate.status_code == 409
        assert len(_recording_rows(database_engine, speech_id)) == 1

        # Consent revoked while awaiting a replacement: no further recording is accepted.
        revoke_session = _session_key()
        _rb, revoke_token, revoke_id = _start(client, revoke_session)
        _dual_consent(client, revoke_id, revoke_session)
        no_speech_two = _upload(
            client,
            revoke_id,
            _session_headers(revoke_session),
            scenario="NO_SPEECH",
        )
        assert no_speech_two.status_code == 201
        _wait_until(
            lambda: (
                row
                if (row := _recording_row(database_engine, revoke_id))["status"] == "rejected"
                else None
            ),
            description="second no-speech rejection",
        )
        revoked = client.post(
            f"/consultations/{revoke_id}/consent/revoke",
            headers=_session_headers(revoke_session),
        )
        assert revoked.status_code == 200, revoked.text
        correlation = _correlation("replacement-410-revoked")
        refused_replacement = _upload(
            client,
            revoke_id,
            _bearer(revoke_token),
            correlation_id=correlation,
        )
        _assert_error(
            refused_replacement, status=410, correlation_id=correlation, code="gone"
        )
        assert len(_recording_rows(database_engine, revoke_id)) == 1
        assert other_id != consultation_id


def test_retention_audio_24h_and_consultation_14d_purge(
    live_server: LiveServer,
    database_engine: Engine,
    minio_client: Any,
    dependency_stack: GateStack,
) -> None:
    """NFR-035/036: 24h audio purge keeps transcript; 14d purge removes content and access."""
    with httpx.Client(base_url=live_server.url, timeout=20) as client:
        # 24-hour audio retention after transcript: audio purged, transcript kept.
        first = _created_transcript(client, database_engine)
        first_id = first["consultation_id"]
        first_recording = _recording_row(database_engine, first_id)
        first_key = str(first_recording["objectKey"])
        first_segments = _segment_rows(database_engine, first_id)
        transcript_time = _parse_utc(first_segments[0]["createdAt"])
        assert _parse_utc(first_recording["expiresAt"]) == transcript_time + timedelta(hours=24)
        consultation = _consultation_row(database_engine, first_id)
        assert _parse_utc(consultation["retentionExpiresAt"]) == (
            _parse_utc(first_recording["uploadedAt"]) + timedelta(days=14)
        )
        assert first_key in _object_keys(
            minio_client, dependency_stack.bucket_audio, first_id
        )

        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE recordings SET "expiresAt" = :past WHERE "consultationId" = :cid'
                ),
                {"cid": first_id, "past": datetime.now(UTC) - timedelta(minutes=1)},
            )
        _run_retention_job(live_server)

        assert _recording_row(database_engine, first_id)["status"] == "deleted"
        assert _object_keys(minio_client, dependency_stack.bucket_audio, first_id) == []
        with pytest.raises(ClientError):
            minio_client.head_object(
                Bucket=dependency_stack.bucket_audio, Key=first_key
            )
        assert len(_segment_rows(database_engine, first_id)) == 4
        audio_expired = client.get(
            f"/consultations/{first_id}/recording/audio",
            headers=_bearer(first["token"]),
        )
        assert audio_expired.status_code == 410
        transcript_kept = client.get(
            f"/consultations/{first_id}/transcript",
            headers=_bearer(first["token"]),
        )
        assert transcript_kept.status_code == 200
        assert len(transcript_kept.json()["segments"]) == 4
        events_after_first_run = _audit_events(database_engine, first_id)
        assert any(
            event["action"] == "consultation_deleted"
            and event["actorRole"] == "system"
            and event["targetType"] == "consultation"
            and event["targetId"] == first_id
            for event in events_after_first_run
        )
        _run_retention_job(live_server)
        assert _audit_events(database_engine, first_id) == events_after_first_run
        # 14-day consultation retention: content, links, audio purged; expired link stays 410.
        second = _created_transcript(client, database_engine)
        second_id = second["consultation_id"]
        second_key = str(_recording_row(database_engine, second_id)["objectKey"])
        past = datetime.now(UTC) - timedelta(minutes=1)
        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE consultations SET "retentionExpiresAt" = :past WHERE id = :cid'
                ),
                {"cid": second_id, "past": past},
            )
            connection.execute(
                text(
                    'UPDATE access_links SET "expiresAt" = :past WHERE "consultationId" = :cid'
                ),
                {"cid": second_id, "past": past},
            )
        before_purge = client.get(
            f"/consultations/{second_id}/transcript", headers=_bearer(second["token"])
        )
        assert before_purge.status_code == 410, before_purge.text

        _run_retention_job(live_server)
        assert _consultation_row(database_engine, second_id)["status"] == "deleted"
        assert _recording_row(database_engine, second_id)["status"] == "deleted"
        assert _segment_rows(database_engine, second_id) == []
        assert _object_keys(minio_client, dependency_stack.bucket_audio, second_id) == []
        with pytest.raises(ClientError):
            minio_client.head_object(
                Bucket=dependency_stack.bucket_audio, Key=second_key
            )
        with database_engine.connect() as connection:
            link_count = connection.execute(
                text('SELECT count(*) FROM access_links WHERE "consultationId" = :cid'),
                {"cid": second_id},
            ).scalar_one()
        assert link_count == 0
        assert any(
            event["action"] == "consultation_deleted"
            and event["actorRole"] == "system"
            and event["targetType"] == "consultation"
            for event in _audit_events(database_engine, second_id)
        )
        # C-006/C-015 require an expired link to return 410 so the client shows Expired, even
        # after the hourly retention job has purged expired AccessLink rows.
        after_purge = client.get(
            f"/consultations/{second_id}/transcript", headers=_bearer(second["token"])
        )
        assert after_purge.status_code == 410, (
            f"expected expired link after retention purge to return 410, "
            f"got {after_purge.status_code}: {after_purge.text}"
        )
        _assert_error(
            after_purge,
            status=410,
            correlation_id=after_purge.headers.get("x-correlation-id", ""),
            code="gone",
        )


def test_consent_withdrawal_deletes_content_immediately(
    live_server: LiveServer,
    database_engine: Engine,
    minio_client: Any,
    dependency_stack: GateStack,
) -> None:
    """NFR-035/036: consent withdrawal removes audio, transcript, and access immediately."""
    with httpx.Client(base_url=live_server.url, timeout=20) as client:
        # Consent withdrawal removes audio and transcript immediately and revokes the link.
        third = _created_transcript(client, database_engine)
        third_id = third["consultation_id"]
        third_key = str(_recording_row(database_engine, third_id)["objectKey"])
        assert len(_segment_rows(database_engine, third_id)) == 4
        correlation = _correlation("revoke")
        revoked = client.post(
            f"/consultations/{third_id}/consent/revoke",
            headers={**_session_headers(third["session_key"]), "X-Correlation-ID": correlation},
        )
        assert revoked.status_code == 200, revoked.text
        assert revoked.headers.get("x-correlation-id") == correlation
        assert revoked.json()["revokedAt"] is not None
        assert _consultation_row(database_engine, third_id)["status"] == "deleted"
        assert _recording_row(database_engine, third_id)["status"] == "deleted"
        assert _segment_rows(database_engine, third_id) == []
        assert _object_keys(minio_client, dependency_stack.bucket_audio, third_id) == []
        with pytest.raises(ClientError):
            minio_client.head_object(
                Bucket=dependency_stack.bucket_audio, Key=third_key
            )
        with database_engine.connect() as connection:
            link = dict(
                connection.execute(
                    text(
                        'SELECT "revokedAt" FROM access_links WHERE "consultationId" = :cid'
                    ),
                    {"cid": third_id},
                )
                .mappings()
                .one()
            )
        assert link["revokedAt"] is not None
        assert any(
            event["action"] == "consent_revoked" and event["actorRole"] == "patient"
            for event in _audit_events(database_engine, third_id)
        )
        for method, suffix in (("get", "/transcript"),):
            gone = getattr(client, method)(
                f"/consultations/{third_id}{suffix}",
                headers=_bearer(third["token"]),
            )
            assert gone.status_code == 410, gone.text
        retry_gone = client.post(
            f"/consultations/{third_id}/transcription/retry",
            headers=_bearer(third["token"]),
        )
        assert retry_gone.status_code == 410


def test_transcription_queue_migration_upgrades_and_downgrades(
    live_server: LiveServer,
    dependency_stack: GateStack,
) -> None:
    """FEAT-003: migration 0002 adds/removes the queue table cleanly and matches metadata."""
    del live_server
    # Queue migration up/down against a fresh PostgreSQL 17 database.
    database_name = f"medclarity_phase3_migration_{uuid.uuid4().hex[:10]}"
    temp_engine = None
    admin = create_engine(
        dependency_stack.admin_database_url,
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 5},
    )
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
        new_tables = set(inspect(temp_engine).get_table_names())
        assert EXPECTED_TABLES <= new_tables
        assert new_tables == EXPECTED_TABLES
        inspector = inspect(temp_engine)
        job_columns = {column["name"] for column in inspector.get_columns("transcription_jobs")}
        assert job_columns == {
            "id",
            "consultationId",
            "recordingId",
            "idempotencyKey",
            "status",
            "attempts",
            "nextAttemptAt",
            "leaseExpiresAt",
            "lastErrorCode",
            "outcome",
            "createdAt",
            "updatedAt",
        }
        unique_constraints = {
            constraint["name"]
            for constraint in inspector.get_unique_constraints("transcription_jobs")
        }
        assert "uq_transcription_jobs_idempotencyKey" in unique_constraints
        index_names = {index["name"] for index in inspector.get_indexes("transcription_jobs")}
        assert {
            "ix_transcription_jobs_status_next_attempt",
            "ix_transcription_jobs_consultation_id",
            "ix_transcription_jobs_recording_id",
        } <= index_names
        check = run_command(
            ["uv", "run", "--directory", "server", "alembic", "check"],
            env=env,
            timeout=120,
        )
        assert check.returncode == 0, f"{check.stdout}\n{check.stderr}"

        # Invalid status/attempts/outcome rows are rejected by queue constraints.
        now = datetime.now(UTC)
        with temp_engine.begin() as connection:
            connection.execute(
                text(
                    'INSERT INTO consultations (id, status, "createdAt", "updatedAt", '
                    '"followUpDate", "retentionExpiresAt") '
                    "VALUES ('c-mig', 'processing', :now, :now, NULL, :exp)"
                ),
                {"now": now, "exp": now + timedelta(days=14)},
            )
            connection.execute(
                text(
                    'INSERT INTO recordings (id, "consultationId", "objectKey", '
                    '"durationSeconds", "mimeType", "sizeBytes", status, "rejectionReason", '
                    '"uploadedAt", "expiresAt") VALUES '
                    "('r-mig', 'c-mig', 'audio/c-mig/r-mig', 8, 'audio/wav', 100, "
                    "'accepted', NULL, :now, :exp)"
                ),
                {"now": now, "exp": now + timedelta(hours=24)},
            )
        for values in (
            "'transcription:r-mig', 'unknown', 0, :now, NULL, NULL, NULL, :now, :now",
            "'transcription:r-mig', 'queued', -1, :now, NULL, NULL, NULL, :now, :now",
            "'transcription:r-mig', 'completed', 1, :now, NULL, NULL, 'unexpected', :now, :now",
        ):
            with pytest.raises(IntegrityError), temp_engine.begin() as connection:
                connection.execute(
                    text(
                        'INSERT INTO transcription_jobs (id, "consultationId", "recordingId", '
                        '"idempotencyKey", status, attempts, "nextAttemptAt", "leaseExpiresAt", '
                        '"lastErrorCode", outcome, "createdAt", "updatedAt") VALUES '
                        f"('job-mig', 'c-mig', 'r-mig', {values})"
                    ),
                    {"now": now},
                )

        downgrade = run_command(
            [
                "uv",
                "run",
                "--directory",
                "server",
                "alembic",
                "downgrade",
                "0001_initial_schema",
            ],
            env=env,
            timeout=120,
        )
        assert downgrade.returncode == 0, f"{downgrade.stdout}\n{downgrade.stderr}"
        downgraded_tables = set(inspect(temp_engine).get_table_names())
        assert "transcription_jobs" not in downgraded_tables
        assert "transcript_segments" in downgraded_tables
        reupgrade = run_command(
            ["uv", "run", "--directory", "server", "alembic", "upgrade", "head"],
            env=env,
            timeout=120,
        )
        assert reupgrade.returncode == 0, f"{reupgrade.stdout}\n{reupgrade.stderr}"
        assert "transcription_jobs" in set(inspect(temp_engine).get_table_names())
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
