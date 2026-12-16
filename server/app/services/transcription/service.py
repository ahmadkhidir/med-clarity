"""Transcript read and retry domain service for C-015 and C-016 (FEAT-003, NFR-035)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import new_id
from app.jobs.clock import Clock
from app.models.consultation import Consultation
from app.models.recording import Recording, TranscriptSegment
from app.models.transcription import TranscriptionJob
from app.services.consent.access import AccessContext

AUDIO_RETENTION = timedelta(hours=24)  # NFR-035: audio kept for provider-failure retry
_RETRYABLE_JOB_STATUSES = frozenset({"failed", "dead_letter"})
_NON_RETRYABLE_ERRORS = frozenset({"audio_unavailable"})


class TranscriptServiceError(Exception):
    """Status-only transcript failure translated to the shared HTTP error envelope."""

    def __init__(self, status_code: int, *, retryable: bool | None = None) -> None:
        super().__init__(f"transcript operation failed with status {status_code}")
        self.status_code = status_code
        self.retryable = retryable


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("transcription timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


def audio_is_retained(recording: Recording, now: datetime) -> bool:
    """Return whether the recording audio is still inside its 24-hour retention window."""
    return (
        _utc(recording.expires_at) > now
        and _utc(recording.uploaded_at) + AUDIO_RETENTION > now
    )


class TranscriptService:
    """Serve ordered transcripts and coordinate provider-failure retries."""

    def __init__(self, *, session: Session, clock: Clock) -> None:
        self._session = session
        self._clock = clock

    def _now(self) -> datetime:
        return _utc(self._clock.now())

    def _load_consultation(self, consultation_id: str) -> Consultation:
        consultation = self._session.get(Consultation, consultation_id)
        if consultation is None:
            raise TranscriptServiceError(404)
        if consultation.status == "deleted":
            raise TranscriptServiceError(410)
        return consultation

    def _load_recording(self, consultation_id: str) -> Recording | None:
        return self._session.scalar(
            select(Recording).where(Recording.consultation_id == consultation_id)
        )

    def _load_job(self, recording_id: str) -> TranscriptionJob | None:
        return self._session.scalar(
            select(TranscriptionJob).where(TranscriptionJob.recording_id == recording_id)
        )

    def get_transcript(self, access: AccessContext) -> list[TranscriptSegment]:
        """Return ordered transcript segments or raise the C-015 409/410 outcome."""
        consultation = self._load_consultation(access.consultation.id)
        now = self._now()
        recording = self._load_recording(consultation.id)
        if recording is None:
            raise TranscriptServiceError(409, retryable=False)

        segments = list(
            self._session.scalars(
                select(TranscriptSegment)
                .where(TranscriptSegment.consultation_id == consultation.id)
                .order_by(
                    TranscriptSegment.start_seconds.asc(),
                    TranscriptSegment.created_at.asc(),
                    TranscriptSegment.id.asc(),
                )
            )
        )
        if segments:
            return segments
        if recording.status == "transcribed":
            return []
        if recording.status == "rejected":
            raise TranscriptServiceError(409, retryable=False)

        job = self._load_job(recording.id)
        non_retryable_failure = (
            job is not None and job.last_error_code in _NON_RETRYABLE_ERRORS
        )
        if recording.status == "accepted" and consultation.status == "failed":
            retryable = audio_is_retained(recording, now) and not non_retryable_failure
            raise TranscriptServiceError(409, retryable=retryable)
        provider_failed = (
            job is not None
            and job.status in _RETRYABLE_JOB_STATUSES
            and not non_retryable_failure
        )
        if recording.status == "accepted" and provider_failed:
            raise TranscriptServiceError(
                409, retryable=audio_is_retained(recording, now)
            )
        raise TranscriptServiceError(409, retryable=False)

    def retry_transcription(self, access: AccessContext) -> Consultation:
        """Re-queue a retryable provider failure within the retained-audio window (C-016)."""
        consultation = self._load_consultation(access.consultation.id)
        now = self._now()
        recording = self._load_recording(consultation.id)
        if recording is None:
            raise TranscriptServiceError(409)
        if consultation.status != "failed" or recording.status != "accepted":
            raise TranscriptServiceError(409)
        if not audio_is_retained(recording, now):
            raise TranscriptServiceError(409)

        job = self._load_job(recording.id)
        if job is not None:
            if job.status not in _RETRYABLE_JOB_STATUSES:
                raise TranscriptServiceError(409)
            if job.last_error_code in _NON_RETRYABLE_ERRORS:
                raise TranscriptServiceError(409)
            job.status = "queued"
            job.attempts = 0
            job.next_attempt_at = now
            job.lease_expires_at = None
            job.last_error_code = None
            job.outcome = None
            job.updated_at = now
        else:
            from app.jobs.transcription import enqueue_transcription

            enqueue_transcription(
                self._session,
                consultation_id=consultation.id,
                recording_id=recording.id,
                now=now,
                job_id=new_id(),
            )

        consultation.status = "processing"
        consultation.updated_at = now
        try:
            self._session.commit()
        except IntegrityError:
            self._session.rollback()
            raise TranscriptServiceError(409) from None
        except Exception:
            self._session.rollback()
            raise
        return consultation
