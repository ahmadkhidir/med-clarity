"""Follow-up request ledger mapping onto the shared operational job table (FEAT-006).

Follow-up requests are synchronous, but their transport request-token idempotency and rate-limit
state share the internal `transcription_jobs` table under the `follow-up:` idempotency-key
namespace, matching the existing explanation and extraction namespaces. The alias stores no
question, answer, transcript, or reference content and adds no new table to the schema.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Index
from sqlalchemy.orm import Mapped, synonym

from app.db.base import Base
from app.models.transcription import TranscriptionJob

# Message identifiers are deterministic from the consultation and request-token hash so a retried
# completed request can find its stored exchange without storing the request token or message ids.
FOLLOW_UP_IDEMPOTENCY_PREFIX = "follow-up:"

# Supports follow-up rate-window and concurrency queries over the shared operational job table.
FOLLOW_UP_RATE_INDEX = Index(
    "ix_transcription_jobs_consultation_created",
    TranscriptionJob.__table__.c.consultationId,
    TranscriptionJob.__table__.c.createdAt,
    unique=False,
)


class FollowUpRequest(Base):
    """One idempotent follow-up request state row backed by the shared job table."""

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
