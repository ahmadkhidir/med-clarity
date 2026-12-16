"""Phase 2 gate live-API acceptance for C-012, C-013, C-014 and FEAT-002.

Runs the booted FastAPI server against a fresh migrated PostgreSQL 17 database and an isolated
S3-compatible object store, verifying consent gating, 401/403/404/409/410/413/415/422
semantics, content rejections versus transport failures, byte-range streaming, expiry,
retention, append-only audit/schema regressions, and log hygiene.
Anchors: FEAT-002, C-012, C-013, C-014, NFR-020, NFR-021, NFR-034, NFR-035.
"""

from __future__ import annotations

import json
import math
import struct
import uuid
import wave
from datetime import UTC, datetime, timedelta
from io import BytesIO
from typing import Any

import httpx
import pytest
from botocore.exceptions import ClientError
from conftest import GateStack, LiveServer, REPO_ROOT, run_command
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, IntegrityError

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
    "visit_summaries",
}


def _session_key() -> str:
    return f"gate-session-{uuid.uuid4().hex}"


def _correlation(prefix: str) -> str:
    return f"corr-phase2-{prefix}-{uuid.uuid4().hex[:10]}"


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None, f"timestamp is not timezone-aware: {value!r}"
    assert parsed.utcoffset() == timedelta(0), f"timestamp is not UTC: {value!r}"
    return parsed.astimezone(UTC)


def _make_wav(
    *,
    seconds: float = 4.0,
    amplitude: float = 12000.0,
    sample_rate: int = 8000,
    append_marker: bytes = b"",
) -> bytes:
    """Build a mono 16-bit PCM WAV; amplitude 0 is digital silence."""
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
    return buffer.getvalue() + append_marker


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
    data: bytes | None = None,
    duration_seconds: int | str = 4,
    mime_type: str = "audio/wav",
    filename: str = "visit.wav",
    correlation_id: str | None = None,
) -> httpx.Response:
    request_headers = dict(headers)
    if correlation_id:
        request_headers["X-Correlation-ID"] = correlation_id
    payload = _make_wav() if data is None else data
    return client.post(
        f"/consultations/{consultation_id}/recording",
        headers=request_headers,
        data={
            "durationSeconds": str(duration_seconds),
            "mimeType": mime_type,
        },
        files={"file": (filename, payload, mime_type)},
    )


def _recording_rows(engine: Engine, consultation_id: str) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                text(
                    'SELECT id, "consultationId", "objectKey", "durationSeconds", "mimeType", '
                    '"sizeBytes", status, "rejectionReason", "uploadedAt", "expiresAt" '
                    'FROM recordings WHERE "consultationId" = :cid'
                ),
                {"cid": consultation_id},
            ).mappings()
        ]


def _recording_count(engine: Engine, consultation_id: str) -> int:
    return len(_recording_rows(engine, consultation_id))


def _consultation_status(engine: Engine, consultation_id: str) -> str:
    with engine.connect() as connection:
        return str(
            connection.execute(
                text('SELECT status FROM consultations WHERE id = :cid'),
                {"cid": consultation_id},
            ).scalar_one()
        )


def _object_keys(minio_client: Any, bucket: str, consultation_id: str) -> list[str]:
    response = minio_client.list_objects_v2(
        Bucket=bucket, Prefix=f"audio/{consultation_id}/"
    )
    return [str(item["Key"]) for item in response.get("Contents", [])]


def _expire_consultation(engine: Engine, consultation_id: str) -> None:
    past = datetime.now(UTC) - timedelta(minutes=1)
    with engine.begin() as connection:
        connection.execute(
            text(
                'UPDATE consultations SET "retentionExpiresAt" = :past WHERE id = :cid'
            ),
            {"cid": consultation_id, "past": past},
        )
        connection.execute(
            text(
                'UPDATE access_links SET "expiresAt" = :past, "revokedAt" = NULL '
                'WHERE "consultationId" = :cid'
            ),
            {"cid": consultation_id, "past": past},
        )


def test_c012_consent_gating_and_access_semantics(
    live_server: LiveServer,
    database_engine: Engine,
    minio_client: Any,
    dependency_stack: GateStack,
) -> None:
    """C-012: 401/403/404/409/410, dual consent, and no rows/objects on failures."""
    with httpx.Client(base_url=live_server.url, timeout=15) as client:
        session_key = _session_key()
        other_session = _session_key()
        _body, token, consultation_id = _start(client, session_key)
        _other_body, other_token, other_id = _start(client, other_session)

        # No consent yet: valid transport still returns 403 and creates nothing.
        correlation = _correlation("upload-403-none")
        no_consent = _upload(
            client,
            consultation_id,
            _session_headers(session_key),
            correlation_id=correlation,
        )
        _assert_error(no_consent, status=403, correlation_id=correlation, code="forbidden")
        assert _recording_count(database_engine, consultation_id) == 0
        assert _object_keys(minio_client, dependency_stack.bucket_audio, consultation_id) == []

        # Patient consent only: still 403.
        patient = client.post(
            f"/consultations/{consultation_id}/consent/patient",
            headers=_session_headers(session_key),
        )
        assert patient.status_code == 200
        correlation = _correlation("upload-403-patient")
        patient_only = _upload(
            client,
            consultation_id,
            _session_headers(session_key),
            correlation_id=correlation,
        )
        _assert_error(patient_only, status=403, correlation_id=correlation, code="forbidden")

        # Clinician declined: 403.
        declined_session = _session_key()
        _declined_body, _declined_token, declined_id = _start(client, declined_session)
        client.post(
            f"/consultations/{declined_id}/consent/patient",
            headers=_session_headers(declined_session),
        )
        declined = client.post(
            f"/consultations/{declined_id}/consent/clinician",
            headers=_session_headers(declined_session),
            json={"approved": False, "method": "screen"},
        )
        assert declined.status_code == 200
        declined_upload = _upload(
            client, declined_id, _session_headers(declined_session)
        )
        assert declined_upload.status_code == 403
        assert _recording_count(database_engine, declined_id) == 0

        # Grant full consent to the first consultation for duplicate and auth checks.
        client.post(
            f"/consultations/{consultation_id}/consent/clinician",
            headers=_session_headers(session_key),
            json={"approved": True, "method": "screen"},
        )
        for label, headers in (
            ("missing", {}),
            ("malformed-bearer", {"Authorization": "Bearer invalid"}),
            ("wrong-session", _session_headers(other_session)),
            ("cross-link", _bearer(other_token)),
            ("malformed-session", {"X-Session-Key": "bad key"}),
        ):
            correlation = _correlation(f"upload-401-{label}")
            response = _upload(
                client, consultation_id, headers, correlation_id=correlation
            )
            _assert_error(response, status=401, correlation_id=correlation, code="unauthorized")

        correlation = _correlation("upload-404")
        missing = _upload(
            client,
            str(uuid.uuid4()),
            _session_headers(session_key),
            correlation_id=correlation,
        )
        _assert_error(missing, status=404, correlation_id=correlation, code="not_found")

        # Accepted upload succeeds, then a duplicate is 409 with the row/object unchanged.
        correlation = _correlation("upload-accepted")
        accepted = _upload(
            client,
            consultation_id,
            _bearer(token),
            correlation_id=correlation,
        )
        assert accepted.status_code == 201, accepted.text
        assert accepted.headers.get("x-correlation-id") == correlation
        assert accepted.json()["recording"]["status"] == "accepted"
        assert len(_recording_rows(database_engine, consultation_id)) == 1
        assert len(_object_keys(minio_client, dependency_stack.bucket_audio, consultation_id)) == 1

        correlation = _correlation("upload-409-duplicate")
        duplicate = _upload(
            client,
            consultation_id,
            _session_headers(session_key),
            correlation_id=correlation,
        )
        _assert_error(duplicate, status=409, correlation_id=correlation, code="conflict")
        assert _recording_count(database_engine, consultation_id) == 1
        assert len(_object_keys(minio_client, dependency_stack.bucket_audio, consultation_id)) == 1

        # Rejected recording still blocks a second upload (one Recording per consultation).
        rejected_session = _session_key()
        _rb, _rt, rejected_id = _start(client, rejected_session)
        _dual_consent(client, rejected_id, rejected_session)
        rejected = _upload(
            client,
            rejected_id,
            _session_headers(rejected_session),
            data=_make_wav(amplitude=0),
        )
        assert rejected.status_code == 201
        assert rejected.json()["recording"]["status"] == "rejected"
        again = _upload(client, rejected_id, _session_headers(rejected_session))
        assert again.status_code == 409
        assert _recording_count(database_engine, rejected_id) == 1

        # Non-recordable consultation state returns 409 before creating a Recording.
        state_session = _session_key()
        _sb, _st, state_id = _start(client, state_session)
        _dual_consent(client, state_id, state_session)
        with database_engine.begin() as connection:
            connection.execute(
                text('UPDATE consultations SET status = \'processing\' WHERE id = :cid'),
                {"cid": state_id},
            )
        correlation = _correlation("upload-409-state")
        non_recordable = _upload(
            client,
            state_id,
            _session_headers(state_session),
            correlation_id=correlation,
        )
        _assert_error(non_recordable, status=409, correlation_id=correlation, code="conflict")
        assert _recording_count(database_engine, state_id) == 0

        # Expired consultation link returns 410 for bearer and session access.
        expired_session = _session_key()
        _eb, expired_token, expired_id = _start(client, expired_session)
        _dual_consent(client, expired_id, expired_session)
        _expire_consultation(database_engine, expired_id)
        correlation = _correlation("upload-410-bearer")
        expired_bearer = _upload(
            client, expired_id, _bearer(expired_token), correlation_id=correlation
        )
        _assert_error(expired_bearer, status=410, correlation_id=correlation, code="gone")
        correlation = _correlation("upload-410-session")
        expired_session_response = _upload(
            client,
            expired_id,
            _session_headers(expired_session),
            correlation_id=correlation,
        )
        _assert_error(
            expired_session_response, status=410, correlation_id=correlation, code="gone"
        )
        assert other_id != consultation_id


def test_c012_transport_rejections_create_no_recording(
    live_server: LiveServer,
    database_engine: Engine,
    minio_client: Any,
    dependency_stack: GateStack,
) -> None:
    """C-012: 413/415/422 transport and schema failures create no row or stored object."""
    with httpx.Client(base_url=live_server.url, timeout=30) as client:
        session_key = _session_key()
        _body, token, consultation_id = _start(client, session_key)
        _dual_consent(client, consultation_id, session_key)
        session = _session_headers(session_key)
        url = f"/consultations/{consultation_id}/recording"

        # 413: audio over the 25 MB ceiling.
        oversized = b"\x1a\x45\xdf\xa3" + b"\x01" * 26214400
        correlation = _correlation("upload-413")
        too_large = _upload(
            client,
            consultation_id,
            session,
            data=oversized,
            mime_type="audio/webm",
            correlation_id=correlation,
        )
        _assert_error(too_large, status=413, correlation_id=correlation, code="payload_too_large")
        assert _recording_count(database_engine, consultation_id) == 0
        assert _object_keys(minio_client, dependency_stack.bucket_audio, consultation_id) == []

        # 415: unsupported MIME type, with request values never echoed.
        correlation = _correlation("upload-415")
        bad_mime = _upload(
            client,
            consultation_id,
            session,
            mime_type="audio/ogg",
            correlation_id=correlation,
        )
        _assert_error(
            bad_mime, status=415, correlation_id=correlation, code="unsupported_media_type"
        )
        assert "audio/ogg" not in bad_mime.text
        assert _recording_count(database_engine, consultation_id) == 0

        # 422: missing fields, malformed multipart, invalid duration, extra field, non-multipart.
        wav = _make_wav(seconds=2.0)
        correlation = _correlation("upload-422")
        malformed_cases: list[httpx.Response] = [
            client.post(url, headers={**session, "X-Correlation-ID": correlation}, json={"durationSeconds": 2}),
            client.post(
                url,
                headers={**session, "X-Correlation-ID": correlation},
                data={"durationSeconds": "2", "mimeType": "audio/wav"},
                files={"file": ("a.wav", wav, "audio/wav"), "extra": (None, "DO_NOT_ECHO")},
            ),
            client.post(
                url,
                headers={**session, "X-Correlation-ID": correlation},
                data={"mimeType": "audio/wav"},
                files={"file": ("a.wav", wav, "audio/wav")},
            ),
            client.post(
                url,
                headers={**session, "X-Correlation-ID": correlation},
                data={"durationSeconds": "two", "mimeType": "audio/wav"},
                files={"file": ("a.wav", wav, "audio/wav")},
            ),
            client.post(
                url,
                headers={**session, "X-Correlation-ID": correlation},
                data={"durationSeconds": "-1", "mimeType": "audio/wav"},
                files={"file": ("a.wav", wav, "audio/wav")},
            ),
            client.post(
                url,
                headers={**session, "Content-Type": "multipart/form-data; boundary=B", "X-Correlation-ID": correlation},
                content=b"--B\r\nmalformed part\r\n--B--\r\n",
            ),
            client.post(
                url,
                headers={**session, "Content-Type": "text/plain", "X-Correlation-ID": correlation},
                content=b"not-a-multipart-request",
            ),
        ]
        for response in malformed_cases:
            _assert_error(response, status=422, correlation_id=correlation, code="validation_error")
            assert "DO_NOT_ECHO" not in response.text
            assert "not-a-multipart-request" not in response.text
        assert _recording_count(database_engine, consultation_id) == 0
        assert _object_keys(minio_client, dependency_stack.bucket_audio, consultation_id) == []

        # The consultation is still recordable after only transport failures.
        accepted = _upload(
            client, consultation_id, _bearer(token), data=_make_wav(seconds=3.5)
        )
        assert accepted.status_code == 201, accepted.text
        assert accepted.json()["recording"]["status"] == "accepted"
        assert _consultation_status(database_engine, consultation_id) == "processing"


@pytest.mark.parametrize(
    ("case", "duration", "audio", "mime_type", "expected_reason", "expected_duration"),
    [
        ("too_long_field", 601, _make_wav(), "audio/wav", "too_long", 600),
        ("too_long_actual", 10, _make_wav(seconds=601, sample_rate=1), "audio/wav", "too_long", 600),
        ("unsupported_mismatch", 4, _make_wav(), "audio/webm", "unsupported_format", 4),
        ("unsupported_garbage", 4, b"not-an-audio-container", "audio/wav", "unsupported_format", 4),
        ("no_speech_silence", 4, _make_wav(amplitude=0), "audio/wav", "no_speech", 4),
        (
            "no_speech_compressed_silence",
            4,
            b"\x1a\x45\xdf\xa3" + b"\x00" * 64,
            "audio/webm",
            "no_speech",
            4,
        ),
    ],
)
def test_c012_content_rejections_return_201_rejected_recording(
    live_server: LiveServer,
    database_engine: Engine,
    minio_client: Any,
    dependency_stack: GateStack,
    case: str,
    duration: int,
    audio: bytes,
    mime_type: str,
    expected_reason: str,
    expected_duration: int,
) -> None:
    """C-012/FEAT-002: content failures persist a rejected Recording and store no bytes."""
    with httpx.Client(base_url=live_server.url, timeout=15) as client:
        session_key = _session_key()
        _body, _token, consultation_id = _start(client, session_key)
        _dual_consent(client, consultation_id, session_key)
        correlation = _correlation(f"reject-{case}")
        response = _upload(
            client,
            consultation_id,
            _session_headers(session_key),
            data=audio,
            duration_seconds=duration,
            mime_type=mime_type,
            correlation_id=correlation,
        )
        assert response.status_code == 201, (case, response.text)
        assert response.headers.get("x-correlation-id") == correlation
        body = response.json()
        assert set(body) == {"recording"}
        recording = body["recording"]
        assert set(recording) == RECORDING_KEYS
        assert recording["status"] == "rejected"
        assert recording["rejectionReason"] == expected_reason
        assert recording["durationSeconds"] == expected_duration
        assert recording["mimeType"] == mime_type
        assert recording["sizeBytes"] == len(audio)
        assert "objectKey" not in recording
        assert "consultationId" not in recording

        rows = _recording_rows(database_engine, consultation_id)
        assert len(rows) == 1
        row = rows[0]
        assert row["status"] == "rejected"
        assert row["rejectionReason"] == expected_reason
        assert row["durationSeconds"] == expected_duration
        assert str(row["objectKey"]).startswith(f"audio/{consultation_id}/")
        assert _object_keys(minio_client, dependency_stack.bucket_audio, consultation_id) == []
        assert _consultation_status(database_engine, consultation_id) == "consent_pending"


def test_c012_c013_accepted_recording_status_and_processing_state(
    live_server: LiveServer,
    database_engine: Engine,
    minio_client: Any,
    dependency_stack: GateStack,
) -> None:
    """C-012/C-013: accepted upload shape, object storage, processing transition, status contract."""
    with httpx.Client(base_url=live_server.url, timeout=15) as client:
        session_key = _session_key()
        other_session = _session_key()
        _body, token, consultation_id = _start(client, session_key)
        _other, other_token, other_id = _start(client, other_session)
        _dual_consent(client, consultation_id, session_key, method="spoken")
        audio = _make_wav(seconds=3.2)

        # C-013 returns null before upload for both credential styles.
        before_session = client.get(
            f"/consultations/{consultation_id}/recording/status",
            headers=_session_headers(session_key, correlation_id=_correlation("status-null-s")),
        )
        assert before_session.status_code == 200
        assert before_session.json() == {"recording": None}
        before_bearer = client.get(
            f"/consultations/{consultation_id}/recording/status",
            headers=_bearer(token),
        )
        assert before_bearer.status_code == 200
        assert before_bearer.json() == {"recording": None}

        correlation = _correlation("accepted-upload")
        upload = _upload(
            client,
            consultation_id,
            _bearer(token),
            data=audio,
            duration_seconds=42,
            mime_type="audio/wav",
            correlation_id=correlation,
        )
        assert upload.status_code == 201, upload.text
        assert upload.headers.get("x-correlation-id") == correlation
        payload = upload.json()
        assert set(payload) == {"recording"}
        recording = payload["recording"]
        assert set(recording) == RECORDING_KEYS
        assert recording["status"] == "accepted"
        assert recording["rejectionReason"] is None
        assert recording["durationSeconds"] == 42
        assert recording["mimeType"] == "audio/wav"
        assert recording["sizeBytes"] == len(audio)
        assert "objectKey" not in recording
        uploaded_at = _parse_utc(recording["uploadedAt"])
        expires_at = _parse_utc(recording["expiresAt"])
        assert expires_at - uploaded_at == timedelta(hours=24)

        rows = _recording_rows(database_engine, consultation_id)
        assert len(rows) == 1
        row = rows[0]
        assert row["id"] == recording["id"]
        assert row["status"] == "accepted"
        assert row["durationSeconds"] == 42
        assert row["mimeType"] == "audio/wav"
        assert row["sizeBytes"] == len(audio)
        assert row["uploadedAt"] == uploaded_at
        assert row["expiresAt"] == expires_at
        assert row["objectKey"] == f"audio/{consultation_id}/{recording['id']}"
        assert _consultation_status(database_engine, consultation_id) == "processing"

        # Stored object bytes match the uploaded audio under the audio bucket.
        stored = minio_client.get_object(
            Bucket=dependency_stack.bucket_audio, Key=row["objectKey"]
        )["Body"].read()
        assert stored == audio

        # C-013 returns the same client-visible Recording with no server-only fields.
        for label, headers in (
            ("session", _session_headers(session_key)),
            ("bearer", _bearer(token)),
        ):
            correlation = _correlation(f"status-{label}")
            status_response = client.get(
                f"/consultations/{consultation_id}/recording/status",
                headers={**headers, "X-Correlation-ID": correlation},
            )
            assert status_response.status_code == 200, status_response.text
            assert status_response.headers.get("x-correlation-id") == correlation
            status_body = status_response.json()
            assert status_body == {"recording": recording}
            assert "objectKey" not in status_body["recording"]
            assert "consultationId" not in status_body["recording"]

        # C-013 auth/not-found/expired semantics.
        for label, headers in (
            ("missing", {}),
            ("wrong-session", _session_headers(other_session)),
            ("cross-bearer", _bearer(other_token)),
            ("malformed-bearer", {"Authorization": "Bearer nope"}),
        ):
            correlation = _correlation(f"status-401-{label}")
            rejected = client.get(
                f"/consultations/{consultation_id}/recording/status",
                headers={**headers, "X-Correlation-ID": correlation},
            )
            _assert_error(rejected, status=401, correlation_id=correlation, code="unauthorized")
        correlation = _correlation("status-404")
        missing = client.get(
            f"/consultations/{uuid.uuid4()}/recording/status",
            headers=_session_headers(session_key, correlation_id=correlation),
        )
        _assert_error(missing, status=404, correlation_id=correlation, code="not_found")

        correlation = _correlation("status-410")
        _expire_consultation(database_engine, consultation_id)
        expired = client.get(
            f"/consultations/{consultation_id}/recording/status",
            headers=_session_headers(session_key, correlation_id=correlation),
        )
        _assert_error(expired, status=410, correlation_id=correlation, code="gone")
        expired_bearer = client.get(
            f"/consultations/{consultation_id}/recording/status",
            headers=_bearer(token),
        )
        assert expired_bearer.status_code == 410
        assert other_id != consultation_id


def test_c014_audio_streaming_ranges_expiry_and_access(
    live_server: LiveServer,
    database_engine: Engine,
) -> None:
    """C-014: 200/206 byte ranges, headers, 401/404/410 expiry, and rejection semantics."""
    with httpx.Client(base_url=live_server.url, timeout=15) as client:
        session_key = _session_key()
        other_session = _session_key()
        _body, token, consultation_id = _start(client, session_key)
        _other, other_token, other_id = _start(client, other_session)
        _dual_consent(client, consultation_id, session_key)

        correlation = _correlation("audio-404-before")
        before = client.get(
            f"/consultations/{consultation_id}/recording/audio",
            headers=_session_headers(session_key, correlation_id=correlation),
        )
        _assert_error(before, status=404, correlation_id=correlation, code="not_found")

        audio = _make_wav(seconds=4.0)
        upload = _upload(
            client,
            consultation_id,
            _session_headers(session_key),
            data=audio,
            duration_seconds=4,
            mime_type="audio/wav",
        )
        assert upload.status_code == 201, upload.text
        assert upload.json()["recording"]["status"] == "accepted"

        correlation = _correlation("audio-200")
        full = client.get(
            f"/consultations/{consultation_id}/recording/audio",
            headers=_bearer(token, correlation_id=correlation),
        )
        assert full.status_code == 200
        assert full.headers.get("x-correlation-id") == correlation
        assert full.headers.get("content-type") == "audio/wav"
        assert full.headers.get("accept-ranges") == "bytes"
        assert full.headers.get("content-length") == str(len(audio))
        assert full.content == audio

        total = len(audio)
        for range_header, expected_span in (
            ("bytes=0-3", (0, 3)),
            ("bytes=10-", (10, total - 1)),
            ("bytes=-8", (total - 8, total - 1)),
            ("bytes=0-999999", (0, total - 1)),
        ):
            response = client.get(
                f"/consultations/{consultation_id}/recording/audio",
                headers={**_session_headers(session_key), "Range": range_header},
            )
            assert response.status_code == 206, (range_header, response.text)
            start, end = expected_span
            assert response.headers.get("accept-ranges") == "bytes"
            assert response.headers.get("content-range") == f"bytes {start}-{end}/{total}"
            assert response.headers.get("content-length") == str(end - start + 1)
            assert response.headers.get("content-type") == "audio/wav"
            assert response.content == audio[start : end + 1]

        # Malformed or non-byte range headers fall back to the full stream.
        for range_header in ("bytes=abc", "items=0-3"):
            response = client.get(
                f"/consultations/{consultation_id}/recording/audio",
                headers={**_session_headers(session_key), "Range": range_header},
            )
            assert response.status_code == 200
            assert response.content == audio

        # Access control semantics for C-014.
        for label, headers in (
            ("missing", {}),
            ("wrong-session", _session_headers(other_session)),
            ("cross-bearer", _bearer(other_token)),
            ("malformed-bearer", {"Authorization": "Bearer nope"}),
        ):
            correlation = _correlation(f"audio-401-{label}")
            response = client.get(
                f"/consultations/{consultation_id}/recording/audio",
                headers={**headers, "X-Correlation-ID": correlation},
            )
            _assert_error(response, status=401, correlation_id=correlation, code="unauthorized")
        correlation = _correlation("audio-404")
        missing = client.get(
            f"/consultations/{uuid.uuid4()}/recording/audio",
            headers=_session_headers(session_key, correlation_id=correlation),
        )
        _assert_error(missing, status=404, correlation_id=correlation, code="not_found")

        # Expired recording audio returns 410 before any retention job runs.
        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE recordings SET "expiresAt" = :past WHERE "consultationId" = :cid'
                ),
                {"cid": consultation_id, "past": datetime.now(UTC) - timedelta(seconds=1)},
            )
        correlation = _correlation("audio-410-expiry")
        expired = client.get(
            f"/consultations/{consultation_id}/recording/audio",
            headers=_session_headers(session_key, correlation_id=correlation),
        )
        _assert_error(expired, status=410, correlation_id=correlation, code="gone")

        # Rejected recording has no streamable audio -> 410, and deleted consultation -> 410.
        rejected_session = _session_key()
        _rb, _rt, rejected_id = _start(client, rejected_session)
        _dual_consent(client, rejected_id, rejected_session)
        rejected = _upload(
            client,
            rejected_id,
            _session_headers(rejected_session),
            data=_make_wav(amplitude=0),
        )
        assert rejected.status_code == 201
        rejected_audio = client.get(
            f"/consultations/{rejected_id}/recording/audio",
            headers=_session_headers(rejected_session),
        )
        assert rejected_audio.status_code == 410
        assert other_id != consultation_id


def test_retention_and_withdrawal_remove_records_and_objects(
    live_server: LiveServer,
    database_engine: Engine,
    minio_client: Any,
    dependency_stack: GateStack,
) -> None:
    """FEAT-002/NFR-035: expired audio is purged by the job and withdrawal deletes immediately."""
    script = REPO_ROOT / "infra" / "deploy" / "scripts" / "run-retention-job.py"
    with httpx.Client(base_url=live_server.url, timeout=15) as client:
        session_key = _session_key()
        _body, _token, consultation_id = _start(client, session_key)
        _dual_consent(client, consultation_id, session_key)
        upload = _upload(
            client, consultation_id, _session_headers(session_key), data=_make_wav(seconds=4.0)
        )
        assert upload.status_code == 201, upload.text
        assert upload.json()["recording"]["status"] == "accepted"
        rows = _recording_rows(database_engine, consultation_id)
        assert len(rows) == 1
        object_key = str(rows[0]["objectKey"])
        assert object_key in _object_keys(
            minio_client, dependency_stack.bucket_audio, consultation_id
        )

        past = datetime.now(UTC) - timedelta(seconds=1)
        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE recordings SET "expiresAt" = :past WHERE "consultationId" = :cid'
                ),
                {"cid": consultation_id, "past": past},
            )

        env = {
            "APP_ENV": "test",
            "LOG_LEVEL": "INFO",
            "DATABASE_URL": dependency_stack.database_url,
            "OBJECT_STORAGE_ENDPOINT": dependency_stack.minio_endpoint,
            "OBJECT_STORAGE_REGION": "eu-frankfurt-1",
            "OBJECT_STORAGE_BUCKET_AUDIO": dependency_stack.bucket_audio,
            "OBJECT_STORAGE_BUCKET_PHOTOS": dependency_stack.bucket_photos,
            "OBJECT_STORAGE_ACCESS_KEY": dependency_stack.minio_access_key,
            "OBJECT_STORAGE_SECRET_KEY": dependency_stack.minio_secret_key,
            "SESSION_KEY_PEPPER": "phase2-gate-session-key-pepper",
            "CONSULTATION_LINK_SIGNING_KEY": "phase2-gate-link-signing-key",
        }
        completed = run_command(
            ["uv", "run", "--directory", "server", "python", str(script)],
            env=env,
            timeout=120,
        )
        assert completed.returncode == 0, (
            "Retention job failed:\n"
            f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
        )

        rows_after = _recording_rows(database_engine, consultation_id)
        assert len(rows_after) == 1
        assert rows_after[0]["status"] == "deleted"
        assert _object_keys(minio_client, dependency_stack.bucket_audio, consultation_id) == []
        with pytest.raises(ClientError):
            minio_client.head_object(Bucket=dependency_stack.bucket_audio, Key=object_key)

        with database_engine.connect() as connection:
            events = [
                dict(row)
                for row in connection.execute(
                    text(
                        'SELECT "actorRole", action, "targetType", "targetId" '
                        'FROM audit_events WHERE "consultationId" = :cid AND action = '
                        "'consultation_deleted'"
                    ),
                    {"cid": consultation_id},
                ).mappings()
            ]
        assert len(events) == 1
        assert events[0]["actorRole"] == "system"
        assert events[0]["targetType"] == "consultation"
        assert events[0]["targetId"] == consultation_id

        # Purged audio is gone (410); the recording status still exposes status deleted.
        audio = client.get(
            f"/consultations/{consultation_id}/recording/audio",
            headers=_session_headers(session_key),
        )
        assert audio.status_code == 410
        status = client.get(
            f"/consultations/{consultation_id}/recording/status",
            headers=_session_headers(session_key),
        )
        assert status.status_code == 200
        assert status.json()["recording"]["status"] == "deleted"

        # Consent withdrawal immediately removes stored audio and marks the Recording deleted.
        revoke_session = _session_key()
        _rb, _rt, revoke_id = _start(client, revoke_session)
        _dual_consent(client, revoke_id, revoke_session)
        revoke_upload = _upload(
            client, revoke_id, _session_headers(revoke_session), data=_make_wav(seconds=4.0)
        )
        assert revoke_upload.status_code == 201
        revoke_rows = _recording_rows(database_engine, revoke_id)
        assert len(revoke_rows) == 1
        assert _object_keys(minio_client, dependency_stack.bucket_audio, revoke_id)
        revoked = client.post(
            f"/consultations/{revoke_id}/consent/revoke",
            headers=_session_headers(revoke_session),
        )
        assert revoked.status_code == 200, revoked.text
        assert _object_keys(minio_client, dependency_stack.bucket_audio, revoke_id) == []
        with database_engine.connect() as connection:
            status_value = connection.execute(
                text('SELECT status FROM recordings WHERE "consultationId" = :cid'),
                {"cid": revoke_id},
            ).scalar_one()
        assert status_value == "deleted"
        after_revoke = client.get(
            f"/consultations/{revoke_id}/recording/audio",
            headers=_session_headers(revoke_session),
        )
        assert after_revoke.status_code == 410


def test_recording_log_hygiene_and_no_patient_content(
    live_server: LiveServer, database_engine: Engine
) -> None:
    """NFR-020/NFR-021: recordings logs carry correlation IDs and no audio, filename, or secrets."""
    session_key = f"SECRET_SESSION_KEY_{uuid.uuid4().hex}"
    audio_marker = f"PATIENT_AUDIO_SECRET_MARKER_{uuid.uuid4().hex}".encode()
    filename = f"PATIENT_AUDIO_SECRET_FILENAME_{uuid.uuid4().hex}.wav"
    correlations = {
        "upload": _correlation("log-upload"),
        "status": _correlation("log-status"),
        "audio": _correlation("log-audio"),
    }
    log_path = live_server.log_path
    offset = log_path.stat().st_size if log_path.exists() else 0

    with httpx.Client(base_url=live_server.url, timeout=15) as client:
        _body, token, consultation_id = _start(client, session_key)
        _dual_consent(client, consultation_id, session_key)
        upload = _upload(
            client,
            consultation_id,
            _bearer(token),
            data=_make_wav(seconds=3.0, append_marker=audio_marker),
            duration_seconds=3,
            filename=filename,
            correlation_id=correlations["upload"],
        )
        assert upload.status_code == 201, upload.text
        assert upload.json()["recording"]["status"] == "accepted"
        status = client.get(
            f"/consultations/{consultation_id}/recording/status",
            headers=_session_headers(session_key, correlation_id=correlations["status"]),
        )
        assert status.status_code == 200
        audio = client.get(
            f"/consultations/{consultation_id}/recording/audio",
            headers=_bearer(token, correlation_id=correlations["audio"]),
        )
        assert audio.status_code == 200
        assert audio_marker in audio.content

        rows = _recording_rows(database_engine, consultation_id)
        assert len(rows) == 1
        object_key = str(rows[0]["objectKey"])

    log_text = log_path.read_text(encoding="utf-8")[offset:]
    for secret in (
        audio_marker.decode(),
        filename,
        session_key,
        token,
        object_key,
        "Bearer",
        "Authorization",
    ):
        assert secret not in log_text, f"sensitive value leaked into application logs: {secret!r}"

    events = []
    for line in log_text.splitlines():
        if line.startswith("{"):
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    request_events = [event for event in events if event.get("event") == "http_request"]
    observed = {event.get("correlation_id") for event in request_events}
    assert set(correlations.values()) <= observed, (
        f"missing correlation IDs: {set(correlations.values()) - observed}"
    )
    routes = {event.get("route") for event in request_events}
    for route in (
        "/consultations/{consultationId}/recording",
        "/consultations/{consultationId}/recording/status",
        "/consultations/{consultationId}/recording/audio",
    ):
        assert route in routes, f"route {route} missing from request logs: {routes}"
    upload_events = [
        event for event in events if event.get("event") == "recording_upload_completed"
    ]
    assert len(upload_events) == 1
    upload_event = upload_events[0]
    assert upload_event["correlation_id"] == correlations["upload"]
    assert upload_event["recording_status"] == "accepted"
    assert "objectKey" not in upload_event and "object_key" not in upload_event


def test_schema_and_audit_regressions(
    live_server: LiveServer, dependency_stack: GateStack, database_engine: Engine
) -> None:
    """Phase 2 adds no schema regression: head migration, constraints, append-only audit."""
    del live_server, dependency_stack
    inspector = inspect(database_engine)
    assert set(inspector.get_table_names()) == EXPECTED_TABLES
    with database_engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == (
            "0001_initial_schema"
        )
        trigger_count = connection.execute(
            text(
                "SELECT count(*) FROM pg_trigger WHERE tgname = 'audit_events_append_only' "
                "AND NOT tgisinternal"
            )
        ).scalar_one()
        assert trigger_count == 1

        columns = {
            column["name"]: column for column in inspector.get_columns("recordings")
        }
        assert {
            "id",
            "consultationId",
            "objectKey",
            "durationSeconds",
            "mimeType",
            "sizeBytes",
            "status",
            "rejectionReason",
            "uploadedAt",
            "expiresAt",
        } <= set(columns)
        unique_constraints = {
            constraint["column_names"][0]
            for constraint in inspector.get_unique_constraints("recordings")
        }
        assert "consultationId" in unique_constraints

    now = datetime.now(UTC)
    consultation_id = f"schema-check-{uuid.uuid4().hex[:12]}"
    with database_engine.begin() as connection:
        connection.execute(
            text(
                'INSERT INTO consultations (id, status, "createdAt", "updatedAt", '
                '"followUpDate", "retentionExpiresAt") '
                "VALUES (:id, 'consent_pending', :now, :now, NULL, :expires)"
            ),
            {"id": consultation_id, "now": now, "expires": now + timedelta(days=14)},
        )

    invalid_inserts = [
        (
            "duration_bounds",
            "601, 'audio/wav', 10, 'accepted', NULL",
        ),
        (
            "size_bounds",
            "4, 'audio/wav', 26214401, 'accepted', NULL",
        ),
        (
            "mime_type_valid",
            "4, 'audio/ogg', 10, 'accepted', NULL",
        ),
        (
            "status_valid",
            "4, 'audio/wav', 10, 'unknown', NULL",
        ),
        (
            "rejection_reason_valid",
            "4, 'audio/wav', 10, 'rejected', 'not_a_reason'",
        ),
    ]
    for constraint_name, values in invalid_inserts:
        with pytest.raises(IntegrityError), database_engine.begin() as connection:
            connection.execute(
                text(
                    'INSERT INTO recordings (id, "consultationId", "objectKey", '
                    '"durationSeconds", "mimeType", "sizeBytes", status, "rejectionReason", '
                    '"uploadedAt", "expiresAt") VALUES (:rid, :cid, :key, '
                    f"{values}, :now, :expires)"
                ),
                {
                    "rid": f"invalid-{constraint_name}-{uuid.uuid4().hex[:8]}",
                    "cid": consultation_id,
                    "key": "audio/schema-check/invalid",
                    "now": now,
                    "expires": now + timedelta(hours=24),
                },
            )

    audit_id = f"audit-schema-{uuid.uuid4().hex[:8]}"
    with database_engine.begin() as connection:
        connection.execute(
            text(
                'INSERT INTO audit_events (id, "consultationId", "actorRole", action, '
                '"targetType", "targetId", "occurredAt") '
                "VALUES (:id, NULL, 'system', 'link_access', 'consultation', :target, :at)"
            ),
            {"id": audit_id, "target": consultation_id, "at": now},
        )
    with pytest.raises(DBAPIError, match="append-only"), database_engine.begin() as connection:
        connection.execute(
            text('UPDATE audit_events SET "targetId" = :target WHERE id = :id'),
            {"id": audit_id, "target": "tampered"},
        )
    with pytest.raises(DBAPIError, match="append-only"), database_engine.begin() as connection:
        connection.execute(text("DELETE FROM audit_events WHERE id = :id"), {"id": audit_id})
    with database_engine.connect() as connection:
        assert (
            connection.execute(
                text('SELECT "targetId" FROM audit_events WHERE id = :id'),
                {"id": audit_id},
            ).scalar_one()
            == consultation_id
        )
