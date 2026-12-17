"""Transcription queue, worker, retry, dead-letter, idempotency, and migration tests."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, event, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
import app.models.transcription  # noqa: F401
from app.adapters.audio_conversion import AudioConversionError, ConvertedAudio
from app.adapters.object_store import Bucket, ObjectStoreError
from app.adapters.speech_recognition import (
    NoUsableSpeech,
    RecognizedSegment,
    SpeechRecognitionProviderUnavailable,
    SpeechRecognitionRateLimit,
    SpeechRecognitionRefusal,
    SpeechRecognitionResult,
    SpeechRecognitionTimeout,
)
from app.core.logging import configure_logging
from app.db.base import Base
from app.jobs.clock import FixedClock
from app.jobs.transcription import (
    TranscriptionRetryPolicy,
    TranscriptionWorker,
    enqueue_transcription,
    transcription_idempotency_key,
)
from app.models.consultation import ConsentRecord, Consultation
from app.models.recording import Recording, TranscriptSegment
from app.models.transcription import TranscriptionJob

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
SECRET_TRANSCRIPT = "PATIENT_TRANSCRIPT_SECRET_MARKER"
SECRET_AUDIO = b"PATIENT_AUDIO_SECRET_MARKER_BYTES"
SERVER_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = SERVER_ROOT / "alembic.ini"
DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://medclarity:local-postgres-password@localhost:5432/medclarity"
)


@dataclass
class FakeObjectStore:
    objects: dict[tuple[Bucket, str], bytes] = field(default_factory=dict)
    deleted: list[tuple[Bucket, str]] = field(default_factory=list)
    fail_on_get: str | None = None
    fail_on_delete: str | None = None
    on_get: Callable[[], None] | None = None
    on_delete: Callable[[], None] | None = None

    def presigned_put_url(
        self, bucket: Bucket, key: str, content_type: str, expires_in: int = 900
    ) -> str:
        return f"put://{bucket.value}/{key}?expires={expires_in}&type={content_type}"

    def presigned_get_url(self, bucket: Bucket, key: str, expires_in: int = 900) -> str:
        return f"get://{bucket.value}/{key}?expires={expires_in}"

    def put_bytes(self, bucket: Bucket, key: str, data: bytes, content_type: str) -> None:
        self.objects[(bucket, key)] = data

    def get_bytes(self, bucket: Bucket, key: str) -> bytes:
        if self.on_get is not None:
            self.on_get()
        if self.fail_on_get is not None:
            raise ObjectStoreError(self.fail_on_get)
        try:
            return self.objects[(bucket, key)]
        except KeyError:
            raise ObjectStoreError("NoSuchKey") from None

    def delete(self, bucket: Bucket, key: str) -> None:
        if self.on_delete is not None:
            self.on_delete()
        if self.fail_on_delete is not None:
            raise ObjectStoreError(self.fail_on_delete)
        self.deleted.append((bucket, key))
        self.objects.pop((bucket, key), None)


@dataclass
class ScriptedAdapter:
    results: list[object] = field(default_factory=list)
    requests: list[str] = field(default_factory=list)
    audio_requests: list[tuple[bytes, str]] = field(default_factory=list)
    on_call: Callable[[], None] | None = None

    def transcribe(
        self,
        audio: bytes,
        *,
        mime_type: str,
        idempotency_key: str,
    ) -> SpeechRecognitionResult:
        self.requests.append(idempotency_key)
        self.audio_requests.append((audio, mime_type))
        if self.on_call is not None:
            self.on_call()
        if not self.results:
            return SpeechRecognitionResult(
                segments=(
                    RecognizedSegment(
                        speaker="clinician",
                        start_seconds=0.0,
                        end_seconds=2.0,
                        text=SECRET_TRANSCRIPT,
                        confidence=0.94,
                    ),
                )
            )
        result = self.results.pop(0)
        if isinstance(result, BaseException):
            raise result
        assert isinstance(result, SpeechRecognitionResult)
        return result


@dataclass
class FakeAudioConverter:
    """Offline converter double: identity by default, or fixed converted bytes."""

    calls: list[tuple[bytes, str]] = field(default_factory=list)
    converted: bytes | None = None
    fail: bool = False

    def convert(self, audio: bytes, *, mime_type: str) -> ConvertedAudio:
        self.calls.append((audio, mime_type))
        if self.fail:
            raise AudioConversionError()
        if self.converted is not None:
            return ConvertedAudio(data=self.converted, mime_type="audio/wav")
        return ConvertedAudio(data=audio, mime_type=mime_type)


def _enable_sqlite_foreign_keys(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _set_pragma(dbapi_connection: object, _connection_record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


@pytest.fixture()
def engine() -> Iterator[Engine]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    _enable_sqlite_foreign_keys(engine)
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@pytest.fixture()
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture()
def object_store() -> FakeObjectStore:
    return FakeObjectStore()


def _seed_job(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    *,
    consultation_id: str = "consultation-1",
    recording_id: str = "recording-1",
    uploaded_at: datetime = NOW,
    expires_at: datetime | None = None,
    consultation_status: str = "processing",
    recording_status: str = "accepted",
    mime_type: str = "audio/webm",
) -> str:
    key = transcription_idempotency_key(recording_id)
    object_key = f"audio/{consultation_id}/{recording_id}"
    object_store.objects[(Bucket.AUDIO, object_key)] = SECRET_AUDIO
    with session_factory() as session:
        session.add(
            Consultation(
                id=consultation_id,
                status=consultation_status,
                created_at=NOW,
                updated_at=NOW,
                follow_up_date=None,
                retention_expires_at=NOW + timedelta(days=14),
            )
        )
        session.flush()
        session.add(
            ConsentRecord(
                id=f"consent-{consultation_id}",
                consultation_id=consultation_id,
                patient_consented=True,
                clinician_consented=True,
                patient_consented_at=NOW,
                clinician_consented_at=NOW,
                consent_method="screen",
                declined_at=None,
                revoked_at=None,
                created_at=NOW,
            )
        )
        session.flush()
        session.add(
            Recording(
                id=recording_id,
                consultation_id=consultation_id,
                object_key=object_key,
                duration_seconds=120,
                mime_type=mime_type,
                size_bytes=len(SECRET_AUDIO),
                status=recording_status,
                rejection_reason=None,
                uploaded_at=uploaded_at,
                expires_at=expires_at or uploaded_at + timedelta(hours=24),
            )
        )
        session.flush()
        enqueue_transcription(
            session,
            consultation_id=consultation_id,
            recording_id=recording_id,
            now=uploaded_at,
        )
        session.commit()
    return key


def _worker(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    adapter: ScriptedAdapter,
    clock: FixedClock,
    policy: TranscriptionRetryPolicy | None = None,
    converter: FakeAudioConverter | None = None,
) -> TranscriptionWorker:
    return TranscriptionWorker(
        session_factory=session_factory,
        object_store=object_store,
        speech_recognition=adapter,
        clock=clock,
        audio_converter=converter or FakeAudioConverter(),
        policy=policy
        or TranscriptionRetryPolicy(
            max_attempts=3, base_backoff_seconds=5.0, max_backoff_seconds=300.0
        ),
    )


def test_enqueue_is_idempotent_by_recording_and_rejects_invalid_keys(
    session_factory: sessionmaker[Session],
) -> None:
    with pytest.raises(ValueError):
        transcription_idempotency_key("")
    assert transcription_idempotency_key("rec-1") == "transcription:rec-1"

    with session_factory() as session:
        consultation = Consultation(
            id="c-1",
            status="processing",
            created_at=NOW,
            updated_at=NOW,
            follow_up_date=None,
            retention_expires_at=NOW + timedelta(days=14),
        )
        session.add(consultation)
        session.flush()
        session.add(
            Recording(
                id="r-1",
                consultation_id="c-1",
                object_key="audio/c-1/r-1",
                duration_seconds=10,
                mime_type="audio/webm",
                size_bytes=10,
                status="accepted",
                rejection_reason=None,
                uploaded_at=NOW,
                expires_at=NOW + timedelta(hours=24),
            )
        )
        session.flush()
        first = enqueue_transcription(
            session, consultation_id="c-1", recording_id="r-1", now=NOW
        )
        second = enqueue_transcription(
            session, consultation_id="c-1", recording_id="r-1", now=NOW
        )
        assert first.id == second.id
        session.commit()
        assert session.scalar(select(TranscriptionJob)) is not None
        assert (
            session.scalar(
                select(TranscriptionJob).where(
                    TranscriptionJob.idempotency_key == "transcription:r-1"
                )
            )
            == first
        )


def test_success_writes_ordered_segments_atomically_without_open_transaction_during_io(
    engine: Engine,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    adapter = ScriptedAdapter()
    adapter.results.append(
        SpeechRecognitionResult(
            segments=(
                RecognizedSegment(
                    speaker="patient",
                    start_seconds=5.0,
                    end_seconds=6.0,
                    text="second",
                    confidence=0.69,
                ),
                RecognizedSegment(
                    speaker="clinician",
                    start_seconds=0.0,
                    end_seconds=2.0,
                    text=SECRET_TRANSCRIPT,
                    confidence=0.94,
                ),
                RecognizedSegment(
                    speaker="clinician",
                    start_seconds=3.0,
                    end_seconds=4.0,
                    text="overlap",
                    confidence=0.95,
                    overlap=True,
                ),
            )
        )
    )
    checked_out_during_io: list[int] = []
    open_connections = {"count": 0}

    @event.listens_for(engine, "checkout")
    def _on_checkout(_dbapi: object, _record: object, _proxy: object) -> None:
        open_connections["count"] += 1

    @event.listens_for(engine, "checkin")
    def _on_checkin(_dbapi: object, _record: object) -> None:
        open_connections["count"] -= 1

    object_store.on_get = lambda: checked_out_during_io.append(open_connections["count"])
    adapter.on_call = lambda: checked_out_during_io.append(open_connections["count"])
    key = _seed_job(session_factory, object_store)
    worker = _worker(session_factory, object_store, adapter, clock)

    outcome = worker.run(key)

    assert outcome.status == "completed"
    assert outcome.outcome == "transcribed"
    assert outcome.processed is True
    assert checked_out_during_io == [0, 0]
    with session_factory() as session:
        segments = list(
            session.scalars(
                select(TranscriptSegment).order_by(TranscriptSegment.start_seconds.asc())
            )
        )
        assert [segment.text for segment in segments] == [
            SECRET_TRANSCRIPT,
            "overlap",
            "second",
        ]
        assert [segment.unclear for segment in segments] == [False, True, True]
        assert [segment.speaker for segment in segments] == [
            "clinician",
            "unclear",
            "patient",
        ]
        assert all(segment.created_at == NOW for segment in segments)
        recording = session.get(Recording, "recording-1")
        assert recording is not None
        assert recording.status == "transcribed"
        assert recording.expires_at == NOW + timedelta(hours=24)
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        assert consultation.status == "processing"
        job = session.scalar(select(TranscriptionJob))
        assert job is not None
        assert job.status == "completed"
        assert job.outcome == "transcribed"
        assert job.attempts == 1

    # Re-running a completed idempotency key skips provider work and adds no segments.
    repeat = worker.run(key)
    assert repeat.processed is False
    assert repeat.status == "completed"
    assert adapter.requests == [key]
    with session_factory() as session:
        assert len(list(session.scalars(select(TranscriptSegment)))) == 3


def test_no_speech_deletes_audio_rejects_recording_and_writes_no_segments(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    adapter = ScriptedAdapter(results=[NoUsableSpeech()])
    key = _seed_job(session_factory, object_store)
    worker = _worker(session_factory, object_store, adapter, clock)

    outcome = worker.run(key)

    assert outcome.status == "completed"
    assert outcome.outcome == "no_speech"
    assert object_store.deleted == [(Bucket.AUDIO, "audio/consultation-1/recording-1")]
    assert object_store.objects == {}
    with session_factory() as session:
        recording = session.get(Recording, "recording-1")
        assert recording is not None
        assert recording.status == "rejected"
        assert recording.rejection_reason == "no_speech"
        assert recording.expires_at == NOW
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        assert consultation.status == "recording"
        assert session.scalar(select(TranscriptSegment)) is None
        job = session.scalar(select(TranscriptionJob))
        assert job is not None
        assert job.status == "completed"
        assert job.outcome == "no_speech"

    repeat = worker.run(key)
    assert repeat.processed is False
    assert adapter.requests == [key]


def test_empty_or_invalid_segments_map_to_no_speech_or_malformed_failure(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    empty_adapter = ScriptedAdapter(
        results=[SpeechRecognitionResult(segments=())]
    )
    key = _seed_job(session_factory, object_store)
    worker = _worker(session_factory, object_store, empty_adapter, clock)
    outcome = worker.run(key)
    assert outcome.outcome == "no_speech"

    malformed_adapter = ScriptedAdapter(
        results=[
            SpeechRecognitionResult(
                segments=(
                    RecognizedSegment(
                        speaker="clinician",
                        start_seconds=0.0,
                        end_seconds=1.0,
                        text="bad",
                        confidence=1.5,
                    ),
                )
            )
        ]
    )
    key_two = _seed_job(
        session_factory,
        object_store,
        consultation_id="consultation-2",
        recording_id="recording-2",
    )
    worker_two = _worker(session_factory, object_store, malformed_adapter, clock)
    malformed = worker_two.run(key_two)
    assert malformed.status == "failed"
    with session_factory() as session:
        job = session.scalar(
            select(TranscriptionJob).where(TranscriptionJob.idempotency_key == key_two)
        )
        assert job is not None
        assert job.last_error_code == "malformed_output"
        recording = session.get(Recording, "recording-2")
        assert recording is not None
        assert recording.status == "accepted"
        consultation = session.get(Consultation, "consultation-2")
        assert consultation is not None
        assert consultation.status == "failed"
        assert session.scalar(select(TranscriptSegment)) is None


@pytest.mark.parametrize(
    ("error", "expected_code"),
    [
        (SpeechRecognitionTimeout(), "timeout"),
        (SpeechRecognitionRateLimit(), "rate_limit"),
        (SpeechRecognitionRefusal(), "refusal"),
        (SpeechRecognitionProviderUnavailable(), "provider_unavailable"),
        (RuntimeError("unexpected secret provider text"), "provider_error"),
    ],
)
def test_provider_failures_enter_retryable_failed_state_with_safe_codes(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
    error: Exception,
    expected_code: str,
) -> None:
    adapter = ScriptedAdapter(results=[error])
    key = _seed_job(session_factory, object_store)
    worker = _worker(session_factory, object_store, adapter, clock)

    outcome = worker.run(key)

    assert outcome.status == "failed"
    assert outcome.processed is True
    with session_factory() as session:
        job = session.scalar(select(TranscriptionJob))
        assert job is not None
        assert job.status == "failed"
        assert job.attempts == 1
        assert job.next_attempt_at == NOW + timedelta(seconds=5)
        assert job.last_error_code == expected_code
        assert "secret" not in (job.last_error_code or "")
        recording = session.get(Recording, "recording-1")
        assert recording is not None
        assert recording.status == "accepted"
        assert recording.expires_at == NOW + timedelta(hours=24)
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        assert consultation.status == "failed"
        assert session.scalar(select(TranscriptSegment)) is None


def test_exponential_backoff_dead_letter_and_idempotent_due_processing(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    adapter = ScriptedAdapter(
        results=[SpeechRecognitionTimeout(), SpeechRecognitionTimeout(), SpeechRecognitionTimeout()]
    )
    key = _seed_job(session_factory, object_store)
    worker = _worker(session_factory, object_store, adapter, clock)

    first = worker.run(key)
    assert first.status == "failed"
    skipped = worker.run(key)
    assert skipped.processed is False
    assert worker.run_once() is None

    clock.advance_to(NOW + timedelta(seconds=5))
    second = worker.run_once()
    assert second is not None
    assert second.status == "failed"
    with session_factory() as session:
        job = session.scalar(select(TranscriptionJob))
        assert job is not None
        assert job.attempts == 2
        assert job.next_attempt_at == NOW + timedelta(seconds=5 + 10)

    clock.advance_to(NOW + timedelta(seconds=15))
    third = worker.run_once()
    assert third is not None
    assert third.status == "dead_letter"
    with session_factory() as session:
        job = session.scalar(select(TranscriptionJob))
        assert job is not None
        assert job.status == "dead_letter"
        assert job.attempts == 3
        assert job.last_error_code == "timeout"
        recording = session.get(Recording, "recording-1")
        assert recording is not None
        assert recording.status == "accepted"
        assert recording.expires_at == NOW + timedelta(hours=24)
        assert session.scalar(select(TranscriptSegment)) is None
    assert worker.run_once() is None
    assert adapter.requests == [key, key, key]


def test_backoff_exceeding_audio_retention_dead_letters_immediately(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    adapter = ScriptedAdapter(
        results=[SpeechRecognitionTimeout(), SpeechRecognitionTimeout(), SpeechRecognitionTimeout()]
    )
    key = _seed_job(session_factory, object_store)
    worker = _worker(
        session_factory,
        object_store,
        adapter,
        clock,
        policy=TranscriptionRetryPolicy(
            max_attempts=5,
            base_backoff_seconds=90000.0,
            max_backoff_seconds=90000.0,
        ),
    )

    outcome = worker.run(key)

    assert outcome.status == "dead_letter"
    with session_factory() as session:
        job = session.scalar(select(TranscriptionJob))
        assert job is not None
        assert job.status == "dead_letter"
        assert job.attempts == 1


def test_webm_recording_is_converted_to_wav_before_the_adapter_call(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    adapter = ScriptedAdapter()
    converter = FakeAudioConverter(converted=b"converted-wav-bytes")
    key = _seed_job(session_factory, object_store)
    worker = _worker(session_factory, object_store, adapter, clock, converter=converter)

    outcome = worker.run(key)

    assert outcome.status == "completed"
    assert outcome.outcome == "transcribed"
    assert converter.calls == [(SECRET_AUDIO, "audio/webm")]
    assert adapter.audio_requests == [(b"converted-wav-bytes", "audio/wav")]


def test_wav_recording_passes_through_without_conversion(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    adapter = ScriptedAdapter()
    converter = FakeAudioConverter(converted=b"converted-wav-bytes")
    key = _seed_job(session_factory, object_store, mime_type="audio/wav")
    worker = _worker(session_factory, object_store, adapter, clock, converter=converter)

    outcome = worker.run(key)

    assert outcome.status == "completed"
    assert converter.calls == []
    assert adapter.audio_requests == [(SECRET_AUDIO, "audio/wav")]


def test_conversion_failure_never_calls_the_provider(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    adapter = ScriptedAdapter()
    converter = FakeAudioConverter(fail=True)
    key = _seed_job(session_factory, object_store)
    worker = _worker(session_factory, object_store, adapter, clock, converter=converter)

    outcome = worker.run(key)

    assert outcome.status == "failed"
    assert adapter.requests == []
    assert adapter.audio_requests == []
    with session_factory() as session:
        job = session.scalar(select(TranscriptionJob))
        assert job is not None
        assert job.last_error_code == "unsupported_format"
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        assert consultation.status == "failed"
        assert session.scalar(select(TranscriptSegment)) is None


def test_object_store_missing_audio_is_non_retryable_dead_letter_without_provider_call(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    adapter = ScriptedAdapter()
    key = _seed_job(session_factory, object_store)
    object_store.objects.clear()
    worker = _worker(session_factory, object_store, adapter, clock)

    outcome = worker.run(key)

    assert outcome.status == "dead_letter"
    assert adapter.requests == []
    with session_factory() as session:
        job = session.scalar(select(TranscriptionJob))
        assert job is not None
        assert job.status == "dead_letter"
        assert job.last_error_code == "audio_unavailable"
        recording = session.get(Recording, "recording-1")
        assert recording is not None
        assert recording.expires_at == NOW
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        assert consultation.status == "failed"


def test_object_store_transient_errors_are_retryable_and_no_speech_delete_failure_retries(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    adapter = ScriptedAdapter()
    key = _seed_job(session_factory, object_store)
    object_store.fail_on_get = "SlowDown"
    worker = _worker(session_factory, object_store, adapter, clock)
    outcome = worker.run(key)
    assert outcome.status == "failed"
    assert adapter.requests == []

    object_store.fail_on_get = None
    object_store.fail_on_delete = "AccessDenied"
    speech_adapter = ScriptedAdapter(results=[NoUsableSpeech()])
    key_two = _seed_job(
        session_factory,
        object_store,
        consultation_id="consultation-2",
        recording_id="recording-2",
    )
    worker_two = _worker(session_factory, object_store, speech_adapter, clock)
    no_speech = worker_two.run(key_two)
    assert no_speech.status == "failed"
    with session_factory() as session:
        recording = session.get(Recording, "recording-2")
        assert recording is not None
        assert recording.status == "accepted"
        assert session.scalar(select(TranscriptSegment)) is None


def test_revocation_cancels_job_and_cancel_during_provider_call_publishes_no_segments(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    adapter = ScriptedAdapter()
    key = _seed_job(session_factory, object_store)
    with session_factory() as session:
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        consultation.status = "deleted"
        session.commit()
    worker = _worker(session_factory, object_store, adapter, clock)
    outcome = worker.run(key)
    assert outcome.status == "cancelled"
    assert adapter.requests == []

    def revoke_during_call() -> None:
        with session_factory() as session:
            consultation = session.get(Consultation, "consultation-2")
            assert consultation is not None
            consultation.status = "deleted"
            recording = session.get(Recording, "recording-2")
            assert recording is not None
            recording.status = "deleted"
            session.commit()

    adapter_two = ScriptedAdapter(on_call=revoke_during_call)
    key_two = _seed_job(
        session_factory,
        object_store,
        consultation_id="consultation-2",
        recording_id="recording-2",
    )
    worker_two = _worker(session_factory, object_store, adapter_two, clock)
    cancelled = worker_two.run(key_two)
    assert cancelled.status == "cancelled"
    with session_factory() as session:
        segments = list(
            session.scalars(
                select(TranscriptSegment).where(
                    TranscriptSegment.consultation_id == "consultation-2"
                )
            )
        )
        assert segments == []


def test_expired_lease_is_reclaimed_and_credentials_never_logged(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    adapter = ScriptedAdapter()
    _seed_job(session_factory, object_store)
    with session_factory() as session:
        job = session.scalar(select(TranscriptionJob))
        assert job is not None
        job.status = "processing"
        job.attempts = 1
        job.lease_expires_at = NOW - timedelta(seconds=1)
        session.commit()
    worker = _worker(session_factory, object_store, adapter, clock)

    buffer = StringIO()
    configure_logging("INFO", stream=buffer)
    try:
        outcome = worker.run_once()
    finally:
        configure_logging("INFO")

    assert outcome is not None
    assert outcome.status == "completed"
    with session_factory() as session:
        job = session.scalar(select(TranscriptionJob))
        assert job is not None
        assert job.attempts == 2
        assert job.status == "completed"
    output = buffer.getvalue()
    for secret in (SECRET_TRANSCRIPT, SECRET_AUDIO.decode(), "audio/consultation-1/recording-1"):
        assert secret not in output
    events = [json.loads(line) for line in output.splitlines() if line.strip()]
    completed = [event for event in events if event["event"] == "transcription_completed"]
    assert len(completed) == 1
    assert completed[0]["correlation_id"]
    assert completed[0]["segment_count"] == 1
    assert "idempotency_key" not in completed[0]


def _alembic_config(database_url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(SERVER_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def test_transcription_queue_migration_upgrades_and_downgrades_when_postgres_available() -> None:
    base_url = make_url(
        os.environ.get("TEST_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
        or DEFAULT_DATABASE_URL
    )
    admin_engine = create_engine(
        base_url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 2},
    )
    database_name = f"medclarity_queue_migration_{uuid4().hex[:10]}"
    try:
        try:
            with admin_engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except OperationalError:
            pytest.skip("PostgreSQL is unavailable for migration test")
        with admin_engine.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{database_name}"'))
        database_url = base_url.set(database=database_name).render_as_string(hide_password=False)
        config = _alembic_config(database_url)
        engine = create_engine(database_url)
        try:
            command.upgrade(config, "head")
            tables = set(inspect(engine).get_table_names())
            assert "transcription_jobs" in tables
            assert "transcript_segments" in tables

            command.downgrade(config, "0001_initial_schema")
            downgraded = set(inspect(engine).get_table_names())
            assert "transcription_jobs" not in downgraded
            assert "transcript_segments" in downgraded

            command.upgrade(config, "head")
            assert "transcription_jobs" in set(inspect(engine).get_table_names())
        finally:
            engine.dispose()
    finally:
        try:
            with admin_engine.connect() as connection:
                connection.execute(
                    text(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = :name AND pid <> pg_backend_pid()"
                    ),
                    {"name": database_name},
                )
                connection.execute(text(f'DROP DATABASE IF EXISTS "{database_name}"'))
        except Exception:
            pass
        admin_engine.dispose()
