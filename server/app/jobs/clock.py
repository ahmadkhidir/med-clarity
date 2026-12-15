"""Injectable clock for scheduled jobs and retention boundary behavior."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from app.db.types import utcnow


class Clock(Protocol):
    """Time source injected into jobs so expiry boundaries are deterministic in tests."""

    def now(self) -> datetime:
        """Return the current aware UTC datetime."""


class SystemClock:
    """Production clock backed by the system UTC clock."""

    def now(self) -> datetime:
        return utcnow()


@dataclass
class FixedClock:
    """Test clock that returns a caller-controlled UTC instant."""

    current: datetime

    def now(self) -> datetime:
        if self.current.tzinfo is None:
            raise ValueError("FixedClock requires a timezone-aware datetime")
        return self.current.astimezone(UTC)

    def advance_to(self, instant: datetime) -> None:
        """Move the clock to another aware UTC instant."""
        if instant.tzinfo is None:
            raise ValueError("FixedClock requires a timezone-aware datetime")
        self.current = instant.astimezone(UTC)
