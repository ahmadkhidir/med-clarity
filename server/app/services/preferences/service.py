"""Session-scoped preference persistence for FEAT-012 (C-002, C-003)."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import new_id
from app.jobs.clock import Clock
from app.models.preference import Preference


class PreferenceService:
    """Read and upsert the single Preference row bound to one browser session key."""

    def __init__(self, *, session: Session, clock: Clock) -> None:
        self._session = session
        self._clock = clock

    def _now(self) -> datetime:
        now = self._clock.now()
        if now.tzinfo is None:
            raise ValueError("preference timestamps must be timezone-aware UTC")
        return now.astimezone(UTC)

    def get_preference(self, session_key: str) -> Preference | None:
        """Return the Preference for this session, or None on first visit (C-002)."""
        return self._session.scalars(
            select(Preference).where(Preference.session_key == session_key)
        ).first()

    def save_preference(
        self,
        session_key: str,
        *,
        language: str,
        text_size: str,
        high_contrast: bool,
        autoplay: bool,
        reduce_motion: bool,
    ) -> Preference:
        """Upsert the single Preference row for this session (C-003).

        Re-saving the same editable values returns the existing row unchanged, so
        the request is idempotent for the same editable values.
        """
        existing = self.get_preference(session_key)
        if existing is not None:
            if (
                existing.language == language
                and existing.text_size == text_size
                and existing.high_contrast == high_contrast
                and existing.autoplay == autoplay
                and existing.reduce_motion == reduce_motion
            ):
                return existing
            existing.language = language
            existing.text_size = text_size
            existing.high_contrast = high_contrast
            existing.autoplay = autoplay
            existing.reduce_motion = reduce_motion
            existing.updated_at = self._now()
            try:
                self._session.commit()
            except Exception:
                self._session.rollback()
                raise
            return existing

        preference = Preference(
            id=new_id(),
            session_key=session_key,
            language=language,
            text_size=text_size,
            high_contrast=high_contrast,
            autoplay=autoplay,
            reduce_motion=reduce_motion,
            updated_at=self._now(),
        )
        try:
            self._session.add(preference)
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        return preference