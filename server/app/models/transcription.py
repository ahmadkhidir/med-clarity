"""PostgreSQL-backed transcription queue job model (FEAT-003, NFR-001, NFR-035).

The queue is an internal operational table, not one of the 17 contract entities in
`docs/MedClarity/schema.md`. It carries no consultation content: only pseudonymous identifiers,
lifecycle status, retry counters, and a safe provider error code for dead-letter triage.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, new_id
from app.db.types import UtcDateTime, utcnow

JOB_STATUSES = ("queued", "processing", "completed", "failed", "dead_letter", "cancelled")
JOB_OUTCOMES = ("transcribed", "no_speech", "cancelled")


class TranscriptionJob(Base):
    """One idempotent transcription work item for one accepted Recording."""

    __tablename__ = "transcription_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued','processing','completed','failed','dead_letter','cancelled')",
            name="status_valid",
        ),
        CheckConstraint(
            "outcome IS NULL OR outcome IN ('transcribed','no_speech','cancelled')",
            name="outcome_valid",
        ),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        CheckConstraint(
            '"idempotencyKey" IS NULL OR length("idempotencyKey") <= 256',
            name="idempotency_key_max_length",
        ),
        CheckConstraint(
            '"lastErrorCode" IS NULL OR length("lastErrorCode") <= 64',
            name="last_error_code_max_length",
        ),
        UniqueConstraint("idempotencyKey", name="uq_transcription_jobs_idempotencyKey"),
        Index("ix_transcription_jobs_status_next_attempt", "status", "nextAttemptAt"),
        Index("ix_transcription_jobs_consultation_id", "consultationId"),
        Index("ix_transcription_jobs_recording_id", "recordingId"),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    consultation_id: Mapped[str] = mapped_column(
        "consultationId",
        String(128),
        ForeignKey("consultations.id", ondelete="CASCADE"),
        nullable=False,
    )
    recording_id: Mapped[str] = mapped_column(
        "recordingId",
        String(128),
        ForeignKey("recordings.id", ondelete="CASCADE"),
        nullable=False,
    )
    idempotency_key: Mapped[str] = mapped_column(
        "idempotencyKey", String(256), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(
        "nextAttemptAt", UtcDateTime, nullable=False, default=utcnow
    )
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        "leaseExpiresAt", UtcDateTime, nullable=True
    )
    last_error_code: Mapped[str | None] = mapped_column(
        "lastErrorCode", String(64), nullable=True
    )
    outcome: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt", UtcDateTime, nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        "updatedAt", UtcDateTime, nullable=False, default=utcnow
    )
