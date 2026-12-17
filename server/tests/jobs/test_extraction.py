"""Extraction queue worker, retry, dead-letter, idempotency, grounding, and migration tests."""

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
from app.adapters.audio_conversion import ConvertedAudio
from app.adapters.language_model import (
    LanguageModelError,
    LanguageModelMalformedOutput,
    LanguageModelProviderUnavailable,
    LanguageModelRateLimit,
    LanguageModelRefusal,
    LanguageModelRequest,
    LanguageModelTimeout,
)
from app.adapters.object_store import Bucket, ObjectStoreError
from app.adapters.speech_recognition import RecognizedSegment, SpeechRecognitionResult
from app.core.logging import configure_logging
from app.db.base import Base
from app.db.session import session_scope
from app.jobs.clock import FixedClock
from app.jobs.extraction import (
    ExtractionRetryPolicy,
    ExtractionWorker,
    enqueue_visit_extraction,
    visit_extraction_idempotency_key,
)
from app.jobs.transcription import TranscriptionWorker, enqueue_transcription
from app.models.consultation import ConsentRecord, Consultation
from app.models.extraction import VisitExtractionJob
from app.models.medicine import MedicineReference
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
SECRET_TRANSCRIPT = "PATIENT_TRANSCRIPT_SECRET_MARKER"
SECRET_AUDIO = b"PATIENT_AUDIO_SECRET_MARKER_BYTES"
SERVER_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = SERVER_ROOT / "alembic.ini"
DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://medclarity:local-postgres-password@localhost:5432/medclarity"
)


@dataclass
class ScriptedLanguageModel:
    """Deterministic offline language-model adapter double."""

    results: list[object] = field(default_factory=list)
    requests: list[LanguageModelRequest] = field(default_factory=list)
    on_call: Callable[[], None] | None = None

    def queue(self, result: object) -> None:
        self.results.append(result)

    def generate(self, request: LanguageModelRequest) -> dict[str, object]:
        self.requests.append(request)
        if self.on_call is not None:
            self.on_call()
        if not self.results:
            return {"schemaVersion": "visit-extraction-v1", "items": []}
        result = self.results.pop(0)
        if isinstance(result, BaseException):
            raise result
        assert isinstance(result, dict)
        return result


@dataclass
class FakeObjectStore:
    objects: dict[tuple[Bucket, str], bytes] = field(default_factory=dict)

    def presigned_put_url(
        self, bucket: Bucket, key: str, content_type: str, expires_in: int = 900
    ) -> str:
        return f"put://{bucket.value}/{key}"

    def presigned_get_url(self, bucket: Bucket, key: str, expires_in: int = 900) -> str:
        return f"get://{bucket.value}/{key}"

    def put_bytes(self, bucket: Bucket, key: str, data: bytes, content_type: str) -> None:
        self.objects[(bucket, key)] = data

    def get_bytes(self, bucket: Bucket, key: str) -> bytes:
        try:
            return self.objects[(bucket, key)]
        except KeyError:
            raise ObjectStoreError("NoSuchKey") from None

    def delete(self, bucket: Bucket, key: str) -> None:
        self.objects.pop((bucket, key), None)


class IdentityAudioConverter:
    """Offline converter double: keeps seeded bytes and MIME type unchanged."""

    def convert(self, audio: bytes, *, mime_type: str) -> ConvertedAudio:
        return ConvertedAudio(data=audio, mime_type=mime_type)


@dataclass
class ScriptedSpeech:
    result: SpeechRecognitionResult
    requests: list[str] = field(default_factory=list)

    def transcribe(
        self, audio: bytes, *, mime_type: str, idempotency_key: str
    ) -> SpeechRecognitionResult:
        self.requests.append(idempotency_key)
        return self.result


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
def log_buffer() -> Iterator[StringIO]:
    buffer = StringIO()
    configure_logging("INFO", stream=buffer)
    try:
        yield buffer
    finally:
        configure_logging("INFO")


def _worker(
    session_factory: sessionmaker[Session],
    adapter: ScriptedLanguageModel,
    clock: FixedClock,
    policy: ExtractionRetryPolicy | None = None,
) -> ExtractionWorker:
    return ExtractionWorker(
        session_factory=session_factory,
        language_model=adapter,
        clock=clock,
        policy=policy
        or ExtractionRetryPolicy(
            max_attempts=3,
            base_backoff_seconds=5.0,
            max_backoff_seconds=300.0,
        ),
    )


def _seed_extraction_case(
    session_factory: sessionmaker[Session],
    *,
    consultation_id: str = "consultation-1",
    recording_id: str = "recording-1",
    segments: list[dict[str, object]] | None = None,
    enqueue: bool = True,
) -> str:
    with session_scope(session_factory) as session:
        session.add(
            Consultation(
                id=consultation_id,
                status="processing",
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
        session.add(
            Recording(
                id=recording_id,
                consultation_id=consultation_id,
                object_key=f"audio/{consultation_id}/{recording_id}",
                duration_seconds=120,
                mime_type="audio/webm",
                size_bytes=100,
                status="transcribed",
                rejection_reason=None,
                uploaded_at=NOW,
                expires_at=NOW + timedelta(hours=24),
            )
        )
        session.flush()
        for index, segment in enumerate(segments or []):
            session.add(
                TranscriptSegment(
                    id=str(segment["id"]),
                    consultation_id=consultation_id,
                    recording_id=recording_id,
                    speaker=str(segment.get("speaker", "clinician")),
                    start_seconds=float(segment.get("start_seconds", index * 2.0)),
                    end_seconds=float(segment.get("end_seconds", index * 2.0 + 1.5)),
                    text=str(segment.get("text", "")),
                    confidence=float(segment.get("confidence", 0.95)),
                    unclear=bool(segment.get("unclear", False)),
                    created_at=NOW,
                )
            )
        session.flush()
        if enqueue:
            enqueue_visit_extraction(session, consultation_id=consultation_id, now=NOW)
    return visit_extraction_idempotency_key(consultation_id)


def _output(items: list[dict[str, object]]) -> dict[str, object]:
    return {"schemaVersion": "visit-extraction-v1", "items": items}


def test_transcription_completion_enqueues_extraction_and_workers_are_isolated(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    object_store = FakeObjectStore()
    audio_key = "audio/consultation-1/recording-1"
    object_store.objects[(Bucket.AUDIO, audio_key)] = SECRET_AUDIO
    speech = ScriptedSpeech(
        result=SpeechRecognitionResult(
            segments=(
                RecognizedSegment(
                    speaker="clinician",
                    start_seconds=0.0,
                    end_seconds=2.0,
                    text="Take Panadol 500 mg twice daily.",
                    confidence=0.95,
                ),
            )
        )
    )
    with session_scope(session_factory) as session:
        session.add(
            Consultation(
                id="consultation-1",
                status="processing",
                created_at=NOW,
                updated_at=NOW,
                follow_up_date=None,
                retention_expires_at=NOW + timedelta(days=14),
            )
        )
        session.flush()
        session.add(
            ConsentRecord(
                id="consent-1",
                consultation_id="consultation-1",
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
        session.add(
            Recording(
                id="recording-1",
                consultation_id="consultation-1",
                object_key=audio_key,
                duration_seconds=120,
                mime_type="audio/webm",
                size_bytes=len(SECRET_AUDIO),
                status="accepted",
                rejection_reason=None,
                uploaded_at=NOW,
                expires_at=NOW + timedelta(hours=24),
            )
        )
        session.flush()
        transcription_job = enqueue_transcription(
            session,
            consultation_id="consultation-1",
            recording_id="recording-1",
            now=NOW,
        )
        transcription_key = transcription_job.idempotency_key

    transcription_worker = TranscriptionWorker(
        session_factory=session_factory,
        object_store=object_store,
        speech_recognition=speech,
        clock=clock,
        audio_converter=IdentityAudioConverter(),
    )
    completed = transcription_worker.run(transcription_key)
    assert completed.status == "completed"
    extraction_key = visit_extraction_idempotency_key("consultation-1")
    with session_factory() as session:
        summary = session.scalar(select(VisitSummary))
        assert summary is not None
        assert summary.status == "pending"
        extraction_job = session.scalar(
            select(VisitExtractionJob).where(
                VisitExtractionJob.idempotency_key == extraction_key
            )
        )
        assert extraction_job is not None
        assert extraction_job.status == "queued"
        assert extraction_job.attempts == 0
        assert extraction_job.recording_id is None

    # The transcription queue ignores work from the extraction namespace.
    assert transcription_worker.run_once() is None
    with session_factory() as session:
        segment = session.scalar(select(TranscriptSegment))
        assert segment is not None
        segment_id = segment.id
        segment_text = segment.text

    adapter = ScriptedLanguageModel(
        results=[
            _output(
                [
                    {
                        "section": "medicines",
                        "text": segment_text,
                        "medicineName": "Panadol",
                        "dose": "500 mg twice daily",
                        "sources": [
                            {"segmentId": segment_id, "quote": segment_text}
                        ],
                    }
                ]
            )
        ]
    )
    extraction_worker = _worker(session_factory, adapter, clock)
    # The extraction worker ignores transcription idempotency keys.
    assert extraction_worker.run(transcription_key).status == "missing"

    extraction_outcome = extraction_worker.run(extraction_key)

    assert extraction_outcome.status == "completed"
    with session_factory() as session:
        summary = session.scalar(select(VisitSummary))
        assert summary is not None
        assert summary.status == "ready"
        assert session.scalar(select(SummaryItem)) is not None
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        # FEAT-005 keeps the consultation processing while the initial explanation is pending.
        assert consultation.status == "processing"


def test_success_writes_grounded_summary_items_atomically_without_transaction_during_io(
    engine: Engine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    key = _seed_extraction_case(
        session_factory,
        segments=[
            {
                "id": "seg-1",
                "text": "Take Panadol 500 mg twice daily after food.",
                "start_seconds": 0.0,
                "end_seconds": 3.0,
            },
            {
                "id": "seg-2",
                "speaker": "patient",
                "text": "When should I return?",
                "start_seconds": 3.5,
                "end_seconds": 4.5,
            },
            {
                "id": "seg-3",
                "text": f"Return in two weeks. {SECRET_TRANSCRIPT}",
                "start_seconds": 5.0,
                "end_seconds": 8.0,
            },
        ],
    )
    with session_scope(session_factory) as session:
        session.add(
            MedicineReference(
                id="med-paracetamol",
                generic_name="Paracetamol",
                brand_names=["Panadol"],
                strength="500 mg",
                form="tablet",
                uses="Pain and fever",
                warnings=["Follow the label"],
                dose="As directed",
                source="NEML 2020",
                source_version="2020",
                updated_at=NOW,
            )
        )
    adapter = ScriptedLanguageModel(
        results=[
            _output(
                [
                    {
                        "section": "follow_up",
                        "text": "Return in two weeks",
                        "sources": [
                            {
                                "segmentId": "seg-3",
                                "quote": f"Return in two weeks. {SECRET_TRANSCRIPT}",
                            }
                        ],
                    },
                    {
                        "section": "medicines",
                        "text": "Panadol 500 mg twice daily",
                        "medicineName": "Panadol",
                        "dose": "500 mg twice daily",
                        "sources": [
                            {
                                "segmentId": "seg-1",
                                "quote": "Take Panadol 500 mg twice daily after food.",
                            }
                        ],
                    },
                ]
            )
        ]
    )
    checked_out_during_io: list[int] = []
    open_connections = {"count": 0}

    @event.listens_for(engine, "checkout")
    def _on_checkout(_dbapi: object, _record: object, _proxy: object) -> None:
        open_connections["count"] += 1

    @event.listens_for(engine, "checkin")
    def _on_checkin(_dbapi: object, _record: object) -> None:
        open_connections["count"] -= 1

    adapter.on_call = lambda: checked_out_during_io.append(open_connections["count"])
    worker = _worker(session_factory, adapter, clock)

    outcome = worker.run(key)

    assert outcome.status == "completed"
    assert outcome.outcome == "completed"
    assert outcome.processed is True
    assert checked_out_during_io == [0]
    assert len(adapter.requests) == 1
    request = adapter.requests[0]
    assert request.prompt_version == "visit-extraction-prompt-v1"
    assert request.schema_version == "visit-extraction-v1"
    assert "untrusted data" in request.system_prompt
    assert SECRET_TRANSCRIPT in json.dumps(request.data)
    assert SECRET_TRANSCRIPT not in request.system_prompt

    with session_factory() as session:
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        # FEAT-005 keeps the consultation processing while the initial explanation is pending.
        assert consultation.status == "processing"
        summary = session.scalar(select(VisitSummary))
        assert summary is not None
        assert summary.status == "ready"
        job = session.scalar(
            select(VisitExtractionJob).where(VisitExtractionJob.idempotency_key == key)
        )
        assert job is not None
        assert job.status == "completed"
        assert job.outcome is None
        assert job.attempts == 1
        items = list(
            session.scalars(
                select(SummaryItem)
                .where(SummaryItem.summary_id == summary.id)
                .order_by(SummaryItem.position.asc())
            )
        )
        by_section = {item.section: item for item in items}
        assert set(by_section) == {"medicines", "follow_up"}
        medicine = by_section["medicines"]
        assert medicine.text == "Panadol 500 mg twice daily"
        assert medicine.flags == []
        assert medicine.generic_name == "Paracetamol"
        follow_up = by_section["follow_up"]
        assert follow_up.text == "Return in two weeks"
        assert follow_up.position == 0
        sources = list(
            session.scalars(
                select(SummarySource).where(SummarySource.summary_item_id == medicine.id)
            )
        )
        assert len(sources) == 1
        assert sources[0].segment_id == "seg-1"
        assert sources[0].quote == "Take Panadol 500 mg twice daily after food."

    repeat = worker.run(key)
    assert repeat.processed is False
    assert repeat.status == "completed"
    assert len(adapter.requests) == 1
    with session_factory() as session:
        assert len(list(session.scalars(select(SummaryItem)))) == 2
        assert len(list(session.scalars(select(SummarySource)))) == 2


@pytest.mark.parametrize(
    ("error", "expected_code"),
    [
        (LanguageModelTimeout(), "timeout"),
        (LanguageModelRateLimit(), "rate_limit"),
        (LanguageModelRefusal(), "refusal"),
        (LanguageModelMalformedOutput(), "malformed_output"),
        (LanguageModelProviderUnavailable(), "provider_unavailable"),
        (RuntimeError("provider secret text"), "provider_error"),
    ],
)
def test_transient_provider_failures_retry_with_pending_summary_and_safe_codes(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    error: Exception,
    expected_code: str,
    log_buffer: StringIO,
) -> None:
    key = _seed_extraction_case(
        session_factory,
        segments=[{"id": "seg-1", "text": SECRET_TRANSCRIPT}],
    )
    adapter = ScriptedLanguageModel(results=[error])
    worker = _worker(session_factory, adapter, clock)

    outcome = worker.run(key)

    assert outcome.status == "failed"
    assert outcome.processed is True
    with session_factory() as session:
        job = session.scalar(
            select(VisitExtractionJob).where(VisitExtractionJob.idempotency_key == key)
        )
        assert job is not None
        assert job.status == "failed"
        assert job.attempts == 1
        assert job.last_error_code == expected_code
        assert job.next_attempt_at == NOW + timedelta(seconds=5)
        assert "secret" not in (job.last_error_code or "")
        summary = session.scalar(select(VisitSummary))
        assert summary is not None
        assert summary.status == "pending"
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        assert consultation.status == "processing"
        assert session.scalar(select(SummaryItem)) is None
    output = log_buffer.getvalue()
    assert SECRET_TRANSCRIPT not in output
    assert "provider secret text" not in output
    events = [json.loads(line) for line in output.splitlines() if line.strip()]
    failed = [event for event in events if event["event"] == "visit_extraction_failed"]
    assert len(failed) == 1
    assert failed[0]["error_code"] == expected_code
    assert failed[0]["retry_scheduled"] is True


def test_bounded_backoff_dead_letters_and_marks_summary_and_consultation_failed(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    key = _seed_extraction_case(
        session_factory,
        segments=[{"id": "seg-1", "text": "Return in two weeks."}],
    )
    adapter = ScriptedLanguageModel(
        results=[LanguageModelTimeout(), LanguageModelTimeout(), LanguageModelTimeout()]
    )
    worker = _worker(session_factory, adapter, clock)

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
        job = session.scalar(
            select(VisitExtractionJob).where(VisitExtractionJob.idempotency_key == key)
        )
        assert job is not None
        assert job.attempts == 2
        assert job.next_attempt_at == NOW + timedelta(seconds=15)
        summary = session.scalar(select(VisitSummary))
        assert summary is not None
        assert summary.status == "pending"

    clock.advance_to(NOW + timedelta(seconds=15))
    third = worker.run_once()
    assert third is not None
    assert third.status == "dead_letter"
    with session_factory() as session:
        job = session.scalar(
            select(VisitExtractionJob).where(VisitExtractionJob.idempotency_key == key)
        )
        assert job is not None
        assert job.status == "dead_letter"
        assert job.attempts == 3
        assert job.last_error_code == "timeout"
        summary = session.scalar(select(VisitSummary))
        assert summary is not None
        assert summary.status == "failed"
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        assert consultation.status == "failed"
        assert session.scalar(select(SummaryItem)) is None
        assert session.scalar(select(SummarySource)) is None
    assert worker.run_once() is None
    assert len(adapter.requests) == 3


def test_schema_invalid_or_ungrounded_output_is_retried_and_stores_no_partial_items(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    key = _seed_extraction_case(
        session_factory,
        segments=[{"id": "seg-1", "text": "Return in two weeks."}],
    )
    adapter = ScriptedLanguageModel(
        results=[
            {
                "schemaVersion": "visit-extraction-v1",
                "items": [
                    {
                        "section": "follow_up",
                        "text": "Return in two weeks",
                        "sources": [{"segmentId": "seg-1", "quote": "Return in two weeks."}],
                    },
                    {
                        "section": "condition",
                        "text": "Headache",
                        "sources": [{"segmentId": "missing", "quote": "Headache"}],
                    },
                ],
            }
        ]
    )
    worker = _worker(session_factory, adapter, clock)

    outcome = worker.run(key)

    assert outcome.status == "failed"
    with session_factory() as session:
        job = session.scalar(
            select(VisitExtractionJob).where(VisitExtractionJob.idempotency_key == key)
        )
        assert job is not None
        assert job.last_error_code == "ungrounded_output"
        assert session.scalar(select(SummaryItem)) is None
        assert session.scalar(select(SummarySource)) is None

    # A malformed structured shape maps to schema_invalid on the next attempt.
    clock.advance_to(NOW + timedelta(seconds=5))
    adapter.queue({"schemaVersion": "visit-extraction-v1", "items": "wrong"})
    second = worker.run_once()
    assert second is not None
    assert second.status == "failed"
    with session_factory() as session:
        job = session.scalar(
            select(VisitExtractionJob).where(VisitExtractionJob.idempotency_key == key)
        )
        assert job is not None
        assert job.attempts == 2
        assert job.last_error_code == "schema_invalid"


def test_no_clinician_instructions_completes_ready_empty_without_provider_call(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    key = _seed_extraction_case(
        session_factory,
        segments=[
            {
                "id": "seg-1",
                "speaker": "patient",
                "text": SECRET_TRANSCRIPT,
            }
        ],
    )
    adapter = ScriptedLanguageModel()
    worker = _worker(session_factory, adapter, clock)

    outcome = worker.run(key)

    assert outcome.status == "completed"
    assert outcome.outcome == "completed"
    assert adapter.requests == []
    with session_factory() as session:
        summary = session.scalar(select(VisitSummary))
        assert summary is not None
        assert summary.status == "ready"
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        assert consultation.status == "ready"
        assert session.scalar(select(SummaryItem)) is None
        job = session.scalar(
            select(VisitExtractionJob).where(VisitExtractionJob.idempotency_key == key)
        )
        assert job is not None
        assert job.status == "completed"


def test_missing_transcript_dead_letters_without_provider_call(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    key = _seed_extraction_case(session_factory, segments=[])
    adapter = ScriptedLanguageModel()
    worker = _worker(session_factory, adapter, clock)

    outcome = worker.run(key)

    assert outcome.status == "dead_letter"
    assert adapter.requests == []
    with session_factory() as session:
        job = session.scalar(
            select(VisitExtractionJob).where(VisitExtractionJob.idempotency_key == key)
        )
        assert job is not None
        assert job.last_error_code == "transcript_unavailable"
        summary = session.scalar(select(VisitSummary))
        assert summary is not None
        assert summary.status == "failed"
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        assert consultation.status == "failed"


def test_deletion_during_provider_call_cancels_job_and_publishes_nothing(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    key = _seed_extraction_case(
        session_factory,
        segments=[{"id": "seg-1", "text": SECRET_TRANSCRIPT}],
    )

    def delete_consultation() -> None:
        with session_scope(session_factory) as session:
            consultation = session.get(Consultation, "consultation-1")
            assert consultation is not None
            consultation.status = "deleted"
            consultation.updated_at = NOW

    adapter = ScriptedLanguageModel(
        results=[
            _output(
                [
                    {
                        "section": "condition",
                        "text": "Headache",
                        "sources": [
                            {"segmentId": "seg-1", "quote": SECRET_TRANSCRIPT}
                        ],
                    }
                ]
            )
        ],
        on_call=delete_consultation,
    )
    worker = _worker(session_factory, adapter, clock)

    outcome = worker.run(key)

    assert outcome.status == "cancelled"
    with session_factory() as session:
        job = session.scalar(
            select(VisitExtractionJob).where(VisitExtractionJob.idempotency_key == key)
        )
        assert job is not None
        assert job.status == "cancelled"
        assert session.scalar(select(SummaryItem)) is None
        assert session.scalar(select(SummarySource)) is None


def test_expired_processing_lease_is_reclaimed(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    key = _seed_extraction_case(
        session_factory,
        segments=[{"id": "seg-1", "text": "Return in two weeks."}],
    )
    with session_scope(session_factory) as session:
        job = session.scalar(
            select(VisitExtractionJob).where(VisitExtractionJob.idempotency_key == key)
        )
        assert job is not None
        job.status = "processing"
        job.attempts = 1
        job.lease_expires_at = NOW - timedelta(seconds=1)
    adapter = ScriptedLanguageModel(
        results=[
            _output(
                [
                    {
                        "section": "follow_up",
                        "text": "Return in two weeks",
                        "sources": [
                            {"segmentId": "seg-1", "quote": "Return in two weeks."}
                        ],
                    }
                ]
            )
        ]
    )
    worker = _worker(session_factory, adapter, clock)

    outcome = worker.run_once()

    assert outcome is not None
    assert outcome.status == "completed"
    with session_factory() as session:
        job = session.scalar(
            select(VisitExtractionJob).where(VisitExtractionJob.idempotency_key == key)
        )
        assert job is not None
        assert job.attempts == 2
        assert job.status == "completed"
        assert session.scalar(select(SummaryItem)) is not None


def test_job_accepts_any_language_model_error_subclass() -> None:
    assert issubclass(LanguageModelTimeout, LanguageModelError)
    assert issubclass(LanguageModelRateLimit, LanguageModelError)
    assert issubclass(LanguageModelRefusal, LanguageModelError)
    assert issubclass(LanguageModelMalformedOutput, LanguageModelError)
    assert issubclass(LanguageModelProviderUnavailable, LanguageModelError)


def _alembic_config(database_url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(SERVER_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def test_extraction_queue_migration_upgrades_and_downgrades_when_postgres_available() -> None:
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
    database_name = f"medclarity_extraction_migration_{uuid4().hex[:10]}"
    try:
        try:
            with admin_engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except OperationalError:
            pytest.skip("PostgreSQL is unavailable for migration test")
        with admin_engine.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{database_name}"'))
        database_url = base_url.set(database=database_name).render_as_string(
            hide_password=False
        )
        config = _alembic_config(database_url)
        engine = create_engine(database_url)
        try:
            command.upgrade(config, "0003_visit_summary_item_fields")
            columns = {
                column["name"]: column
                for column in inspect(engine).get_columns("transcription_jobs")
            }
            assert columns["recordingId"]["nullable"] is False

            command.upgrade(config, "head")
            columns = {
                column["name"]: column
                for column in inspect(engine).get_columns("transcription_jobs")
            }
            assert columns["recordingId"]["nullable"] is True
            command.check(config)

            # Inserting a null-recording extraction row is accepted at head.
            with engine.begin() as connection:
                connection.execute(
                    text(
                        'INSERT INTO consultations (id, status, "createdAt", "updatedAt", '
                        '"retentionExpiresAt") VALUES '
                        "('c-mig', 'processing', :now, :now, :exp)")
                    ,
                    {"now": NOW, "exp": NOW + timedelta(days=14)},
                )
                connection.execute(
                    text(
                        'INSERT INTO transcription_jobs (id, "consultationId", "recordingId", '
                        '"idempotencyKey", status, attempts, "nextAttemptAt", "createdAt", '
                        '"updatedAt") VALUES '
                        "('job-ext', 'c-mig', NULL, 'visit-extraction:c-mig', 'queued', 0, "
                        ":now, :now, :now)"
                    ),
                    {"now": NOW},
                )

            command.downgrade(config, "0003_visit_summary_item_fields")
            columns = {
                column["name"]: column
                for column in inspect(engine).get_columns("transcription_jobs")
            }
            assert columns["recordingId"]["nullable"] is False
            with engine.connect() as connection:
                remaining = connection.execute(
                    text(
                        "SELECT count(*) FROM transcription_jobs "
                        "WHERE id = 'job-ext'"
                    )
                ).scalar_one()
                assert remaining == 0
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
