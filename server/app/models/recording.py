"""Consultation recording and transcript segment models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, new_id
from app.db.types import UtcDateTime, utcnow


class Recording(Base):
    """Personal data: the consultation audio object and its processing state."""

    __tablename__ = "recordings"
    __table_args__ = (
        CheckConstraint(
            '"durationSeconds" >= 0 AND "durationSeconds" <= 600', name="duration_bounds"
        ),
        CheckConstraint('"sizeBytes" >= 0 AND "sizeBytes" <= 26214400', name="size_bounds"),
        CheckConstraint(
            "\"mimeType\" IN ('audio/webm','audio/mp4','audio/mpeg','audio/wav')",
            name="mime_type_valid",
        ),
        CheckConstraint(
            "status IN ('uploaded','accepted','rejected','transcribed','deleted')",
            name="status_valid",
        ),
        CheckConstraint(
            '"rejectionReason" IS NULL OR "rejectionReason" IN '
            "('microphone_denied','no_speech','too_long','unsupported_format','upload_failed')",
            name="rejection_reason_valid",
        ),
        CheckConstraint(
            '"objectKey" IS NULL OR length("objectKey") <= 256', name="object_key_max_length"
        ),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    consultation_id: Mapped[str] = mapped_column(
        "consultationId",
        String(128),
        ForeignKey("consultations.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    object_key: Mapped[str] = mapped_column("objectKey", String(256), nullable=False)
    duration_seconds: Mapped[int] = mapped_column("durationSeconds", Integer, nullable=False)
    mime_type: Mapped[str] = mapped_column("mimeType", String(32), nullable=False)
    size_bytes: Mapped[int] = mapped_column("sizeBytes", Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    rejection_reason: Mapped[str | None] = mapped_column(
        "rejectionReason", String(32), nullable=True
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        "uploadedAt", UtcDateTime, nullable=False, default=utcnow
    )
    expires_at: Mapped[datetime] = mapped_column("expiresAt", UtcDateTime, nullable=False)


class TranscriptSegment(Base):
    """Sensitive health data: one speaker-labelled segment of the consultation transcript."""

    __tablename__ = "transcript_segments"
    __table_args__ = (
        CheckConstraint("speaker IN ('clinician','patient','unclear')", name="speaker_valid"),
        CheckConstraint(
            '"startSeconds" >= 0 AND "startSeconds" <= 600', name="start_seconds_bounds"
        ),
        CheckConstraint('"endSeconds" >= 0 AND "endSeconds" <= 600', name="end_seconds_bounds"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_bounds"),
        CheckConstraint("text IS NULL OR length(text) <= 4000", name="text_max_length"),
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
    speaker: Mapped[str] = mapped_column(String(16), nullable=False)
    start_seconds: Mapped[float] = mapped_column("startSeconds", Float, nullable=False)
    end_seconds: Mapped[float] = mapped_column("endSeconds", Float, nullable=False)
    text: Mapped[str] = mapped_column(String(4000), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    unclear: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt", UtcDateTime, nullable=False, default=utcnow
    )
