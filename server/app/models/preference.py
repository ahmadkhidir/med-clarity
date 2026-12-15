"""Browser session preference model."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, new_id
from app.db.types import UtcDateTime, utcnow


class Preference(Base):
    """Personal data: display and language preferences for one browser session."""

    __tablename__ = "preferences"
    __table_args__ = (
        CheckConstraint("language IN ('en-NG','pcm','ha','yo','ig')", name="language_valid"),
        CheckConstraint("\"textSize\" IN ('default','large','xlarge')", name="text_size_valid"),
        CheckConstraint(
            '"sessionKey" IS NULL OR length("sessionKey") <= 128',
            name="session_key_max_length",
        ),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    session_key: Mapped[str] = mapped_column("sessionKey", String(128), nullable=False)
    language: Mapped[str] = mapped_column(String(16), nullable=False)
    text_size: Mapped[str] = mapped_column("textSize", String(16), nullable=False)
    high_contrast: Mapped[bool] = mapped_column("highContrast", Boolean, nullable=False)
    autoplay: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reduce_motion: Mapped[bool] = mapped_column("reduceMotion", Boolean, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        "updatedAt", UtcDateTime, nullable=False, default=utcnow
    )
