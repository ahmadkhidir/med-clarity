"""Explanation queue worker, extraction trigger, retry, grounding, and cancellation tests."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from io import StringIO

import pytest
from sqlalchemy import Engine, create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.adapters.language_model import (
    LanguageModelMalformedOutput,
    LanguageModelProviderUnavailable,
    LanguageModelRateLimit,
    LanguageModelRefusal,
    LanguageModelRequest,
    LanguageModelTimeout,
)
from app.adapters.object_store import Bucket
from app.adapters.speech_recognition import SpeechRecognitionResult
from app.core.logging import configure_logging
from app.db.base import Base
from app.db.session import session_scope
from app.jobs.clock import FixedClock
from app.jobs.explanation import (
    ExplanationRetryPolicy,
    ExplanationWorker,
    clear_explanations_for_consultation,
    enqueue_explanation,
    explanation_idempotency_key,
)
from app.jobs.extraction import (
    ExtractionWorker,
    enqueue_visit_extraction,
)
from app.models.consultation import ConsentRecord, Consultation
from app.models.explanation import (
    Explanation,
    ExplanationCitation,
    ExplanationJob,
    ExplanationStatement,
)
from app.models.medicine import MedicineReference
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
SECRET_TRANSCRIPT = "PATIENT_TRANSCRIPT_EXPLANATION_SECRET"
SECRET_SUMMARY_TEXT = "SUMMARY_EXPLANATION_SECRET_MARKER"
SECRET_EXPLANATION_TEXT = "EXPLANATION_OUTPUT_SECRET_MARKER"
SECRET_QUOTE = "REFERENCE_QUOTE_EXPLANATION_SECRET"


@dataclass
class ScriptedLanguageModel:
    results: list[object] = field(default_factory=list)
    requests: list[LanguageModelRequest] = field(default_factory=list)
    on_call: Callable[[], None] | None = None
    default_output: dict[str, object] = field(
        default_factory=lambda: {"schemaVersion": "visit-explanation-v1", "statements": []}
    )

    def queue(self, result: object) -> None:
        self.results.append(result)

    def generate(self, request: LanguageModelRequest) -> dict[str, object]:
        self.requests.append(request)
        if self.on_call is not None:
            self.on_call()
        if not self.results:
            return dict(self.default_output)
        result = self.results.pop(0)
        if isinstance(result, BaseException):
            raise result
        assert isinstance(result, dict)
        return result


@dataclass
class ScriptedSpeech:
    result: SpeechRecognitionResult
    requests: list[str] = field(default_factory=list)

    def transcribe(
        self, audio: bytes, *, mime_type: str, idempotency_key: str
    ) -> SpeechRecognitionResult:
        self.requests.append(idempotency_key)
        return self.result


@dataclass
class FakeObjectStore:
    objects: dict[tuple[Bucket, str], bytes] = field(default_factory=dict)

    def put_bytes(self, bucket: Bucket, key: str, data: bytes, content_type: str) -> None:
        self.objects[(bucket, key)] = data

    def get_bytes(self, bucket: Bucket, key: str) -> bytes:
        return self.objects[(bucket, key)]

    def delete(self, bucket: Bucket, key: str) -> None:
        self.objects.pop((bucket, key), None)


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
    policy: ExplanationRetryPolicy | None = None,
) -> ExplanationWorker:
    return ExplanationWorker(
        session_factory=session_factory,
        language_model=adapter,
        clock=clock,
        policy=policy
        or ExplanationRetryPolicy(
            max_attempts=3,
            base_backoff_seconds=5.0,
            max_backoff_seconds=300.0,
        ),
    )


def _seed_medicine_reference(
    session_factory: sessionmaker[Session],
    *,
    reference_id: str = "med-paracetamol",
    generic_name: str = "Paracetamol",
    brand_names: list[str] | None = None,
    uses: str = "Pain and fever",
    warnings: list[str] | None = None,
    dose: str = "As directed",
) -> None:
    with session_scope(session_factory) as session:
        session.add(
            MedicineReference(
                id=reference_id,
                generic_name=generic_name,
                brand_names=brand_names or ["Panadol"],
                strength="500 mg",
                form="tablet",
                uses=uses,
                warnings=warnings or ["Follow the label"],
                dose=dose,
                source="NEML 2020",
                source_version="2020",
                updated_at=NOW,
            )
        )


def _seed_explanation_case(
    session_factory: sessionmaker[Session],
    *,
    consultation_id: str = "consultation-1",
    enqueue: bool = True,
    consultation_status: str = "processing",
    summary_status: str = "ready",
    summary_items: list[dict[str, object]] | None = None,
    segments: list[dict[str, object]] | None = None,
    recording_duration: int = 120,
    revoked: bool = False,
    retention_delta: timedelta = timedelta(days=14),
) -> str:
    segment_specs = segments if segments is not None else [
        {
            "id": "seg-med",
            "text": "Take Panadol 500 mg twice daily.",
            "start_seconds": 0.0,
            "end_seconds": 3.0,
        },
        {
            "id": "seg-follow",
            "text": f"Return in two weeks. {SECRET_TRANSCRIPT}",
            "start_seconds": 4.0,
            "end_seconds": 6.0,
        },
    ]
    item_specs = summary_items if summary_items is not None else [
        {
            "id": "item-med",
            "section": "medicines",
            "text": f"Panadol 500 mg twice daily {SECRET_SUMMARY_TEXT}",
            "position": 0,
            "flags": [],
            "genericName": "Paracetamol",
            "sources": [
                {
                    "segmentId": "seg-med",
                    "quote": "Take Panadol 500 mg twice daily.",
                }
            ],
        },
        {
            "id": "item-follow",
            "section": "follow_up",
            "text": "Return in two weeks",
            "position": 0,
            "flags": [],
            "genericName": None,
            "sources": [{"segmentId": "seg-follow", "quote": "Return in two weeks."}],
        },
    ]
    with session_scope(session_factory) as session:
        session.add(
            Consultation(
                id=consultation_id,
                status=consultation_status,
                created_at=NOW,
                updated_at=NOW,
                follow_up_date=None,
                retention_expires_at=NOW + retention_delta,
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
                revoked_at=NOW if revoked else None,
                created_at=NOW,
            )
        )
        session.add(
            Recording(
                id=f"recording-{consultation_id}",
                consultation_id=consultation_id,
                object_key=f"audio/{consultation_id}/recording.webm",
                duration_seconds=recording_duration,
                mime_type="audio/webm",
                size_bytes=2048,
                status="transcribed",
                rejection_reason=None,
                uploaded_at=NOW,
                expires_at=NOW + timedelta(hours=24),
            )
        )
        session.flush()
        for segment in segment_specs:
            session.add(
                TranscriptSegment(
                    id=str(segment["id"]),
                    consultation_id=consultation_id,
                    recording_id=f"recording-{consultation_id}",
                    speaker=str(segment.get("speaker", "clinician")),
                    start_seconds=float(segment.get("start_seconds", 0.0)),
                    end_seconds=float(segment.get("end_seconds", 3.0)),
                    text=str(segment["text"]),
                    confidence=float(segment.get("confidence", 0.95)),
                    unclear=bool(segment.get("unclear", False)),
                    created_at=NOW,
                )
            )
        summary = VisitSummary(
            id=f"sum-{consultation_id}",
            consultation_id=consultation_id,
            status=summary_status,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(summary)
        session.flush()
        for item_spec in item_specs:
            item_id = str(item_spec["id"])
            session.add(
                SummaryItem(
                    id=item_id,
                    summary_id=summary.id,
                    section=str(item_spec["section"]),
                    text=str(item_spec["text"]),
                    position=int(item_spec.get("position", 0)),
                    flags=list(item_spec.get("flags", [])),
                    generic_name=item_spec.get("genericName"),
                    created_at=NOW,
                )
            )
            session.flush()
            for source_spec in item_spec.get("sources", []):
                session.add(
                    SummarySource(
                        id=f"src-{item_id}-{source_spec['segmentId']}",
                        summary_item_id=item_id,
                        segment_id=str(source_spec["segmentId"]),
                        quote=str(source_spec["quote"]),
                    )
                )
        if enqueue:
            enqueue_explanation(session, consultation_id=consultation_id, now=NOW)
    return explanation_idempotency_key(consultation_id)


def _valid_output() -> dict[str, object]:
    return {
        "schemaVersion": "visit-explanation-v1",
        "statements": [
            {
                "section": "medicines",
                "text": "Take Panadol (generic: Paracetamol) 500 mg twice daily.",
                "summaryItemIds": ["item-med"],
                "citations": [
                    {"segmentId": "seg-med", "quote": "Take Panadol 500 mg twice daily."}
                ],
            },
            {
                "section": "follow_up",
                "text": "Return to the clinic in two weeks.",
                "summaryItemIds": ["item-follow"],
                "citations": [
                    {
                        "segmentId": "seg-follow",
                        "quote": f"Return in two weeks. {SECRET_TRANSCRIPT}",
                    }
                ],
            },
        ],
    }


def _load_job(
    session_factory: sessionmaker[Session], key: str
) -> ExplanationJob | None:
    with session_factory() as session:
        return session.scalar(
            select(ExplanationJob).where(ExplanationJob.idempotency_key == key)
        )


def _load_explanation(
    session_factory: sessionmaker[Session], consultation_id: str = "consultation-1"
) -> Explanation | None:
    with session_factory() as session:
        return session.scalar(
            select(Explanation).where(
                Explanation.consultation_id == consultation_id
            )
        )


def _count(
    session_factory: sessionmaker[Session], model: type[object]
) -> int:
    with session_factory() as session:
        return int(session.scalar(select(func.count()).select_from(model)) or 0)


def test_enqueue_explanation_is_idempotent_and_clear_removes_retained_rows(
    session_factory: sessionmaker[Session],
) -> None:
    _seed_explanation_case(session_factory, enqueue=False)
    with session_scope(session_factory) as session:
        first = enqueue_explanation(
            session, consultation_id="consultation-1", now=NOW
        )
        second = enqueue_explanation(
            session, consultation_id="consultation-1", now=NOW
        )
        assert first.id == second.id
        pcm_job = enqueue_explanation(
            session, consultation_id="consultation-1", now=NOW, language="pcm"
        )
        assert pcm_job.idempotency_key != first.idempotency_key
    assert _count(session_factory, Explanation) == 2
    assert _count(session_factory, ExplanationJob) == 2
    with session_scope(session_factory) as session:
        clear_explanations_for_consultation(
            session, consultation_id="consultation-1", now=NOW
        )
    assert _count(session_factory, Explanation) == 0
    with session_factory() as session:
        jobs = list(session.scalars(select(ExplanationJob)))
        assert all(job.status == "cancelled" for job in jobs)
    with session_scope(session_factory) as session:
        requeued = enqueue_explanation(
            session, consultation_id="consultation-1", now=NOW
        )
        assert requeued.status == "queued"
        assert requeued.attempts == 0
    assert _count(session_factory, Explanation) == 1


def test_extraction_completion_enqueues_explanation_and_zero_items_creates_none(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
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
                object_key="audio/consultation-1/recording.webm",
                duration_seconds=120,
                mime_type="audio/webm",
                size_bytes=2048,
                status="transcribed",
                rejection_reason=None,
                uploaded_at=NOW,
                expires_at=NOW + timedelta(hours=24),
            )
        )
        session.flush()
        session.add(
            TranscriptSegment(
                id="seg-1",
                consultation_id="consultation-1",
                recording_id="recording-1",
                speaker="clinician",
                start_seconds=0.0,
                end_seconds=3.0,
                text="Take Panadol 500 mg twice daily.",
                confidence=0.95,
                unclear=False,
                created_at=NOW,
            )
        )
        extraction_job = enqueue_visit_extraction(
            session, consultation_id="consultation-1", now=NOW
        )
        extraction_key = extraction_job.idempotency_key

    adapter = ScriptedLanguageModel(
        results=[
            {
                "schemaVersion": "visit-extraction-v1",
                "items": [
                    {
                        "section": "medicines",
                        "text": "Panadol 500 mg twice daily",
                        "medicineName": "Panadol",
                        "dose": "500 mg twice daily",
                        "sources": [
                            {"segmentId": "seg-1", "quote": "Take Panadol 500 mg twice daily."}
                        ],
                    }
                ],
            }
        ]
    )
    extraction_worker = ExtractionWorker(
        session_factory=session_factory,
        language_model=adapter,
        clock=clock,
    )
    outcome = extraction_worker.run(extraction_key)
    assert outcome.status == "completed"
    with session_factory() as session:
        summary = session.scalar(select(VisitSummary))
        assert summary is not None and summary.status == "ready"
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None and consultation.status == "processing"
        explanation = session.scalar(select(Explanation))
        assert explanation is not None
        assert explanation.status == "pending"
        assert explanation.language == "en-NG"
        job = session.scalar(
            select(ExplanationJob).where(
                ExplanationJob.idempotency_key
                == explanation_idempotency_key("consultation-1")
            )
        )
        assert job is not None and job.status == "queued"

    # A ready summary with zero items creates no explanation and cancels any stale job.
    with session_scope(session_factory) as session:
        clear_explanations_for_consultation(
            session, consultation_id="consultation-1", now=NOW + timedelta(seconds=1)
        )
    adapter_empty = ScriptedLanguageModel(
        results=[{"schemaVersion": "visit-extraction-v1", "items": []}]
    )
    with session_scope(session_factory) as session:
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        consultation.status = "processing"
        summary = session.scalar(select(VisitSummary))
        assert summary is not None
        summary.status = "pending"
        job = enqueue_visit_extraction(
            session, consultation_id="consultation-1", now=NOW + timedelta(seconds=2)
        )
        # Requeue the same extraction job for a second attempt.
        job.status = "queued"
        job.next_attempt_at = NOW + timedelta(seconds=2)
        job.attempts = 0
        extraction_key = job.idempotency_key
    extraction_worker = ExtractionWorker(
        session_factory=session_factory,
        language_model=adapter_empty,
        clock=clock,
    )
    clock.advance_to(NOW + timedelta(seconds=2))
    outcome = extraction_worker.run(extraction_key)
    assert outcome.status == "completed"
    with session_factory() as session:
        summary = session.scalar(select(VisitSummary))
        assert summary is not None and summary.status == "ready"
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None and consultation.status == "ready"
        assert session.scalar(select(Explanation)) is None
        assert session.scalar(select(SummaryItem)) is None


def test_worker_success_persists_grounded_statements_without_transaction_during_io(
    engine: Engine,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    log_buffer: StringIO,
) -> None:
    key = _seed_explanation_case(session_factory)
    _seed_medicine_reference(
        session_factory,
        warnings=["Follow the label"],
        uses=SECRET_QUOTE,
    )
    adapter = ScriptedLanguageModel(results=[_valid_output()])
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
    assert request.prompt_version == "visit-explanation-prompt-v1"
    assert request.schema_version == "visit-explanation-v1"
    assert "untrusted data" in request.system_prompt
    assert SECRET_TRANSCRIPT in json.dumps(request.data)
    assert SECRET_TRANSCRIPT not in request.system_prompt
    assert SECRET_SUMMARY_TEXT not in request.system_prompt

    with session_factory() as session:
        explanation = session.scalar(select(Explanation))
        assert explanation is not None
        assert explanation.status == "ready"
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None and consultation.status == "ready"
        job = session.scalar(
            select(ExplanationJob).where(ExplanationJob.idempotency_key == key)
        )
        assert job is not None and job.status == "completed"
        statements = list(
            session.scalars(
                select(ExplanationStatement).order_by(ExplanationStatement.position.asc())
            )
        )
        assert [statement.section for statement in statements] == [
            "medicines",
            "follow_up",
        ]
        lib_citation = session.scalar(
            select(ExplanationCitation).where(
                ExplanationCitation.statement_id == statements[0].id
            )
        )
        assert lib_citation is not None
        assert lib_citation.segment_id == "seg-med"
        assert lib_citation.quote == "Take Panadol 500 mg twice daily."
        assert lib_citation.quote_start_seconds == 0.0
        assert lib_citation.quote_language == "en-NG"
        assert lib_citation.medicine_reference_id is None
        assert "Panadol (generic: Paracetamol)" in statements[0].text

    # Re-running the completed job is idempotent: no provider call and no duplicate rows.
    second = worker.run(key)
    assert second.processed is False
    assert len(adapter.requests) == 1
    assert _count(session_factory, ExplanationStatement) == 2
    logged = log_buffer.getvalue()
    assert SECRET_TRANSCRIPT not in logged
    assert SECRET_SUMMARY_TEXT not in logged
    assert SECRET_EXPLANATION_TEXT not in logged
    assert SECRET_QUOTE not in logged


@pytest.mark.parametrize(
    ("first_failure", "expected_code"),
    [
        (LanguageModelTimeout(), "timeout"),
        (LanguageModelRateLimit(), "rate_limit"),
        (LanguageModelProviderUnavailable(), "provider_unavailable"),
        (LanguageModelRefusal(), "refusal"),
        (LanguageModelMalformedOutput(), "malformed_output"),
        ({"schemaVersion": "visit-explanation-v1", "statements": "bad"}, "schema_invalid"),
    ],
)
def test_transient_failures_back_off_then_dead_letter_without_partial_output(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    log_buffer: StringIO,
    first_failure: object,
    expected_code: str,
) -> None:
    key = _seed_explanation_case(session_factory)
    adapter = ScriptedLanguageModel(
        results=[
            first_failure,
            LanguageModelTimeout(),
            LanguageModelTimeout(),
        ]
    )
    worker = _worker(session_factory, adapter, clock)

    first = worker.run(key)
    assert first.status == "failed"
    job = _load_job(session_factory, key)
    assert job is not None
    assert job.status == "failed"
    assert job.attempts == 1
    assert job.last_error_code == expected_code
    assert job.next_attempt_at == NOW + timedelta(seconds=5)
    explanation = _load_explanation(session_factory)
    assert explanation is not None and explanation.status == "pending"
    with session_factory() as session:
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None and consultation.status == "processing"
    assert _count(session_factory, ExplanationStatement) == 0
    assert _count(session_factory, ExplanationCitation) == 0

    clock.advance_to(NOW + timedelta(seconds=4))
    assert worker.run_once() is None
    clock.advance_to(NOW + timedelta(seconds=5))
    second = worker.run_once()
    assert second is not None and second.status == "failed"
    job = _load_job(session_factory, key)
    assert job is not None and job.attempts == 2
    assert job.next_attempt_at == NOW + timedelta(seconds=15)

    clock.advance_to(NOW + timedelta(seconds=15))
    third = worker.run_once()
    assert third is not None and third.status == "dead_letter"
    job = _load_job(session_factory, key)
    assert job is not None
    assert job.status == "dead_letter"
    assert job.attempts == 3
    assert job.last_error_code == "timeout"
    explanation = _load_explanation(session_factory)
    assert explanation is not None and explanation.status == "failed"
    with session_factory() as session:
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None and consultation.status == "failed"
        assert session.scalar(select(ExplanationStatement)) is None
    logged = log_buffer.getvalue()
    assert SECRET_TRANSCRIPT not in logged
    assert SECRET_SUMMARY_TEXT not in logged
    assert SECRET_EXPLANATION_TEXT not in logged
    assert SECRET_QUOTE not in logged


def test_worker_drops_ungrounded_statements_and_publishes_only_grounded_ones(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    key = _seed_explanation_case(session_factory)
    output = {
        "schemaVersion": "visit-explanation-v1",
        "statements": [
            {
                "section": "medicines",
                "text": SECRET_EXPLANATION_TEXT,
                "summaryItemIds": ["item-med"],
                "citations": [
                    {"segmentId": "seg-med", "quote": "Take Panadol 500 mg twice daily."}
                ],
            },
            {
                "section": "medicines",
                "text": "Unsupported quote.",
                "summaryItemIds": ["item-med"],
                "citations": [{"segmentId": "seg-med", "quote": "wrong quote"}],
            },
            {
                "section": "medicines",
                "text": "Unknown item.",
                "summaryItemIds": ["item-unknown"],
                "citations": [
                    {"segmentId": "seg-med", "quote": "Take Panadol 500 mg twice daily."}
                ],
            },
            {
                "section": "follow_up",
                "text": "Other consultation segment.",
                "summaryItemIds": ["item-follow"],
                "citations": [{"segmentId": "seg-other", "quote": "Return in two weeks."}],
            },
        ],
    }
    adapter = ScriptedLanguageModel(results=[output])
    worker = _worker(session_factory, adapter, clock)
    outcome = worker.run(key)
    assert outcome.status == "completed"
    with session_factory() as session:
        statements = list(session.scalars(select(ExplanationStatement)))
        assert len(statements) == 1
        assert statements[0].section == "medicines"
        assert statements[0].text == SECRET_EXPLANATION_TEXT
        assert session.scalar(select(ExplanationCitation)) is not None


def test_worker_all_ungrounded_output_completes_ready_empty_with_no_statements(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    key = _seed_explanation_case(session_factory)
    adapter = ScriptedLanguageModel(
        results=[
            {
                "schemaVersion": "visit-explanation-v1",
                "statements": [
                    {
                        "section": "medicines",
                        "text": "Fabricated.",
                        "summaryItemIds": ["item-med"],
                        "citations": [{"segmentId": "seg-med", "quote": "fabricated"}],
                    }
                ],
            }
        ]
    )
    worker = _worker(session_factory, adapter, clock)
    outcome = worker.run(key)
    assert outcome.status == "completed"
    explanation = _load_explanation(session_factory)
    assert explanation is not None and explanation.status == "ready"
    assert _count(session_factory, ExplanationStatement) == 0


@pytest.mark.parametrize("mode", ["deleted", "revoked", "retention_expired"])
def test_worker_cancels_on_deleted_revoked_or_expired_consultation(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
    mode: str,
) -> None:
    key = _seed_explanation_case(session_factory)
    with session_scope(session_factory) as session:
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None
        if mode == "deleted":
            consultation.status = "deleted"
        elif mode == "retention_expired":
            consultation.retention_expires_at = NOW - timedelta(seconds=1)
        else:
            consent = session.scalar(select(ConsentRecord))
            assert consent is not None
            consent.revoked_at = NOW
    adapter = ScriptedLanguageModel(results=[_valid_output()])
    worker = _worker(session_factory, adapter, clock)
    outcome = worker.run(key)
    assert outcome.status == "cancelled"
    assert adapter.requests == []
    job = _load_job(session_factory, key)
    assert job is not None and job.status == "cancelled"
    assert _count(session_factory, ExplanationStatement) == 0
    assert _count(session_factory, ExplanationCitation) == 0


def test_worker_dead_letters_when_transcript_changes_during_model_call(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    key = _seed_explanation_case(session_factory)
    adapter = ScriptedLanguageModel(results=[_valid_output()])

    def _mutate() -> None:
        with session_scope(session_factory) as session:
            from sqlalchemy import delete

            session.execute(
                delete(TranscriptSegment).where(TranscriptSegment.id == "seg-follow")
            )

    adapter.on_call = _mutate
    worker = _worker(session_factory, adapter, clock)
    outcome = worker.run(key)
    assert outcome.status == "dead_letter"
    job = _load_job(session_factory, key)
    assert job is not None
    assert job.status == "dead_letter"
    assert job.last_error_code == "transcript_changed"
    explanation = _load_explanation(session_factory)
    assert explanation is not None and explanation.status == "failed"
    with session_factory() as session:
        consultation = session.get(Consultation, "consultation-1")
        assert consultation is not None and consultation.status == "failed"
    assert _count(session_factory, ExplanationStatement) == 0


def test_worker_dead_letters_when_no_transcript_exists(
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    key = _seed_explanation_case(
        session_factory,
        segments=[],
        summary_items=[
            {
                "id": "item-med",
                "section": "medicines",
                "text": "Panadol",
                "position": 0,
                "flags": [],
                "genericName": None,
                "sources": [],
            }
        ],
    )
    adapter = ScriptedLanguageModel()
    worker = _worker(session_factory, adapter, clock)
    outcome = worker.run(key)
    assert outcome.status == "dead_letter"
    assert adapter.requests == []
    job = _load_job(session_factory, key)
    assert job is not None
    assert job.status == "dead_letter"
    assert job.last_error_code == "transcript_unavailable"
    explanation = _load_explanation(session_factory)
    assert explanation is not None and explanation.status == "failed"
