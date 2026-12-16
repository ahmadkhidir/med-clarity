"""Deterministic audio, object-store, provider, and API helpers for transcript tests."""

from __future__ import annotations

import math
import struct
import wave
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from io import BytesIO

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.object_store import Bucket, ObjectStoreError
from app.adapters.speech_recognition import (
    RecognizedSegment,
    SpeechRecognitionResult,
)
from app.models.consultation import Consultation
from app.models.recording import Recording, TranscriptSegment
from app.models.transcription import TranscriptionJob

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
NOW_ISO = NOW.isoformat().replace("+00:00", "Z")
AUDIO_MARKER = b"PATIENT_AUDIO_SECRET_MARKER"
TRANSCRIPT_MARKER = "PATIENT_TRANSCRIPT_SECRET_MARKER"
PROVIDER_SECRET = "provider-secret-key-value"
SESSION_KEY = "transcript-test-session-key-001"
SECOND_SESSION_KEY = "transcript-test-session-key-002"


class FakeObjectStore:
    """In-memory object-store double for upload, playback, worker, and failure tests."""

    def __init__(self) -> None:
        self.objects: dict[tuple[Bucket, str], bytes] = {}
        self.puts: list[tuple[Bucket, str, str]] = []
        self.deleted: list[tuple[Bucket, str]] = []
        self.fail_on_get: str | None = None
        self.fail_on_delete: str | None = None
        self.on_get: object | None = None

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
        self.objects[(bucket, key)] = data
        self.puts.append((bucket, key, content_type))

    def get_bytes(self, bucket: Bucket, key: str) -> bytes:
        if callable(self.on_get):
            self.on_get(bucket, key)
        if self.fail_on_get is not None:
            raise ObjectStoreError(self.fail_on_get)
        try:
            return self.objects[(bucket, key)]
        except KeyError:
            raise ObjectStoreError("NoSuchKey") from None

    def delete(self, bucket: Bucket, key: str) -> None:
        if self.fail_on_delete is not None:
            raise ObjectStoreError(self.fail_on_delete)
        self.deleted.append((bucket, key))
        self.objects.pop((bucket, key), None)


@dataclass
class ScriptedSpeechRecognitionAdapter:
    """Offline fake provider returning fixed results or raising fixed errors."""

    results: list[object] = field(default_factory=list)
    requests: list[dict[str, object]] = field(default_factory=list)
    on_call: object | None = None

    def queue(self, item: object) -> None:
        self.results.append(item)

    def transcribe(
        self,
        audio: bytes,
        *,
        mime_type: str,
        idempotency_key: str,
    ) -> SpeechRecognitionResult:
        self.requests.append(
            {
                "audio": audio,
                "mime_type": mime_type,
                "idempotency_key": idempotency_key,
            }
        )
        if callable(self.on_call):
            self.on_call()
        if not self.results:
            return SpeechRecognitionResult(
                segments=(
                    RecognizedSegment(
                        speaker="clinician",
                        start_seconds=0.0,
                        end_seconds=2.5,
                        text="Take one tablet twice daily after food.",
                        confidence=0.94,
                    ),
                )
            )
        result = self.results.pop(0)
        if isinstance(result, BaseException):
            raise result
        if isinstance(result, SpeechRecognitionResult):
            return result
        if callable(result):
            return result(audio, mime_type, idempotency_key)  # type: ignore[no-any-return]
        raise AssertionError("unsupported scripted result")


def make_wav(
    *,
    seconds: float = 2.0,
    amplitude: float = 12000.0,
    sample_rate: int = 8000,
    append_marker: bool = False,
) -> bytes:
    """Build a mono 16-bit PCM WAV; amplitude 0 produces digital silence."""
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
    patient = client.post(f"/consultations/{consultation_id}/consent/patient", headers=headers)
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
):
    request_headers = session_headers() if headers is None else dict(headers)
    if correlation_id is not None:
        request_headers["X-Correlation-ID"] = correlation_id
    payload = make_wav() if data is None else data
    return client.post(
        f"/consultations/{consultation_id}/recording",
        headers=request_headers,
        data={"durationSeconds": str(duration_seconds), "mimeType": mime_type},
        files={"file": ("recording.wav", payload, mime_type)},
    )


def accepted_recording(
    client: TestClient,
    *,
    session_key: str = SESSION_KEY,
    duration_seconds: int = 2,
) -> tuple[str, str]:
    consultation_id, token = start_consultation(client, session_key=session_key)
    grant_dual_consent(client, consultation_id, session_key=session_key)
    response = upload_recording(
        client,
        consultation_id,
        duration_seconds=duration_seconds,
        headers=session_headers(session_key),
    )
    assert response.status_code == 201, response.text
    assert response.json()["recording"]["status"] == "accepted"
    return consultation_id, token


def load_recording_count(session_factory: sessionmaker[Session]) -> int:
    with session_factory() as session:
        return len(list(session.scalars(select(Recording))))


def load_recording(
    session_factory: sessionmaker[Session], consultation_id: str
) -> Recording | None:
    with session_factory() as session:
        return session.scalar(
            select(Recording).where(Recording.consultation_id == consultation_id)
        )


def load_job(
    session_factory: sessionmaker[Session], recording_id: str
) -> TranscriptionJob | None:
    with session_factory() as session:
        return session.scalar(
            select(TranscriptionJob).where(TranscriptionJob.recording_id == recording_id)
        )


def load_segments(
    session_factory: sessionmaker[Session], consultation_id: str
) -> list[TranscriptSegment]:
    with session_factory() as session:
        return list(
            session.scalars(
                select(TranscriptSegment)
                .where(TranscriptSegment.consultation_id == consultation_id)
                .order_by(
                    TranscriptSegment.start_seconds.asc(),
                    TranscriptSegment.created_at.asc(),
                    TranscriptSegment.id.asc(),
                )
            )
        )


def assert_error_envelope(body: dict[str, object], correlation_id: str, code: str) -> None:
    error = body["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    assert set(error) <= {"code", "message", "correlationId", "retryable"}


def seed_consultation_state(
    session_factory: sessionmaker[Session],
    *,
    consultation_id: str,
    consultation_status: str,
    recording_status: str | None,
    rejection_reason: str | None = None,
    uploaded_at: datetime | None = None,
    expires_at: datetime | None = None,
) -> Recording | None:
    """Seed a consultation and optional recording directly for edge-state tests."""
    uploaded = uploaded_at or NOW
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = consultation_status
        consultation.updated_at = NOW
        recording: Recording | None = None
        if recording_status is not None:
            recording = session.scalar(
                select(Recording).where(Recording.consultation_id == consultation_id)
            )
            if recording is None:
                recording = Recording(
                    id=f"rec-{consultation_id}",
                    consultation_id=consultation_id,
                    object_key=f"audio/{consultation_id}/rec.webm",
                    duration_seconds=120,
                    mime_type="audio/webm",
                    size_bytes=2048,
                    status=recording_status,
                    rejection_reason=rejection_reason,
                    uploaded_at=uploaded,
                    expires_at=expires_at or uploaded + timedelta(hours=24),
                )
                session.add(recording)
            else:
                recording.status = recording_status
                recording.rejection_reason = rejection_reason
                if uploaded_at is not None:
                    recording.uploaded_at = uploaded_at
                if expires_at is not None:
                    recording.expires_at = expires_at
        session.commit()
        return recording
