"""Visit summary, item, and source citation models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, new_id
from app.db.types import UtcDateTime, utcnow

_SECTION_VALUES = "'condition','tests','medicines','follow_up','warning_signs'"


class VisitSummary(Base):
    """Sensitive health data: the five-section summary extracted from one consultation."""

    __tablename__ = "visit_summaries"
    __table_args__ = (
        CheckConstraint("status IN ('pending','ready','failed')", name="status_valid"),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    consultation_id: Mapped[str] = mapped_column(
        "consultationId",
        String(128),
        ForeignKey("consultations.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt", UtcDateTime, nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        "updatedAt", UtcDateTime, nullable=False, default=utcnow
    )


class SummaryItem(Base):
    """Sensitive health data: one item in a visit summary section."""

    __tablename__ = "summary_items"
    __table_args__ = (
        CheckConstraint(f"section IN ({_SECTION_VALUES})", name="section_valid"),
        CheckConstraint("position >= 0", name="position_non_negative"),
        CheckConstraint("text IS NULL OR length(text) <= 2000", name="text_max_length"),
        CheckConstraint(
            '"genericName" IS NULL OR length("genericName") <= 200',
            name="generic_name_max_length",
        ),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    summary_id: Mapped[str] = mapped_column(
        "summaryId",
        String(128),
        ForeignKey("visit_summaries.id", ondelete="CASCADE"),
        nullable=False,
    )
    section: Mapped[str] = mapped_column(String(32), nullable=False)
    text: Mapped[str] = mapped_column(String(2000), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    flags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    generic_name: Mapped[str | None] = mapped_column("genericName", String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt", UtcDateTime, nullable=False, default=utcnow
    )


class SummarySource(Base):
    """Sensitive health data: the transcript segment that supports one summary item."""

    __tablename__ = "summary_sources"
    __table_args__ = (
        CheckConstraint("quote IS NULL OR length(quote) <= 2000", name="quote_max_length"),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    summary_item_id: Mapped[str] = mapped_column(
        "summaryItemId",
        String(128),
        ForeignKey("summary_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    segment_id: Mapped[str] = mapped_column(
        "segmentId",
        String(128),
        ForeignKey("transcript_segments.id", ondelete="CASCADE"),
        nullable=False,
    )
    quote: Mapped[str] = mapped_column(String(2000), nullable=False)
