"""Follow-up conversation message and citation models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, new_id
from app.db.types import UtcDateTime, utcnow

_LANGUAGE_VALUES = "'en-NG','pcm','ha','yo','ig'"
_REFERENCE_FIELDS = "'uses','warnings','dose'"


class Message(Base):
    """Sensitive health data: one patient question or agent reply in the consultation chat."""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('patient','agent')", name="role_valid"),
        CheckConstraint(
            "kind IN ('question','answer','refusal','escalation','emergency')", name="kind_valid"
        ),
        CheckConstraint(f"language IN ({_LANGUAGE_VALUES})", name="language_valid"),
        CheckConstraint(
            "classification IS NULL OR classification IN "
            "('answerable','unclear','out_of_scope','emergency')",
            name="classification_valid",
        ),
        CheckConstraint("text IS NULL OR length(text) <= 4000", name="text_max_length"),
        CheckConstraint("reason IS NULL OR length(reason) <= 1000", name="reason_max_length"),
        CheckConstraint(
            '"nextStep" IS NULL OR length("nextStep") <= 1000', name="next_step_max_length"
        ),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    consultation_id: Mapped[str] = mapped_column(
        "consultationId",
        String(128),
        ForeignKey("consultations.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    text: Mapped[str] = mapped_column(String(4000), nullable=False)
    language: Mapped[str] = mapped_column(String(16), nullable=False)
    classification: Mapped[str | None] = mapped_column(String(16), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    next_step: Mapped[str | None] = mapped_column("nextStep", String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt", UtcDateTime, nullable=False, default=utcnow
    )


class MessageCitation(Base):
    """Sensitive health data: a transcript segment or reference field backing one agent reply."""

    __tablename__ = "message_citations"
    __table_args__ = (
        CheckConstraint(
            '("segmentId" IS NOT NULL) <> ("medicineReferenceId" IS NOT NULL)',
            name="exactly_one_source",
        ),
        CheckConstraint(
            '("medicineReferenceId" IS NOT NULL AND "referenceField" IS NOT NULL) '
            'OR ("medicineReferenceId" IS NULL AND "referenceField" IS NULL)',
            name="reference_field_matches_source",
        ),
        CheckConstraint(
            f'"referenceField" IS NULL OR "referenceField" IN ({_REFERENCE_FIELDS})',
            name="reference_field_valid",
        ),
        CheckConstraint(f'"quoteLanguage" IN ({_LANGUAGE_VALUES})', name="quote_language_valid"),
        CheckConstraint(
            '("medicineReferenceId" IS NOT NULL AND "quoteStartSeconds" IS NULL) '
            'OR ("medicineReferenceId" IS NULL AND "quoteStartSeconds" IS NOT NULL)',
            name="quote_start_matches_source",
        ),
        CheckConstraint(
            '"quoteStartSeconds" IS NULL OR '
            '("quoteStartSeconds" >= 0 AND "quoteStartSeconds" <= 600)',
            name="quote_start_bounds",
        ),
        CheckConstraint("quote IS NULL OR length(quote) <= 2000", name="quote_max_length"),
        CheckConstraint(
            '"quoteTranslation" IS NULL OR length("quoteTranslation") <= 2000',
            name="quote_translation_max_length",
        ),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    message_id: Mapped[str] = mapped_column(
        "messageId",
        String(128),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
    )
    segment_id: Mapped[str | None] = mapped_column(
        "segmentId",
        String(128),
        ForeignKey("transcript_segments.id", ondelete="CASCADE"),
        nullable=True,
    )
    medicine_reference_id: Mapped[str | None] = mapped_column(
        "medicineReferenceId",
        String(128),
        ForeignKey("medicine_references.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reference_field: Mapped[str | None] = mapped_column("referenceField", String(16), nullable=True)
    quote: Mapped[str] = mapped_column(String(2000), nullable=False)
    quote_translation: Mapped[str | None] = mapped_column(
        "quoteTranslation", String(2000), nullable=True
    )
    quote_language: Mapped[str | None] = mapped_column("quoteLanguage", String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt", UtcDateTime, nullable=False, default=utcnow
    )
    quote_start_seconds: Mapped[float | None] = mapped_column(
        "quoteStartSeconds", Float, nullable=True
    )
