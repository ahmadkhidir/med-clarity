"""Idempotent explanation queue worker (FEAT-005, NFR-003, NFR-026).

A ready visit summary with one or more items enqueues one en-NG explanation job under the
shared internal job table using the `explanation:` idempotency-key namespace. Each attempt:

1. claims a due job and snapshots summary items, sources, transcript segments, recording
   duration, and uniquely matched medicine references in a short transaction,
2. calls the pinned language-model adapter outside any database transaction,
3. validates the versioned structured output and applies the server grounding policy,
4. atomically persists ExplanationStatement and ExplanationCitation rows or schedules bounded
   exponential backoff, dead-lettering after retries are exhausted.

No partial or uncited statement is ever stored or published, and logs carry only identifiers,
event names, and safe error codes.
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
from app.models.consultation import ConsentRecord, Consultation
from app.models.explanation import (
    Explanation,
    ExplanationCitation,
    ExplanationJob,
    ExplanationStatement,
)
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary
from app.services.explanation.artifacts import get_explanation_artifacts
from app.services.explanation.grounding import resolve_matched_references
from app.services.explanation.keys import (
    EXPLANATION_IDEMPOTENCY_PREFIX,
    INITIAL_LANGUAGE,
    explanation_idempotency_key,
    explanation_key_language,
)
from app.services.explanation.keys import (
    visit_explanation_idempotency_key as visit_explanation_idempotency_key,
)
from app.services.explanation.policy import (
    SECTION_ORDER,
    ExplanationOutputError,
    MatchedReferenceSnapshot,
    PreparedStatement,
    SummaryItemSnapshot,
    SummarySourceSnapshot,
    TranscriptSegmentSnapshot,
    build_prepared_statements,
)

logger = logging.getLogger("medclarity.explanation")

_TERMINAL_JOB_STATUSES = frozenset({"completed", "dead_letter", "cancelled"})
_SECTION_RANK = {section: index for index, section in enumerate(SECTION_ORDER)}


@dataclass(frozen=True)
class ExplanationRetryPolicy:
    """Exponential backoff and dead-letter policy for explanation provider failures."""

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
class ExplanationRunOutcome:
    """Result of one idempotent explanation job attempt or queue poll."""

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
    explanation_id: str
    language: str
    attempt_number: int
    items: tuple[SummaryItemSnapshot, ...]
    transcript: tuple[TranscriptSegmentSnapshot, ...]
    matched_references: dict[str, MatchedReferenceSnapshot]
    incomplete_ending: bool


@dataclass(frozen=True)
class _FinalizeContext:
    job: ExplanationJob
    explanation: Explanation
    consultation: Consultation


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("explanation timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


def _explanation_key_filter() -> ColumnElement[bool]:
    return ExplanationJob.idempotency_key.like(f"{EXPLANATION_IDEMPOTENCY_PREFIX}%")


def _delete_statements(session: Session, explanation_id: str) -> None:
    statement_ids = select(ExplanationStatement.id).where(
        ExplanationStatement.explanation_id == explanation_id
    )
    session.execute(
        delete(ExplanationCitation).where(
            ExplanationCitation.statement_id.in_(statement_ids)
        )
    )
    session.execute(
        delete(ExplanationStatement).where(
            ExplanationStatement.explanation_id == explanation_id
        )
    )


def enqueue_explanation(
    session: Session,
    *,
    consultation_id: str,
    now: datetime,
    language: str = INITIAL_LANGUAGE,
    explanation_id: str | None = None,
    job_id: str | None = None,
) -> ExplanationJob:
    """Create one pending Explanation and queued job idempotently for one language."""
    resolved_now = _utc(now)
    key = explanation_idempotency_key(consultation_id, language)
    explanation = session.scalar(
        select(Explanation).where(
            Explanation.consultation_id == consultation_id,
            Explanation.language == language,
        )
    )
    if explanation is None:
        explanation = Explanation(
            id=explanation_id or new_id(),
            consultation_id=consultation_id,
            language=language,
            status="pending",
            created_at=resolved_now,
            updated_at=resolved_now,
        )
        session.add(explanation)
        session.flush()
    existing = session.scalar(
        select(ExplanationJob).where(ExplanationJob.idempotency_key == key)
    )
    if existing is not None:
        if (
            existing.status in _TERMINAL_JOB_STATUSES
            and explanation.status == "pending"
        ):
            existing.status = "queued"
            existing.attempts = 0
            existing.next_attempt_at = resolved_now
            existing.lease_expires_at = None
            existing.last_error_code = None
            existing.outcome = None
            existing.updated_at = resolved_now
        return existing
    job = ExplanationJob(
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


def clear_explanations_for_consultation(
    session: Session,
    *,
    consultation_id: str,
    now: datetime,
) -> None:
    """Delete retained explanations and cancel their jobs when a summary has zero items."""
    resolved_now = _utc(now)
    explanation_ids = select(Explanation.id).where(
        Explanation.consultation_id == consultation_id
    )
    statement_ids = select(ExplanationStatement.id).where(
        ExplanationStatement.explanation_id.in_(explanation_ids)
    )
    session.execute(
        delete(ExplanationCitation).where(
            ExplanationCitation.statement_id.in_(statement_ids)
        )
    )
    session.execute(
        delete(ExplanationStatement).where(
            ExplanationStatement.explanation_id.in_(explanation_ids)
        )
    )
    session.execute(
        delete(Explanation).where(Explanation.consultation_id == consultation_id)
    )
    jobs = list(
        session.scalars(
            select(ExplanationJob).where(
                ExplanationJob.consultation_id == consultation_id,
                _explanation_key_filter(),
            )
        )
    )
    for job in jobs:
        job.status = "cancelled"
        job.outcome = "cancelled"
        job.lease_expires_at = None
        job.updated_at = resolved_now


def _load_summary_items(
    session: Session, summary_id: str
) -> tuple[tuple[SummaryItemSnapshot, ...], list[SummaryItem]]:
    item_rows = list(
        session.scalars(
            select(SummaryItem).where(SummaryItem.summary_id == summary_id)
        )
    )
    item_rows.sort(
        key=lambda item: (
            _SECTION_RANK.get(item.section, len(SECTION_ORDER)),
            item.position,
            item.id,
        )
    )
    source_map: dict[str, list[SummarySourceSnapshot]] = {
        item.id: [] for item in item_rows
    }
    if item_rows:
        sources = session.scalars(
            select(SummarySource).where(
                SummarySource.summary_item_id.in_([item.id for item in item_rows])
            )
        )
        for source in sources:
            source_map.setdefault(source.summary_item_id, []).append(
                SummarySourceSnapshot(
                    segment_id=source.segment_id,
                    quote=source.quote,
                )
            )
    snapshots = tuple(
        SummaryItemSnapshot(
            id=item.id,
            section=item.section,
            text=item.text,
            position=item.position,
            flags=tuple(str(flag) for flag in item.flags),
            generic_name=item.generic_name,
            sources=tuple(source_map.get(item.id, [])),
        )
        for item in item_rows
    )
    return snapshots, item_rows


def _load_transcript(
    session: Session, consultation_id: str
) -> tuple[tuple[TranscriptSegmentSnapshot, ...], list[TranscriptSegment]]:
    rows = list(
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
    snapshots = tuple(
        TranscriptSegmentSnapshot(
            id=row.id,
            speaker=row.speaker,
            start_seconds=row.start_seconds,
            end_seconds=row.end_seconds,
            text=row.text,
            confidence=row.confidence,
            unclear=row.unclear,
        )
        for row in rows
    )
    return snapshots, rows


def _incomplete_ending(
    session: Session,
    consultation_id: str,
    transcript_rows: list[TranscriptSegment],
) -> bool:
    recording = session.scalar(
        select(Recording).where(Recording.consultation_id == consultation_id)
    )
    if recording is not None and recording.duration_seconds >= 600:
        return True
    return any(row.end_seconds >= 600 for row in transcript_rows)


def _request_data(claim: _Claim) -> dict[str, object]:
    return {
        "language": claim.language,
        "summaryItems": [
            {
                "id": item.id,
                "section": item.section,
                "text": item.text,
                "position": item.position,
                "flags": list(item.flags),
                "genericName": item.generic_name,
                "sources": [
                    {"segmentId": source.segment_id, "quote": source.quote}
                    for source in item.sources
                ],
            }
            for item in claim.items
        ],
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
        "matchedMedicineReferences": [
            {
                "summaryItemId": item_id,
                "referenceId": match.reference.id,
                "matchedName": match.matched_name,
                "matchedAs": match.matched_as,
                "genericName": match.reference.generic_name,
                "brandNames": list(match.reference.brand_names),
                "uses": match.reference.uses,
                "warnings": list(match.reference.warnings),
                "dose": match.reference.dose,
            }
            for item_id, match in sorted(claim.matched_references.items())
        ],
    }


class ExplanationWorker:
    """Claim due explanation jobs, call the provider outside transactions, finalize atomically."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        language_model: LanguageModelAdapter,
        clock: Clock,
        policy: ExplanationRetryPolicy | None = None,
        lease_timeout: timedelta = timedelta(minutes=5),
    ) -> None:
        self._session_factory = session_factory
        self._language_model = language_model
        self._clock = clock
        self._policy = policy or ExplanationRetryPolicy()
        self._lease_timeout = lease_timeout

    def _now(self) -> datetime:
        return _utc(self._clock.now())

    def __call__(self, idempotency_key: str) -> ExplanationRunOutcome:
        return self.run(idempotency_key)

    def run(self, idempotency_key: str) -> ExplanationRunOutcome:
        """Process the specific explanation job identified by `idempotency_key` idempotently."""
        if not idempotency_key or not idempotency_key.strip():
            raise ValueError("an idempotency key is required for every job run")
        token = set_correlation_id(resolve_correlation_id(None))
        try:
            now = self._now()
            with session_scope(self._session_factory) as session:
                statement = select(ExplanationJob).where(
                    ExplanationJob.idempotency_key == idempotency_key,
                    _explanation_key_filter(),
                )
                job = session.scalar(_lock_statement(session, statement))
                if job is None:
                    return ExplanationRunOutcome(
                        job_id=None,
                        idempotency_key=idempotency_key,
                        processed=False,
                        status="missing",
                        outcome=None,
                    )
                prepared = self._prepare_claim(session, job, now)
                if isinstance(prepared, ExplanationRunOutcome):
                    return prepared
                claim = prepared
            return self._execute_claim(claim)
        finally:
            reset_correlation_id(token)

    def run_once(self) -> ExplanationRunOutcome | None:
        """Claim and process the next due explanation job, or None when idle."""
        token = set_correlation_id(resolve_correlation_id(None))
        try:
            now = self._now()
            with session_scope(self._session_factory) as session:
                statement = (
                    select(ExplanationJob)
                    .where(
                        _explanation_key_filter(),
                        or_(
                            and_(
                                ExplanationJob.status.in_(("queued", "failed")),
                                ExplanationJob.next_attempt_at <= now,
                            ),
                            and_(
                                ExplanationJob.status == "processing",
                                ExplanationJob.lease_expires_at.is_not(None),
                                ExplanationJob.lease_expires_at <= now,
                            ),
                        ),
                    )
                    .order_by(
                        ExplanationJob.next_attempt_at.asc(),
                        ExplanationJob.created_at.asc(),
                        ExplanationJob.id.asc(),
                    )
                    .limit(1)
                )
                job = session.scalar(_lock_statement(session, statement, skip_locked=True))
                if job is None:
                    return None
                prepared = self._prepare_claim(session, job, now)
                if isinstance(prepared, ExplanationRunOutcome):
                    return prepared
                claim = prepared
            return self._execute_claim(claim)
        finally:
            reset_correlation_id(token)

    def drain_due(self, *, limit: int = 100) -> list[ExplanationRunOutcome]:
        """Process up to `limit` currently due explanation jobs (used by `--once`)."""
        outcomes: list[ExplanationRunOutcome] = []
        for _ in range(limit):
            outcome = self.run_once()
            if outcome is None:
                break
            outcomes.append(outcome)
        return outcomes

    def _prepare_claim(
        self, session: Session, job: ExplanationJob, now: datetime
    ) -> _Claim | ExplanationRunOutcome:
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

        try:
            language = explanation_key_language(job.idempotency_key)
        except ValueError:
            self._cancel_job(job, now)
            return _outcome(job, processed=False)
        explanation = session.scalar(
            select(Explanation).where(
                Explanation.consultation_id == consultation.id,
                Explanation.language == language,
            )
        )
        if explanation is None or explanation.status != "pending":
            self._cancel_job(job, now)
            return _outcome(job, processed=False)

        summary = session.scalar(
            select(VisitSummary).where(VisitSummary.consultation_id == consultation.id)
        )
        if summary is None or summary.status != "ready":
            self._cancel_job(job, now)
            return _outcome(job, processed=False)

        items, _item_rows = _load_summary_items(session, summary.id)
        if not items:
            _delete_statements(session, explanation.id)
            session.delete(explanation)
            consultation.status = "ready"
            consultation.updated_at = now
            self._cancel_job(job, now)
            return _outcome(job, processed=True)

        transcript, transcript_rows = _load_transcript(session, consultation.id)
        if not transcript or not any(segment.text.strip() for segment in transcript):
            _delete_statements(session, explanation.id)
            job.status = "dead_letter"
            job.last_error_code = "transcript_unavailable"
            job.lease_expires_at = None
            job.outcome = None
            job.updated_at = now
            explanation.status = "failed"
            explanation.updated_at = now
            consultation.status = "failed"
            consultation.updated_at = now
            logger.error(
                "explanation_dead_lettered",
                extra={
                    "consultation_id": consultation.id,
                    "explanation_id": explanation.id,
                    "job_id": job.id,
                    "attempt": job.attempts,
                    "error_code": "transcript_unavailable",
                    "retry_scheduled": False,
                },
            )
            return _outcome(job, processed=True)

        matched_references = resolve_matched_references(session, list(items))
        incomplete = _incomplete_ending(session, consultation.id, transcript_rows)
        job.status = "processing"
        job.attempts = job.attempts + 1
        job.lease_expires_at = now + self._lease_timeout
        job.last_error_code = None
        job.updated_at = now
        explanation.status = "pending"
        explanation.updated_at = now
        consultation.status = "processing"
        consultation.updated_at = now
        return _Claim(
            job_id=job.id,
            idempotency_key=job.idempotency_key,
            consultation_id=consultation.id,
            explanation_id=explanation.id,
            language=language,
            attempt_number=job.attempts,
            items=items,
            transcript=transcript,
            matched_references=matched_references,
            incomplete_ending=incomplete,
        )

    @staticmethod
    def _cancel_job(job: ExplanationJob, now: datetime) -> None:
        job.status = "cancelled"
        job.outcome = "cancelled"
        job.lease_expires_at = None
        job.updated_at = now

    def _execute_claim(self, claim: _Claim) -> ExplanationRunOutcome:
        artifacts = get_explanation_artifacts()
        request = LanguageModelRequest(
            system_prompt=artifacts.system_prompt,
            prompt_version=artifacts.prompt_version,
            schema_version=artifacts.schema_version,
            response_schema=artifacts.response_schema,
            data=_request_data(claim),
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
            prepared = build_prepared_statements(
                raw_output,
                summary_items=list(claim.items),
                transcript=list(claim.transcript),
                matched_references=claim.matched_references,
                incomplete_ending=claim.incomplete_ending,
            )
        except ExplanationOutputError as exc:
            return self._finalize_failure(claim, exc.code, now)
        except Exception:
            return self._finalize_failure(claim, "output_validation_error", now)
        return self._finalize_success(claim, prepared, now)

    def _lock_finalize_context(
        self,
        session: Session,
        claim: _Claim,
        now: datetime,
    ) -> tuple[_FinalizeContext | None, ExplanationRunOutcome | None]:
        job = session.scalar(
            _lock_statement(
                session,
                select(ExplanationJob).where(ExplanationJob.id == claim.job_id),
            )
        )
        if job is None:
            return None, ExplanationRunOutcome(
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

        explanation = session.get(Explanation, claim.explanation_id)
        if explanation is None:
            self._cancel_job(job, now)
            return None, _outcome(job, processed=False)
        if explanation.status != "pending":
            self._cancel_job(job, now)
            return None, _outcome(job, processed=False)
        return (
            _FinalizeContext(job=job, explanation=explanation, consultation=consultation),
            None,
        )

    def _dead_letter_changed_inputs(
        self,
        session: Session,
        context: _FinalizeContext,
        claim: _Claim,
        error_code: str,
        now: datetime,
    ) -> None:
        job = context.job
        explanation = context.explanation
        consultation = context.consultation
        _delete_statements(session, explanation.id)
        job.status = "dead_letter"
        job.last_error_code = error_code
        job.lease_expires_at = None
        job.outcome = None
        job.updated_at = now
        explanation.status = "failed"
        explanation.updated_at = now
        consultation.status = "failed"
        consultation.updated_at = now
        logger.error(
            "explanation_dead_lettered",
            extra={
                "consultation_id": consultation.id,
                "explanation_id": explanation.id,
                "job_id": job.id,
                "attempt": claim.attempt_number,
                "error_code": error_code,
                "retry_scheduled": False,
            },
        )

    def _finalize_success(
        self,
        claim: _Claim,
        prepared: list[PreparedStatement],
        now: datetime,
    ) -> ExplanationRunOutcome:
        statement_count = 0
        citation_count = 0
        with session_scope(self._session_factory) as session:
            context, skipped = self._lock_finalize_context(session, claim, now)
            if context is None:
                return skipped or _outcome_for_claim(claim, "cancelled", None)
            job = context.job
            explanation = context.explanation
            consultation = context.consultation

            current_segment_ids = set(
                session.scalars(
                    select(TranscriptSegment.id).where(
                        TranscriptSegment.consultation_id == consultation.id
                    )
                )
            )
            if not {segment.id for segment in claim.transcript} <= current_segment_ids:
                self._dead_letter_changed_inputs(
                    session, context, claim, "transcript_changed", now
                )
                return _outcome(job, processed=True)

            summary = session.scalar(
                select(VisitSummary).where(
                    VisitSummary.consultation_id == consultation.id
                )
            )
            current_item_ids: set[str] = set()
            if summary is not None and summary.status == "ready":
                current_item_ids = set(
                    session.scalars(
                        select(SummaryItem.id).where(
                            SummaryItem.summary_id == summary.id
                        )
                    )
                )
            if current_item_ids != {item.id for item in claim.items}:
                self._dead_letter_changed_inputs(
                    session, context, claim, "summary_changed", now
                )
                return _outcome(job, processed=True)

            _delete_statements(session, explanation.id)
            for prepared_statement in prepared:
                statement_id = new_id()
                session.add(
                    ExplanationStatement(
                        id=statement_id,
                        explanation_id=explanation.id,
                        section=prepared_statement.section,
                        text=prepared_statement.text,
                        position=prepared_statement.position,
                        created_at=now,
                    )
                )
                session.flush()
                statement_count += 1
                for citation in prepared_statement.citations:
                    session.add(
                        ExplanationCitation(
                            id=new_id(),
                            statement_id=statement_id,
                            segment_id=citation.segment_id,
                            medicine_reference_id=citation.medicine_reference_id,
                            reference_field=citation.reference_field,
                            quote=citation.quote,
                            quote_translation=None,
                            quote_language=citation.quote_language,
                            created_at=now,
                            quote_start_seconds=citation.quote_start_seconds,
                        )
                    )
                    citation_count += 1
            explanation.status = "ready"
            explanation.updated_at = now
            consultation.status = "ready"
            consultation.updated_at = now
            job.status = "completed"
            job.outcome = None
            job.last_error_code = None
            job.lease_expires_at = None
            job.updated_at = now
        logger.info(
            "explanation_completed",
            extra={
                "consultation_id": claim.consultation_id,
                "explanation_id": claim.explanation_id,
                "job_id": claim.job_id,
                "statement_count": statement_count,
                "citation_count": citation_count,
            },
        )
        return _outcome_for_claim(claim, "completed", "completed", processed=True)

    def _finalize_failure(
        self,
        claim: _Claim,
        error_code: str,
        now: datetime,
    ) -> ExplanationRunOutcome:
        retry_scheduled = False
        with session_scope(self._session_factory) as session:
            context, skipped = self._lock_finalize_context(session, claim, now)
            if context is None:
                return skipped or _outcome_for_claim(claim, "cancelled", None)
            job = context.job
            explanation = context.explanation
            consultation = context.consultation
            dead_letter = False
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
                    explanation.status = "pending"
                    explanation.updated_at = now
                    consultation.status = "processing"
                    consultation.updated_at = now
                    retry_scheduled = True
            if dead_letter:
                _delete_statements(session, explanation.id)
                job.status = "dead_letter"
                job.last_error_code = error_code
                job.lease_expires_at = None
                job.outcome = None
                job.updated_at = now
                explanation.status = "failed"
                explanation.updated_at = now
                consultation.status = "failed"
                consultation.updated_at = now
            status = job.status

        log_extra = {
            "consultation_id": claim.consultation_id,
            "explanation_id": claim.explanation_id,
            "job_id": claim.job_id,
            "attempt": claim.attempt_number,
            "error_code": error_code,
            "retry_scheduled": retry_scheduled,
        }
        logger.warning("explanation_failed", extra=log_extra)
        if not retry_scheduled:
            logger.error("explanation_dead_lettered", extra=log_extra)
        return _outcome_for_claim(claim, status, None, processed=True)


def _lock_statement(
    session: Session,
    statement: Select[ExplanationJob],
    *,
    skip_locked: bool = False,
) -> Select[ExplanationJob]:
    """Apply a PostgreSQL row lock outside SQLite test environments."""
    bind = session.bind
    if bind is not None and bind.dialect.name == "postgresql":
        return statement.with_for_update(skip_locked=skip_locked)
    return statement


def _outcome(job: ExplanationJob, *, processed: bool) -> ExplanationRunOutcome:
    outcome = "completed" if job.status == "completed" else job.outcome
    return ExplanationRunOutcome(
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
) -> ExplanationRunOutcome:
    return ExplanationRunOutcome(
        job_id=claim.job_id,
        idempotency_key=claim.idempotency_key,
        processed=processed,
        status=status,
        outcome=outcome,
    )


def build_worker_from_settings(
    settings: Settings | None = None,
) -> tuple[ExplanationWorker, Engine]:
    """Build a deployed explanation worker and its engine from environment-backed settings."""
    resolved = get_settings() if settings is None else settings
    engine = create_engine_from_url(database_url_from_settings(resolved))
    worker = ExplanationWorker(
        session_factory=create_session_factory(engine),
        language_model=build_language_model_adapter(resolved),
        clock=SystemClock(),
        policy=ExplanationRetryPolicy(
            max_attempts=resolved.explanation_max_attempts,
            base_backoff_seconds=resolved.explanation_backoff_base_seconds,
        ),
    )
    return worker, engine


ExplanationWorkerFromSettings = build_worker_from_settings
VisitExplanationWorker = ExplanationWorker


def main(argv: list[str] | None = None) -> int:
    """Run the explanation queue worker process: drain due jobs once or poll continuously."""
    parser = argparse.ArgumentParser(description="MedClarity explanation queue worker")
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
                time.sleep(settings.explanation_worker_poll_seconds)
    except KeyboardInterrupt:
        return 0
    finally:
        dispose = getattr(engine, "dispose", None)
        if callable(dispose):
            dispose()


if __name__ == "__main__":
    raise SystemExit(main())
