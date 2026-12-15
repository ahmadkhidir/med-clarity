"""Grounded explanation, statement, and citation models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, new_id
from app.db.types import UtcDateTime, utcnow

_SECTION_VALUES = "'condition','tests','medicines','follow_up','warning_signs'"
_LANGUAGE_VALUES = "'en-NG','pcm','ha','yo','ig'"
_REFERENCE_FIELDS = "'uses','warnings','dose'"


class Explanation(Base):
    """Sensitive health data: one language version of a consultation explanation."""

    __tablename__ = "explanations"
    __table_args__ = (
        CheckConstraint(f"language IN ({_LANGUAGE_VALUES})", name="language_valid"),
        CheckConstraint("status IN ('pending','ready','failed')", name="status_valid"),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    consultation_id: Mapped[str] = mapped_column(
        "consultationId",
        String(128),
        ForeignKey("consultations.id", ondelete="CASCADE"),
        nullable=False,
    )
    language: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt", UtcDateTime, nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        "updatedAt", UtcDateTime, nullable=False, default=utcnow
    )


class ExplanationStatement(Base):
    """Sensitive health data: one plain-language statement in an explanation."""

    __tablename__ = "explanation_statements"
    __table_args__ = (
        CheckConstraint(f"section IN ({_SECTION_VALUES})", name="section_valid"),
        CheckConstraint("position >= 0", name="position_non_negative"),
        CheckConstraint("text IS NULL OR length(text) <= 4000", name="text_max_length"),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    explanation_id: Mapped[str] = mapped_column(
        "explanationId",
        String(128),
        ForeignKey("explanations.id", ondelete="CASCADE"),
        nullable=False,
    )
    section: Mapped[str] = mapped_column(String(32), nullable=False)
    text: Mapped[str] = mapped_column(String(4000), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt", UtcDateTime, nullable=False, default=utcnow
    )


class ExplanationCitation(Base):
    """Sensitive health data: a transcript segment or reference field backing one statement."""

    __tablename__ = "explanation_citations"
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
            '("medicineReferenceId" IS NOT NULL AND "quoteLanguage" IS NULL) '
            'OR ("medicineReferenceId" IS NULL AND "quoteLanguage" IS NOT NULL)',
            name="quote_language_matches_source",
        ),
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
    statement_id: Mapped[str] = mapped_column(
        "statementId",
        String(128),
        ForeignKey("explanation_statements.id", ondelete="CASCADE"),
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
