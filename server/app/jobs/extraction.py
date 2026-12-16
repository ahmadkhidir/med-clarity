"""Idempotent visit-extraction queue worker (FEAT-004, NFR-002, NFR-020, NFR-025).

A transcript completion enqueues extraction idempotently. Each worker attempt:

1. claims a due extraction job and snapshots transcript segments in a short transaction,
2. calls the pinned language-model adapter outside any database transaction,
3. validates the structured output against the versioned schema and grounding policy,
4. atomically writes VisitSummary, SummaryItem, and SummarySource rows or schedules bounded
   exponential backoff, dead-lettering after retries are exhausted.

No partial summary is ever stored or published, and logs carry only identifiers, event names,
and safe error codes.
"""

from __future__ import annotations

import argparse
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, Engine, Select, and_, delete, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.language_model import (
    LanguageModelAdapter,
    LanguageModelError,
    LanguageModelRequest,
    build_language_model_adapter,
)
from app.core.config import Settings, get_settings
from app.core.correlation import (
    reset_correlation_id,
    resolve_correlation_id,
    set_correlation_id,
)
from app.core.logging import configure_logging
from app.db.base import new_id
from app.db.session import (
    create_engine_from_url,
    create_session_factory,
    database_url_from_settings,
    session_scope,
)
from app.jobs.clock import Clock, SystemClock
from app.jobs.explanation import (
    clear_explanations_for_consultation,
    enqueue_explanation,
)
from app.models.consultation import ConsentRecord, Consultation
from app.models.extraction import VisitExtractionJob
from app.models.recording import TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary
from app.services.extraction.artifacts import get_extraction_artifacts
from app.services.extraction.keys import (
    EXTRACTION_IDEMPOTENCY_PREFIX as EXTRACTION_IDEMPOTENCY_PREFIX,
)
from app.services.extraction.keys import (
    extraction_idempotency_key as extraction_idempotency_key,
)
from app.services.extraction.keys import (
    visit_extraction_idempotency_key as visit_extraction_idempotency_key,
)
from app.services.extraction.policy import (
    ExtractionOutputError,
    PreparedItem,
    TranscriptSegmentSnapshot,
    build_prepared_items,
)
from app.services.medicine_reference import MedicineReferenceService

logger = logging.getLogger("medclarity.extraction")

_TERMINAL_JOB_STATUSES = frozenset({"completed", "dead_letter", "cancelled"})


@dataclass(frozen=True)
class ExtractionRetryPolicy:
    """Exponential backoff and dead-letter policy for extraction provider failures."""

    max_attempts: int = 3
    base_backoff_seconds: float = 5.0
    max_backoff_seconds: float = 300.0

    def backoff_for(self, attempt_number: int) -> timedelta:
        """Return the delay before the next attempt after `attempt_number` failed."""
        exponent = max(0, attempt_number - 1)
        seconds = min(
            self.max_backoff_seconds,
            self.base_backoff_seconds * (2**exponent),
        )
        return timedelta(seconds=seconds)


@dataclass(frozen=True)
class ExtractionRunOutcome:
    """Result of one idempotent extraction job attempt or queue poll."""

    job_id: str | None
    idempotency_key: str | None
    processed: bool
    status: str
    outcome: str | None


@dataclass(frozen=True)
class _Claim:
    job_id: str
    idempotency_key: str
    consultation_id: str
    summary_id: str
    attempt_number: int
    transcript: tuple[TranscriptSegmentSnapshot, ...]
    medicine_reference_entries: tuple[dict[str, object], ...]


@dataclass(frozen=True)
class _FinalizeContext:
    job: VisitExtractionJob
    summary: VisitSummary
    consultation: Consultation


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("extraction timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


def _extraction_key_filter() -> ColumnElement[bool]:
    return VisitExtractionJob.idempotency_key.like(f"{EXTRACTION_IDEMPOTENCY_PREFIX}%")


def enqueue_visit_extraction(
    session: Session,
    *,
    consultation_id: str,
    now: datetime,
    summary_id: str | None = None,
    job_id: str | None = None,
) -> VisitExtractionJob:
    """Create the pending VisitSummary and queued extraction job idempotently."""
    resolved_now = _utc(now)
    key = visit_extraction_idempotency_key(consultation_id)
    summary = session.scalar(
        select(VisitSummary).where(VisitSummary.consultation_id == consultation_id)
    )
    if summary is None:
        summary = VisitSummary(
            id=summary_id or new_id(),
            consultation_id=consultation_id,
            status="pending",
            created_at=resolved_now,
            updated_at=resolved_now,
        )
        session.add(summary)
        session.flush()
    existing = session.scalar(
        select(VisitExtractionJob).where(VisitExtractionJob.idempotency_key == key)
    )
    if existing is not None:
        return existing
    job = VisitExtractionJob(
        id=job_id or new_id(),
        consultation_id=consultation_id,
        recording_id=None,
        idempotency_key=key,
        status="queued",
        attempts=0,
        next_attempt_at=resolved_now,
        lease_expires_at=None,
        last_error_code=None,
        outcome=None,
        created_at=resolved_now,
        updated_at=resolved_now,
    )
    session.add(job)
    session.flush()
    return job


enqueue_extraction = enqueue_visit_extraction


class ExtractionWorker:
    """Claim due extraction jobs, call the provider outside transactions, finalize atomically."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        language_model: LanguageModelAdapter,
        clock: Clock,
        policy: ExtractionRetryPolicy | None = None,
        lease_timeout: timedelta = timedelta(minutes=5),
    ) -> None:
        self._session_factory = session_factory
        self._language_model = language_model
        self._clock = clock
        self._policy = policy or ExtractionRetryPolicy()
        self._lease_timeout = lease_timeout

    def _now(self) -> datetime:
        return _utc(self._clock.now())

    def __call__(self, idempotency_key: str) -> ExtractionRunOutcome:
        return self.run(idempotency_key)

    def run(self, idempotency_key: str) -> ExtractionRunOutcome:
        """Process the specific extraction job identified by `idempotency_key` idempotently."""
        if not idempotency_key or not idempotency_key.strip():
            raise ValueError("an idempotency key is required for every job run")
        token = set_correlation_id(resolve_correlation_id(None))
        try:
            now = self._now()
            with session_scope(self._session_factory) as session:
                statement = select(VisitExtractionJob).where(
                    VisitExtractionJob.idempotency_key == idempotency_key,
                    _extraction_key_filter(),
                )
                job = session.scalar(_lock_statement(session, statement))
                if job is None:
                    return ExtractionRunOutcome(
                        job_id=None,
                        idempotency_key=idempotency_key,
                        processed=False,
                        status="missing",
                        outcome=None,
                    )
                prepared = self._prepare_claim(session, job, now)
                if isinstance(prepared, ExtractionRunOutcome):
                    return prepared
                claim = prepared
            return self._execute_claim(claim)
        finally:
            reset_correlation_id(token)

    def run_once(self) -> ExtractionRunOutcome | None:
        """Claim and process the next due extraction job, or None when idle."""
        token = set_correlation_id(resolve_correlation_id(None))
        try:
            now = self._now()
            with session_scope(self._session_factory) as session:
                statement = (
                    select(VisitExtractionJob)
                    .where(
                        _extraction_key_filter(),
                        or_(
                            and_(
                                VisitExtractionJob.status.in_(("queued", "failed")),
                                VisitExtractionJob.next_attempt_at <= now,
                            ),
                            and_(
                                VisitExtractionJob.status == "processing",
                                VisitExtractionJob.lease_expires_at.is_not(None),
                                VisitExtractionJob.lease_expires_at <= now,
                            ),
                        ),
                    )
                    .order_by(
                        VisitExtractionJob.next_attempt_at.asc(),
                        VisitExtractionJob.created_at.asc(),
                        VisitExtractionJob.id.asc(),
                    )
                    .limit(1)
                )
                job = session.scalar(_lock_statement(session, statement, skip_locked=True))
                if job is None:
                    return None
                prepared = self._prepare_claim(session, job, now)
                if isinstance(prepared, ExtractionRunOutcome):
                    return prepared
                claim = prepared
            return self._execute_claim(claim)
        finally:
            reset_correlation_id(token)

    def drain_due(self, *, limit: int = 100) -> list[ExtractionRunOutcome]:
        """Process up to `limit` currently due extraction jobs (used by `--once`)."""
        outcomes: list[ExtractionRunOutcome] = []
        for _ in range(limit):
            outcome = self.run_once()
            if outcome is None:
                break
            outcomes.append(outcome)
        return outcomes

    def _prepare_claim(
        self, session: Session, job: VisitExtractionJob, now: datetime
    ) -> _Claim | ExtractionRunOutcome:
        if job.status in _TERMINAL_JOB_STATUSES:
            return _outcome(job, processed=False)
        if job.status == "processing":
            lease = job.lease_expires_at
            if lease is not None and _utc(lease) > now:
                return _outcome(job, processed=False)
        elif job.status in ("queued", "failed"):
            if _utc(job.next_attempt_at) > now:
                return _outcome(job, processed=False)
        else:
            return _outcome(job, processed=False)

        consultation = session.get(Consultation, job.consultation_id)
        consent = (
            session.scalar(
                select(ConsentRecord).where(
                    ConsentRecord.consultation_id == job.consultation_id
                )
            )
            if consultation is not None
            else None
        )
        if (
            consultation is None
            or consultation.status == "deleted"
            or (consent is not None and consent.revoked_at is not None)
        ):
            self._cancel_job(job, now)
            return _outcome(job, processed=False)

        if _utc(consultation.retention_expires_at) <= now:
            self._cancel_job(job, now)
            return _outcome(job, processed=False)

        summary = session.scalar(
            select(VisitSummary).where(VisitSummary.consultation_id == consultation.id)
        )
        if summary is None:
            summary = VisitSummary(
                id=new_id(),
                consultation_id=consultation.id,
                status="pending",
                created_at=now,
                updated_at=now,
            )
            session.add(summary)
            session.flush()

        transcript_rows = list(
            session.scalars(
                select(TranscriptSegment)
                .where(TranscriptSegment.consultation_id == consultation.id)
                .order_by(
                    TranscriptSegment.start_seconds.asc(),
                    TranscriptSegment.created_at.asc(),
                    TranscriptSegment.id.asc(),
                )
            )
        )
        if not transcript_rows or not any(row.text.strip() for row in transcript_rows):
            job.status = "dead_letter"
            job.last_error_code = "transcript_unavailable"
            job.lease_expires_at = None
            job.outcome = None
            job.updated_at = now
            summary.status = "failed"
            summary.updated_at = now
            consultation.status = "failed"
            consultation.updated_at = now
            logger.error(
                "visit_extraction_dead_lettered",
                extra={
                    "consultation_id": consultation.id,
                    "summary_id": summary.id,
                    "job_id": job.id,
                    "attempt": job.attempts,
                    "error_code": "transcript_unavailable",
                    "retry_scheduled": False,
                },
            )
            return _outcome(job, processed=True)

        transcript = tuple(
            TranscriptSegmentSnapshot(
                id=row.id,
                speaker=row.speaker,
                start_seconds=row.start_seconds,
                end_seconds=row.end_seconds,
                text=row.text,
                confidence=row.confidence,
                unclear=row.unclear,
            )
            for row in transcript_rows
        )
        if not any(
            segment.speaker == "clinician" and segment.text.strip() and not segment.unclear
            for segment in transcript
        ):
            self._cancel_existing_summary_items(session, summary.id)
            clear_explanations_for_consultation(
                session,
                consultation_id=consultation.id,
                now=now,
            )
            job.status = "completed"
            # The shared operational job table's legacy outcome enum has no extraction value;
            # internal queue status carries the completed state.
            job.outcome = None
            job.last_error_code = None
            job.lease_expires_at = None
            job.updated_at = now
            summary.status = "ready"
            summary.updated_at = now
            consultation.status = "ready"
            consultation.updated_at = now
            logger.info(
                "visit_extraction_completed",
                extra={
                    "consultation_id": consultation.id,
                    "summary_id": summary.id,
                    "job_id": job.id,
                    "item_count": 0,
                    "source_count": 0,
                    "empty_reason": "no_clinician_instructions",
                },
            )
            return _outcome(job, processed=True)

        references = tuple(
            MedicineReferenceService(session=session).reference_name_entries()
        )
        job.status = "processing"
        job.attempts = job.attempts + 1
        job.lease_expires_at = now + self._lease_timeout
        job.last_error_code = None
        job.updated_at = now
        summary.status = "pending"
        summary.updated_at = now
        consultation.status = "processing"
        consultation.updated_at = now
        return _Claim(
            job_id=job.id,
            idempotency_key=job.idempotency_key,
            consultation_id=consultation.id,
            summary_id=summary.id,
            attempt_number=job.attempts,
            transcript=transcript,
            medicine_reference_entries=references,
        )

    @staticmethod
    def _cancel_job(job: VisitExtractionJob, now: datetime) -> None:
        job.status = "cancelled"
        job.outcome = "cancelled"
        job.lease_expires_at = None
        job.updated_at = now

    @staticmethod
    def _cancel_existing_summary_items(session: Session, summary_id: str) -> None:
        item_ids = select(SummaryItem.id).where(SummaryItem.summary_id == summary_id)
        session.execute(
            delete(SummarySource).where(SummarySource.summary_item_id.in_(item_ids))
        )
        session.execute(delete(SummaryItem).where(SummaryItem.summary_id == summary_id))

    def _execute_claim(self, claim: _Claim) -> ExtractionRunOutcome:
        artifacts = get_extraction_artifacts()
        request = LanguageModelRequest(
            system_prompt=artifacts.system_prompt,
            prompt_version=artifacts.prompt_version,
            schema_version=artifacts.schema_version,
            response_schema=artifacts.response_schema,
            data={
                "transcript": [
                    {
                        "segmentId": segment.id,
                        "speaker": segment.speaker,
                        "startSeconds": segment.start_seconds,
                        "endSeconds": segment.end_seconds,
                        "text": segment.text,
                        "confidence": segment.confidence,
                        "unclear": segment.unclear,
                    }
                    for segment in claim.transcript
                ],
                "medicineReferences": list(claim.medicine_reference_entries),
            },
            idempotency_key=claim.idempotency_key,
        )
        try:
            raw_output = self._language_model.generate(request)
        except LanguageModelError as exc:
            return self._finalize_failure(claim, exc.code, self._now())
        except Exception:
            return self._finalize_failure(claim, "provider_error", self._now())

        now = self._now()
        try:
            with session_scope(self._session_factory) as session:
                references = MedicineReferenceService(session=session)
                prepared = build_prepared_items(
                    raw_output,
                    transcript=list(claim.transcript),
                    medicine_references=references,
                )
        except ExtractionOutputError as exc:
            return self._finalize_failure(claim, exc.code, now)
        except Exception:
            return self._finalize_failure(claim, "output_validation_error", now)
        return self._finalize_success(claim, prepared, now)

    def _lock_finalize_context(
        self,
        session: Session,
        claim: _Claim,
        now: datetime,
    ) -> tuple[_FinalizeContext | None, ExtractionRunOutcome | None]:
        job = session.scalar(
            _lock_statement(
                session,
                select(VisitExtractionJob).where(VisitExtractionJob.id == claim.job_id),
            )
        )
        if job is None:
            return None, ExtractionRunOutcome(
                job_id=claim.job_id,
                idempotency_key=claim.idempotency_key,
                processed=False,
                status="missing",
                outcome=None,
            )
        if job.status != "processing":
            return None, _outcome(job, processed=False)

        consultation = session.get(Consultation, job.consultation_id)
        consent = (
            session.scalar(
                select(ConsentRecord).where(
                    ConsentRecord.consultation_id == job.consultation_id
                )
            )
            if consultation is not None
            else None
        )
        if (
            consultation is None
            or consultation.status == "deleted"
            or (consent is not None and consent.revoked_at is not None)
            or _utc(consultation.retention_expires_at) <= now
        ):
            self._cancel_job(job, now)
            return None, _outcome(job, processed=False)

        summary = session.scalar(
            select(VisitSummary).where(VisitSummary.consultation_id == consultation.id)
        )
        if summary is None:
            summary = VisitSummary(
                id=claim.summary_id,
                consultation_id=consultation.id,
                status="pending",
                created_at=now,
                updated_at=now,
            )
            session.add(summary)
            session.flush()
        return (
            _FinalizeContext(job=job, summary=summary, consultation=consultation),
            None,
        )

    def _finalize_success(
        self,
        claim: _Claim,
        prepared: list[PreparedItem],
        now: datetime,
    ) -> ExtractionRunOutcome:
        source_count = 0
        with session_scope(self._session_factory) as session:
            context, skipped = self._lock_finalize_context(session, claim, now)
            if context is None:
                return skipped or _outcome_for_claim(claim, "cancelled", None)
            job = context.job
            summary = context.summary
            consultation = context.consultation

            current_segment_ids = set(
                session.scalars(
                    select(TranscriptSegment.id).where(
                        TranscriptSegment.consultation_id == consultation.id
                    )
                )
            )
            if not {segment.id for segment in claim.transcript} <= current_segment_ids:
                job.status = "dead_letter"
                job.last_error_code = "transcript_changed"
                job.lease_expires_at = None
                job.updated_at = now
                summary.status = "failed"
                summary.updated_at = now
                consultation.status = "failed"
                consultation.updated_at = now
                logger.error(
                    "visit_extraction_dead_lettered",
                    extra={
                        "consultation_id": consultation.id,
                        "summary_id": summary.id,
                        "job_id": job.id,
                        "attempt": claim.attempt_number,
                        "error_code": "transcript_changed",
                        "retry_scheduled": False,
                    },
                )
                return _outcome(job, processed=True)

            self._cancel_existing_summary_items(session, summary.id)
            for prepared_item in prepared:
                item_id = new_id()
                session.add(
                    SummaryItem(
                        id=item_id,
                        summary_id=summary.id,
                        section=prepared_item.section,
                        text=prepared_item.text,
                        position=prepared_item.position,
                        flags=list(prepared_item.flags),
                        generic_name=prepared_item.generic_name,
                        created_at=now,
                    )
                )
                session.flush()
                for source in prepared_item.sources:
                    session.add(
                        SummarySource(
                            id=new_id(),
                            summary_item_id=item_id,
                            segment_id=source.segment_id,
                            quote=source.quote,
                        )
                    )
                    source_count += 1
            summary.status = "ready"
            summary.updated_at = now
            if prepared:
                enqueue_explanation(
                    session,
                    consultation_id=consultation.id,
                    now=now,
                )
                consultation.status = "processing"
            else:
                clear_explanations_for_consultation(
                    session,
                    consultation_id=consultation.id,
                    now=now,
                )
                consultation.status = "ready"
            consultation.updated_at = now
            job.status = "completed"
            job.outcome = None
            job.last_error_code = None
            job.lease_expires_at = None
            job.updated_at = now
        logger.info(
            "visit_extraction_completed",
            extra={
                "consultation_id": claim.consultation_id,
                "summary_id": claim.summary_id,
                "job_id": claim.job_id,
                "item_count": len(prepared),
                "source_count": source_count,
            },
        )
        return _outcome_for_claim(claim, "completed", "completed", processed=True)

    def _finalize_failure(
        self,
        claim: _Claim,
        error_code: str,
        now: datetime,
    ) -> ExtractionRunOutcome:
        with session_scope(self._session_factory) as session:
            context, skipped = self._lock_finalize_context(session, claim, now)
            if context is None:
                return skipped or _outcome_for_claim(claim, "cancelled", None)
            job = context.job
            summary = context.summary
            consultation = context.consultation

            retry_scheduled = False
            if job.attempts >= self._policy.max_attempts:
                dead_letter = True
            else:
                next_attempt = now + self._policy.backoff_for(job.attempts)
                dead_letter = next_attempt >= _utc(consultation.retention_expires_at)
                if not dead_letter:
                    job.status = "failed"
                    job.next_attempt_at = next_attempt
                    job.last_error_code = error_code
                    job.lease_expires_at = None
                    job.outcome = None
                    job.updated_at = now
                    summary.status = "pending"
                    summary.updated_at = now
                    consultation.status = "processing"
                    consultation.updated_at = now
                    retry_scheduled = True

            if dead_letter:
                self._cancel_existing_summary_items(session, summary.id)
                clear_explanations_for_consultation(
                    session,
                    consultation_id=consultation.id,
                    now=now,
                )
                job.status = "dead_letter"
                job.last_error_code = error_code
                job.lease_expires_at = None
                job.outcome = None
                job.updated_at = now
                summary.status = "failed"
                summary.updated_at = now
                consultation.status = "failed"
                consultation.updated_at = now
            status = job.status

        log_extra = {
            "consultation_id": claim.consultation_id,
            "summary_id": claim.summary_id,
            "job_id": claim.job_id,
            "attempt": claim.attempt_number,
            "error_code": error_code,
            "retry_scheduled": retry_scheduled,
        }
        logger.warning("visit_extraction_failed", extra=log_extra)
        if not retry_scheduled:
            logger.error("visit_extraction_dead_lettered", extra=log_extra)
        return _outcome_for_claim(claim, status, None, processed=True)


def _lock_statement(
    session: Session,
    statement: Select[VisitExtractionJob],
    *,
    skip_locked: bool = False,
) -> Select[VisitExtractionJob]:
    """Apply a PostgreSQL row lock outside SQLite test environments."""
    bind = session.bind
    if bind is not None and bind.dialect.name == "postgresql":
        return statement.with_for_update(skip_locked=skip_locked)
    return statement


def _outcome(job: VisitExtractionJob, *, processed: bool) -> ExtractionRunOutcome:
    outcome = "completed" if job.status == "completed" else job.outcome
    return ExtractionRunOutcome(
        job_id=job.id,
        idempotency_key=job.idempotency_key,
        processed=processed,
        status=job.status,
        outcome=outcome,
    )


def _outcome_for_claim(
    claim: _Claim,
    status: str,
    outcome: str | None,
    *,
    processed: bool = False,
) -> ExtractionRunOutcome:
    return ExtractionRunOutcome(
        job_id=claim.job_id,
        idempotency_key=claim.idempotency_key,
        processed=processed,
        status=status,
        outcome=outcome,
    )


def build_worker_from_settings(
    settings: Settings | None = None,
) -> tuple[ExtractionWorker, Engine]:
    """Build a deployed extraction worker and its engine from environment-backed settings."""
    resolved = get_settings() if settings is None else settings
    engine = create_engine_from_url(database_url_from_settings(resolved))
    worker = ExtractionWorker(
        session_factory=create_session_factory(engine),
        language_model=build_language_model_adapter(resolved),
        clock=SystemClock(),
        policy=ExtractionRetryPolicy(
            max_attempts=resolved.extraction_max_attempts,
            base_backoff_seconds=resolved.extraction_backoff_base_seconds,
        ),
    )
    return worker, engine


ExtractionWorkerFromSettings = build_worker_from_settings
VisitExtractionWorker = ExtractionWorker


def main(argv: list[str] | None = None) -> int:
    """Run the queue worker process: drain due jobs once or poll continuously."""
    parser = argparse.ArgumentParser(description="MedClarity visit extraction queue worker")
    parser.add_argument(
        "--once",
        action="store_true",
        help="drain currently due jobs and exit",
    )
    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(settings.log_level)
    worker, engine = build_worker_from_settings(settings)
    try:
        if args.once:
            worker.drain_due()
            return 0
        while True:
            outcome = worker.run_once()
            if outcome is None:
                time.sleep(settings.extraction_worker_poll_seconds)
    except KeyboardInterrupt:
        return 0
    finally:
        dispose = getattr(engine, "dispose", None)
        if callable(dispose):
            dispose()


if __name__ == "__main__":
    raise SystemExit(main())
