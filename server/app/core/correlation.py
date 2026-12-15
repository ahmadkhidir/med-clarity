"""Per-request correlation ID context shared by middleware, error envelopes, and logs.

C-001 declares `X-Correlation-ID` as a transport-only header of 1 to 128 characters (NFR-023).
"""

from __future__ import annotations

from contextvars import ContextVar, Token
from uuid import uuid4

CORRELATION_ID_HEADER = "X-Correlation-ID"
MAX_CORRELATION_ID_LENGTH = 128

_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def get_correlation_id() -> str | None:
    """Return the correlation ID bound to the current request or job context."""
    return _correlation_id.get()


def set_correlation_id(correlation_id: str) -> Token[str | None]:
    """Bind a correlation ID to the current context and return its reset token."""
    return _correlation_id.set(correlation_id)


def reset_correlation_id(token: Token[str | None]) -> None:
    """Restore the previous correlation ID context."""
    _correlation_id.reset(token)


def resolve_correlation_id(candidate: str | None) -> str:
    """Use a valid incoming correlation ID or generate a fresh one.

    Invalid or oversized client values are replaced rather than echoed into logs or error payloads,
    keeping every correlation ID within the C-001 `CorrelationId` bounds (1-128 printable chars).
    """
    if candidate is not None:
        normalized = candidate.strip()
        if (
            1 <= len(normalized) <= MAX_CORRELATION_ID_LENGTH
            and all(character.isprintable() for character in normalized)
        ):
            return normalized
    return uuid4().hex
