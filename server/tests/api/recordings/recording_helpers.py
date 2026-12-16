"""Deterministic audio, multipart, and object-store helpers for recording API tests."""

from __future__ import annotations

import math
import struct
import wave
from datetime import UTC, datetime, timedelta
from io import BytesIO

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.object_store import Bucket, ObjectStoreError
from app.models.consultation import ConsentRecord
from app.models.recording import Recording

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
NOW_ISO = NOW.isoformat().replace("+00:00", "Z")
EXPIRY_ISO = (NOW + timedelta(hours=24)).isoformat().replace("+00:00", "Z")
SESSION_KEY = "recording-test-session-key-001"
SECOND_SESSION_KEY = "recording-test-session-key-002"
AUDIO_MARKER = b"PATIENT_AUDIO_SECRET_MARKER"


class FakeObjectStore:
    """In-memory object-store double for upload, streaming, cleanup, and failure tests."""

    def __init__(self) -> None:
        self.objects: dict[tuple[Bucket, str], bytes] = {}
        self.puts: list[tuple[Bucket, str, str]] = []
        self.deleted: list[tuple[Bucket, str]] = []
        self.fail_on_put: str | None = None
        self.fail_on_get: str | None = None

    def presigned_put_url(
        self,
        bucket: Bucket,
        key: str,
        content_type: str,
        expires_in: int = 900,
    ) -> str:
        return f"put://{bucket.value}/{key}?expires={expires_in}&type={content_type}"

    def presigned_get_url(self, bucket: Bucket, key: str, expires_in: int = 900) -> str:
        return f"get://{bucket.value}/{key}?expires={expires_in}"

    def put_bytes(self, bucket: Bucket, key: str, data: bytes, content_type: str) -> None:
        if self.fail_on_put is not None:
            raise ObjectStoreError(self.fail_on_put)
        self.objects[(bucket, key)] = data
        self.puts.append((bucket, key, content_type))

    def get_bytes(self, bucket: Bucket, key: str) -> bytes:
        if self.fail_on_get is not None:
            raise ObjectStoreError(self.fail_on_get)
        try:
            return self.objects[(bucket, key)]
        except KeyError:
            raise ObjectStoreError("NoSuchKey") from None

    def delete(self, bucket: Bucket, key: str) -> None:
        self.deleted.append((bucket, key))
        self.objects.pop((bucket, key), None)


def make_wav(
    *,
    seconds: float = 2.0,
    amplitude: float = 12000.0,
    sample_rate: int = 8000,
    append_marker: bool = False,
) -> bytes:
    """Build a mono 16-bit PCM WAV file; amplitude 0 produces digital silence."""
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
    encoded = buffer.getvalue()
    if append_marker:
        encoded += AUDIO_MARKER
    return encoded


def session_headers(session_key: str = SESSION_KEY) -> dict[str, str]:
    return {"X-Session-Key": session_key}


def bearer_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def start_consultation(
    client: TestClient,
    *,
    session_key: str = SESSION_KEY,
    correlation_id: str | None = None,
) -> tuple[str, str]:
    headers = session_headers(session_key)
    if correlation_id is not None:
        headers["X-Correlation-ID"] = correlation_id
    response = client.post("/consultations/start", headers=headers)
    assert response.status_code == 201, response.text
    body = response.json()
    return str(body["consultation"]["id"]), str(body["accessToken"])


def grant_dual_consent(
    client: TestClient,
    consultation_id: str,
    *,
    session_key: str = SESSION_KEY,
    method: str = "screen",
) -> None:
    headers = session_headers(session_key)
    patient = client.post(
        f"/consultations/{consultation_id}/consent/patient", headers=headers
    )
    assert patient.status_code == 200, patient.text
    clinician = client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=headers,
        json={"approved": True, "method": method},
    )
    assert clinician.status_code == 200, clinician.text


def upload_recording(
    client: TestClient,
    consultation_id: str,
    *,
    data: bytes | None = None,
    duration_seconds: int = 2,
    mime_type: str = "audio/wav",
    headers: dict[str, str] | None = None,
    correlation_id: str | None = None,
    filename: str = "recording.wav",
):
    """Send a well-formed C-012 multipart request."""
    request_headers = session_headers() if headers is None else dict(headers)
    if correlation_id is not None:
        request_headers["X-Correlation-ID"] = correlation_id
    payload = make_wav() if data is None else data
    return client.post(
        f"/consultations/{consultation_id}/recording",
        headers=request_headers,
        data={
            "durationSeconds": str(duration_seconds),
            "mimeType": mime_type,
        },
        files={"file": (filename, payload, mime_type)},
    )


def load_recording(
    session_factory: sessionmaker[Session], consultation_id: str
) -> Recording | None:
    with session_factory() as session:
        return session.scalar(
            select(Recording).where(Recording.consultation_id == consultation_id)
        )


def load_recording_count(session_factory: sessionmaker[Session]) -> int:
    with session_factory() as session:
        return len(list(session.scalars(select(Recording))))


def load_consent(session: Session, consultation_id: str) -> ConsentRecord | None:
    return session.scalar(
        select(ConsentRecord).where(ConsentRecord.consultation_id == consultation_id)
    )


def assert_error_envelope(body: dict[str, object], correlation_id: str, code: str) -> None:
    error = body["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    assert set(error) <= {"code", "message", "correlationId", "retryable"}
