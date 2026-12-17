"""Idempotent PostgreSQL-backed transcription queue worker (FEAT-003, NFR-001, NFR-035).

A job is enqueued idempotently when C-012 accepts a Recording. Each worker attempt:

1. claims a due job in a short transaction (row lock + lease, no external calls),
2. loads audio from the object store and calls the pinned speech-recognition adapter with no
   database transaction open,
3. finalizes in one atomic transaction: ordered TranscriptSegment rows + Recording
   `transcribed` + expiry at transcript time + 24 hours, or the no-usable-speech fallback, or a
   retryable provider-failure state with exponential backoff and a dead-letter terminal state.

No partial transcript is ever published, and logs carry only pseudonymous identifiers, event
names, and safe error codes.
"""

from __future__ import annotations

import argparse
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, Select, and_, delete, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.audio_conversion import (
    AudioConversionError,
    AudioConverter,
    FfmpegAudioConverter,
    prepare_audio_for_speech_recognition,
)
from app.adapters.object_store import Bucket, ObjectStore, ObjectStoreError, S3ObjectStore
from app.adapters.speech_recognition import (
    NoUsableSpeech,
    SpeechRecognitionAdapter,
    SpeechRecognitionError,
    build_speech_recognition_adapter,
)
from app.core.config import get_settings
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
from app.jobs.extraction import enqueue_visit_extraction
from app.models.consultation import ConsentRecord, Consultation
from app.models.recording import Recording, TranscriptSegment
from app.models.transcription import TranscriptionJob
from app.services.transcription.normalization import (
    NormalizedSegment,
    SegmentValidationError,
    has_usable_speech,
    normalize_segments,
)

logger = logging.getLogger("medclarity.transcription")

AUDIO_RETENTION = timedelta(hours=24)  # NFR-035
_TRANSCRIPTION_KEY_FILTER = TranscriptionJob.idempotency_key.like("transcription:%")
_MISSING_OBJECT_CODES = frozenset({"NoSuchKey", "404", "NotFound"})
_TERMINAL_JOB_STATUSES = frozenset({"completed", "dead_letter", "cancelled"})


@dataclass(frozen=True)
class TranscriptionRetryPolicy:
    """Exponential backoff and dead-letter policy for provider failures."""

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
class TranscriptionRunOutcome:
    """Result of one idempotent job attempt or queue poll."""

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
    recording_id: str
    attempt_number: int
    object_key: str
    mime_type: str
    uploaded_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class _FinalizeContext:
    job: TranscriptionJob
    recording: Recording
    consultation: Consultation


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("transcription timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


def transcription_idempotency_key(recording_id: str) -> str:
    """Return the deterministic idempotency key for one Recording's transcription work."""
    key = f"transcription:{recording_id}"
    if not recording_id or len(key) > 256:
        raise ValueError("invalid recording id for transcription idempotency key")
    return key


def enqueue_transcription(
    session: Session,
    *,
    consultation_id: str,
    recording_id: str,
    now: datetime,
    job_id: str | None = None,
) -> TranscriptionJob:
    """Enqueue one queued transcription job idempotently within the caller's transaction."""
    resolved_now = _utc(now)
    key = transcription_idempotency_key(recording_id)
    existing = session.scalar(
        select(TranscriptionJob).where(TranscriptionJob.idempotency_key == key)
    )
    if existing is not None:
        return existing
    job = TranscriptionJob(
        id=job_id or new_id(),
        consultation_id=consultation_id,
        recording_id=recording_id,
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


class TranscriptionWorker:
    """Claim due jobs, call the provider outside transactions, and finalize atomically."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        object_store: ObjectStore,
        speech_recognition: SpeechRecognitionAdapter,
        clock: Clock,
        policy: TranscriptionRetryPolicy | None = None,
        lease_timeout: timedelta = timedelta(minutes=5),
        audio_converter: AudioConverter | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._object_store = object_store
        self._speech_recognition = speech_recognition
        # The job guarantees FEAT-003 conversion (webm/mp4 to wav) before the adapter
        # call; production wiring can rely on the ffmpeg default, tests inject a fake.
        self._audio_converter: AudioConverter = audio_converter or FfmpegAudioConverter()
        self._clock = clock
        self._policy = policy or TranscriptionRetryPolicy()
        self._lease_timeout = lease_timeout

    def _now(self) -> datetime:
        return _utc(self._clock.now())

    def __call__(self, idempotency_key: str) -> TranscriptionRunOutcome:
        return self.run(idempotency_key)

    def run(self, idempotency_key: str) -> TranscriptionRunOutcome:
        """Process the specific job identified by `idempotency_key` idempotently."""
        if not idempotency_key or not idempotency_key.strip():
            raise ValueError("an idempotency key is required for every job run")
        token = set_correlation_id(resolve_correlation_id(None))
        try:
            now = self._now()
            with session_scope(self._session_factory) as session:
                statement = select(TranscriptionJob).where(
                    TranscriptionJob.idempotency_key == idempotency_key,
                    _TRANSCRIPTION_KEY_FILTER,
                )
                job = session.scalar(_lock_statement(session, statement))
                if job is None:
                    return TranscriptionRunOutcome(
                        job_id=None,
                        idempotency_key=idempotency_key,
                        processed=False,
                        status="missing",
                        outcome=None,
                    )
                prepared = self._prepare_claim(session, job, now)
                if isinstance(prepared, TranscriptionRunOutcome):
                    return prepared
                claim = prepared
            return self._execute_claim(claim)
        finally:
            reset_correlation_id(token)

    def run_once(self) -> TranscriptionRunOutcome | None:
        """Claim and process the next due job, or return None when the queue is idle."""
        token = set_correlation_id(resolve_correlation_id(None))
        try:
            now = self._now()
            with session_scope(self._session_factory) as session:
                statement = (
                    select(TranscriptionJob)
                    .where(
                        _TRANSCRIPTION_KEY_FILTER,
                        or_(
                            and_(
                                TranscriptionJob.status.in_(("queued", "failed")),
                                TranscriptionJob.next_attempt_at <= now,
                            ),
                            and_(
                                TranscriptionJob.status == "processing",
                                TranscriptionJob.lease_expires_at.is_not(None),
                                TranscriptionJob.lease_expires_at <= now,
                            ),
                        )
                    )
                    .order_by(
                        TranscriptionJob.next_attempt_at.asc(),
                        TranscriptionJob.created_at.asc(),
                        TranscriptionJob.id.asc(),
                    )
                    .limit(1)
                )
                job = session.scalar(_lock_statement(session, statement, skip_locked=True))
                if job is None:
                    return None
                prepared = self._prepare_claim(session, job, now)
                if isinstance(prepared, TranscriptionRunOutcome):
                    return prepared
                claim = prepared
            return self._execute_claim(claim)
        finally:
            reset_correlation_id(token)

    def drain_due(self, *, limit: int = 100) -> list[TranscriptionRunOutcome]:
        """Process up to `limit` currently due jobs (used by the `--once` worker mode)."""
        outcomes: list[TranscriptionRunOutcome] = []
        for _ in range(limit):
            outcome = self.run_once()
            if outcome is None:
                break
            outcomes.append(outcome)
        return outcomes

    def _prepare_claim(
        self, session: Session, job: TranscriptionJob, now: datetime
    ) -> _Claim | TranscriptionRunOutcome:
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
        recording = session.get(Recording, job.recording_id)
        consent = (
            session.scalar(
                select(ConsentRecord).where(ConsentRecord.consultation_id == job.consultation_id)
            )
            if consultation is not None
            else None
        )
        if (
            consultation is None
            or consultation.status == "deleted"
            or recording is None
            or recording.consultation_id != consultation.id
            or (consent is not None and consent.revoked_at is not None)
        ):
            self._cancel_job(job, now)
            return _outcome(job, processed=False)
        if recording.status != "accepted":
            if recording.status == "transcribed":
                job.status = "completed"
                job.outcome = "transcribed"
                job.lease_expires_at = None
                job.updated_at = now
            else:
                self._cancel_job(job, now)
            return _outcome(job, processed=False)

        uploaded_at = _utc(recording.uploaded_at)
        expires_at = _utc(recording.expires_at)
        if expires_at <= now or uploaded_at + AUDIO_RETENTION <= now:
            job.status = "dead_letter"
            job.last_error_code = "audio_expired"
            job.lease_expires_at = None
            job.outcome = None
            job.updated_at = now
            consultation.status = "failed"
            consultation.updated_at = now
            logger.warning(
                "transcription_dead_lettered",
                extra={
                    "consultation_id": consultation.id,
                    "recording_id": recording.id,
                    "job_id": job.id,
                    "attempt": job.attempts,
                    "error_code": "audio_expired",
                },
            )
            return _outcome(job, processed=True)

        job.status = "processing"
        job.attempts = job.attempts + 1
        job.lease_expires_at = now + self._lease_timeout
        job.last_error_code = None
        job.updated_at = now
        consultation.status = "processing"
        consultation.updated_at = now
        return _Claim(
            job_id=job.id,
            idempotency_key=job.idempotency_key,
            consultation_id=job.consultation_id,
            recording_id=job.recording_id,
            attempt_number=job.attempts,
            object_key=recording.object_key,
            mime_type=recording.mime_type,
            uploaded_at=uploaded_at,
            expires_at=expires_at,
        )

    @staticmethod
    def _cancel_job(job: TranscriptionJob, now: datetime) -> None:
        job.status = "cancelled"
        job.outcome = "cancelled"
        job.lease_expires_at = None
        job.updated_at = now

    def _execute_claim(self, claim: _Claim) -> TranscriptionRunOutcome:
        now = self._now()
        try:
            audio = self._object_store.get_bytes(Bucket.AUDIO, claim.object_key)
        except ObjectStoreError as exc:
            if exc.code in _MISSING_OBJECT_CODES:
                return self._finalize_failure(
                    claim, "audio_unavailable", now, nonretryable=True
                )
            return self._finalize_failure(claim, "object_store_error", now)
        except Exception:
            return self._finalize_failure(claim, "object_store_error", now)

        try:
            prepared_audio = prepare_audio_for_speech_recognition(
                audio,
                mime_type=claim.mime_type,
                converter=self._audio_converter,
            )
        except AudioConversionError as exc:
            return self._finalize_failure(claim, exc.code, now)

        try:
            result = self._speech_recognition.transcribe(
                prepared_audio.data,
                mime_type=prepared_audio.mime_type,
                idempotency_key=claim.idempotency_key,
            )
        except NoUsableSpeech:
            return self._handle_no_speech(claim, now)
        except SpeechRecognitionError as exc:
            return self._finalize_failure(claim, exc.code, now)
        except Exception:
            return self._finalize_failure(claim, "provider_error", now)

        try:
            segments = normalize_segments(result.segments)
        except SegmentValidationError:
            return self._finalize_failure(claim, "malformed_output", now)
        if not has_usable_speech(segments):
            return self._handle_no_speech(claim, now)
        return self._finalize_success(claim, segments, now)

    def _handle_no_speech(self, claim: _Claim, now: datetime) -> TranscriptionRunOutcome:
        try:
            self._object_store.delete(Bucket.AUDIO, claim.object_key)
        except ObjectStoreError as exc:
            if exc.code not in _MISSING_OBJECT_CODES:
                return self._finalize_failure(claim, "object_store_error", now)
        except Exception:
            return self._finalize_failure(claim, "object_store_error", now)
        return self._finalize_no_speech(claim, now)

    def _lock_context(
        self, session: Session, claim: _Claim, now: datetime
    ) -> tuple[_FinalizeContext | None, TranscriptionRunOutcome | None]:
        statement = select(TranscriptionJob).where(TranscriptionJob.id == claim.job_id)
        job = session.scalar(_lock_statement(session, statement))
        if job is None:
            return None, TranscriptionRunOutcome(
                job_id=claim.job_id,
                idempotency_key=claim.idempotency_key,
                processed=False,
                status="missing",
                outcome=None,
            )
        if job.status != "processing":
            return None, _outcome(job, processed=False)

        consultation = session.get(Consultation, job.consultation_id)
        recording = session.get(Recording, job.recording_id)
        consent = (
            session.scalar(
                select(ConsentRecord).where(ConsentRecord.consultation_id == job.consultation_id)
            )
            if consultation is not None
            else None
        )
        if (
            consultation is None
            or consultation.status == "deleted"
            or recording is None
            or recording.status != "accepted"
            or recording.consultation_id != consultation.id
            or (consent is not None and consent.revoked_at is not None)
        ):
            if (
                recording is not None
                and recording.status == "transcribed"
                and consultation is not None
                and consultation.status != "deleted"
            ):
                job.status = "completed"
                job.outcome = "transcribed"
                job.lease_expires_at = None
                job.updated_at = now
            else:
                self._cancel_job(job, now)
            return None, _outcome(job, processed=False)
        return _FinalizeContext(job=job, recording=recording, consultation=consultation), None

    def _finalize_success(
        self,
        claim: _Claim,
        segments: list[NormalizedSegment],
        now: datetime,
    ) -> TranscriptionRunOutcome:
        with session_scope(self._session_factory) as session:
            context, skipped = self._lock_context(session, claim, now)
            if context is None:
                return skipped or _outcome_for_claim(claim, "cancelled", None)
            job = context.job
            recording = context.recording
            consultation = context.consultation

            session.execute(
                delete(TranscriptSegment).where(
                    TranscriptSegment.recording_id == recording.id
                )
            )
            session.add_all(
                [
                    TranscriptSegment(
                        id=new_id(),
                        consultation_id=consultation.id,
                        recording_id=recording.id,
                        speaker=segment.speaker,
                        start_seconds=segment.start_seconds,
                        end_seconds=segment.end_seconds,
                        text=segment.text,
                        confidence=segment.confidence,
                        unclear=segment.unclear,
                        created_at=now,
                    )
                    for segment in segments
                ]
            )
            recording.status = "transcribed"
            recording.rejection_reason = None
            recording.expires_at = now + AUDIO_RETENTION
            consultation.status = "processing"
            consultation.updated_at = now
            enqueue_visit_extraction(
                session,
                consultation_id=consultation.id,
                now=now,
            )
            job.status = "completed"
            job.outcome = "transcribed"
            job.last_error_code = None
            job.lease_expires_at = None
            job.updated_at = now
        logger.info(
            "transcription_completed",
            extra={
                "consultation_id": claim.consultation_id,
                "recording_id": claim.recording_id,
                "job_id": claim.job_id,
                "segment_count": len(segments),
            },
        )
        return _outcome_for_claim(claim, "completed", "transcribed", processed=True)

    def _finalize_no_speech(self, claim: _Claim, now: datetime) -> TranscriptionRunOutcome:
        with session_scope(self._session_factory) as session:
            context, skipped = self._lock_context(session, claim, now)
            if context is None:
                return skipped or _outcome_for_claim(claim, "cancelled", None)
            job = context.job
            recording = context.recording
            consultation = context.consultation

            session.execute(
                delete(TranscriptSegment).where(
                    TranscriptSegment.recording_id == recording.id
                )
            )
            recording.status = "rejected"
            recording.rejection_reason = "no_speech"
            recording.expires_at = now
            consultation.status = "recording"
            consultation.updated_at = now
            job.status = "completed"
            job.outcome = "no_speech"
            job.last_error_code = None
            job.lease_expires_at = None
            job.updated_at = now
        logger.info(
            "transcription_no_speech",
            extra={
                "consultation_id": claim.consultation_id,
                "recording_id": claim.recording_id,
                "job_id": claim.job_id,
            },
        )
        return _outcome_for_claim(claim, "completed", "no_speech", processed=True)

    def _finalize_failure(
        self,
        claim: _Claim,
        error_code: str,
        now: datetime,
        *,
        nonretryable: bool = False,
    ) -> TranscriptionRunOutcome:
        with session_scope(self._session_factory) as session:
            context, skipped = self._lock_context(session, claim, now)
            if context is None:
                return skipped or _outcome_for_claim(claim, "cancelled", None)
            job = context.job
            recording = context.recording
            consultation = context.consultation

            deadline = min(
                _utc(recording.expires_at),
                _utc(recording.uploaded_at) + AUDIO_RETENTION,
            )
            retry_scheduled = False
            if nonretryable or job.attempts >= self._policy.max_attempts:
                dead_letter = True
            else:
                next_attempt = now + self._policy.backoff_for(job.attempts)
                dead_letter = next_attempt >= deadline
                if not dead_letter:
                    job.status = "failed"
                    job.next_attempt_at = next_attempt
                    job.last_error_code = error_code
                    job.lease_expires_at = None
                    job.outcome = None
                    job.updated_at = now
                    retry_scheduled = True
                    dead_letter = False

            if dead_letter:
                job.status = "dead_letter"
                job.last_error_code = error_code
                job.lease_expires_at = None
                job.outcome = None
                job.updated_at = now

            if error_code == "audio_unavailable":
                recording.expires_at = now
            else:
                recording.expires_at = _utc(recording.uploaded_at) + AUDIO_RETENTION
            consultation.status = "failed"
            consultation.updated_at = now
            status = job.status

        log_extra = {
            "consultation_id": claim.consultation_id,
            "recording_id": claim.recording_id,
            "job_id": claim.job_id,
            "attempt": claim.attempt_number,
            "error_code": error_code,
            "retry_scheduled": retry_scheduled,
        }
        logger.warning("transcription_failed", extra=log_extra)
        if not retry_scheduled:
            logger.error("transcription_dead_lettered", extra=log_extra)
        return _outcome_for_claim(claim, status, None, processed=True)


def _lock_statement(
    session: Session,
    statement: Select[TranscriptionJob],
    *,
    skip_locked: bool = False,
) -> Select[TranscriptionJob]:
    """Apply a PostgreSQL row lock outside SQLite test environments."""
    bind = session.bind
    if bind is not None and bind.dialect.name == "postgresql":
        return statement.with_for_update(skip_locked=skip_locked)
    return statement


def _outcome(job: TranscriptionJob, *, processed: bool) -> TranscriptionRunOutcome:
    return TranscriptionRunOutcome(
        job_id=job.id,
        idempotency_key=job.idempotency_key,
        processed=processed,
        status=job.status,
        outcome=job.outcome,
    )


def _outcome_for_claim(
    claim: _Claim,
    status: str,
    outcome: str | None,
    *,
    processed: bool = False,
) -> TranscriptionRunOutcome:
    return TranscriptionRunOutcome(
        job_id=claim.job_id,
        idempotency_key=claim.idempotency_key,
        processed=processed,
        status=status,
        outcome=outcome,
    )


def build_worker_from_settings(
    settings: object | None = None,
) -> tuple[TranscriptionWorker, Engine]:
    """Build a deployed worker and its engine from environment-backed settings."""
    from app.core.config import Settings

    resolved = get_settings() if settings is None else settings
    if not isinstance(resolved, Settings):
        raise TypeError("settings must be a Settings instance")
    engine = create_engine_from_url(database_url_from_settings(resolved))
    worker = TranscriptionWorker(
        session_factory=create_session_factory(engine),
        object_store=S3ObjectStore.from_settings(resolved),
        speech_recognition=build_speech_recognition_adapter(resolved),
        clock=SystemClock(),
        audio_converter=FfmpegAudioConverter(),
        policy=TranscriptionRetryPolicy(
            max_attempts=resolved.transcription_max_attempts,
            base_backoff_seconds=resolved.transcription_backoff_base_seconds,
        ),
    )
    return worker, engine


def main(argv: list[str] | None = None) -> int:
    """Run the queue worker process: drain due jobs once or poll continuously."""
    parser = argparse.ArgumentParser(description="MedClarity transcription queue worker")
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
                time.sleep(settings.transcription_worker_poll_seconds)
    except KeyboardInterrupt:
        return 0
    finally:
        dispose = getattr(engine, "dispose", None)
        if callable(dispose):
            dispose()


if __name__ == "__main__":
    raise SystemExit(main())
