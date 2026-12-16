"""Internal visit-extraction work queue shared with the operational job table.

The queue is an internal operational record, not one of the 17 contract entities. Extraction
jobs reuse the existing PostgreSQL-backed job table with a distinct `visit-extraction:`
idempotency-key namespace and a null `recordingId`, so each consultation has at most one
extraction queue item and the existing transcription queue queries remain compatible
(FEAT-004, NFR-002).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Mapped, synonym

from app.db.base import Base
from app.models.transcription import TranscriptionJob

# Extraction jobs are not tied to an audio Recording; allow the shared internal queue row to store
# a null recording reference without changing the handle shown by transcription queue queries.
TranscriptionJob.__table__.c.recordingId.nullable = True  # type: ignore[attr-defined]


class VisitExtractionJob(Base):
    """One idempotent visit-extraction work item for one consultation."""

    __table__ = TranscriptionJob.__table__

    id: Mapped[str]
    consultation_id: Mapped[str] = synonym("consultationId")
    recording_id: Mapped[str | None] = synonym("recordingId")
    idempotency_key: Mapped[str] = synonym("idempotencyKey")
    status: Mapped[str]
    attempts: Mapped[int]
    next_attempt_at: Mapped[datetime] = synonym("nextAttemptAt")
    lease_expires_at: Mapped[datetime | None] = synonym("leaseExpiresAt")
    last_error_code: Mapped[str | None] = synonym("lastErrorCode")
    outcome: Mapped[str | None]
    created_at: Mapped[datetime] = synonym("createdAt")
    updated_at: Mapped[datetime] = synonym("updatedAt")


ExtractionJob = VisitExtractionJob
