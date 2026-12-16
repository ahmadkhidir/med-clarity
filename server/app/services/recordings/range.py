"""Byte-range request parsing for C-014 audio streaming."""

from __future__ import annotations

from dataclasses import dataclass

_DIGITS = frozenset("0123456789")


@dataclass(frozen=True)
class ByteRange:
    """Inclusive byte range resolved against the stored audio length."""

    start: int
    end: int


class UnsatisfiableRangeError(ValueError):
    """Raised when a syntactically valid byte range has no overlap with the audio."""


def _is_digits(value: str) -> bool:
    return bool(value) and all(character in _DIGITS for character in value)


def parse_range_header(value: str | None, size: int) -> ByteRange | None:
    """Parse a single `Range: bytes=...` header.

    Returns None when the header is absent or malformed so the caller serves the full stream
    (`200`), raises `UnsatisfiableRangeError` for a range outside the resource (`416`), and
    otherwise returns the inclusive range for a `206` response.
    """
    if value is None:
        return None
    stripped = value.strip()
    if not stripped.lower().startswith("bytes="):
        return None
    spec = stripped[len("bytes=") :].strip()
    if not spec or "," in spec or "-" not in spec:
        return None
    start_part, end_part = spec.split("-", 1)
    if not start_part and not end_part:
        return None
    if start_part and not _is_digits(start_part):
        return None
    if end_part and not _is_digits(end_part):
        return None
    if size <= 0:
        raise UnsatisfiableRangeError("no bytes available")
    if not start_part:
        suffix_length = int(end_part)
        if suffix_length <= 0:
            raise UnsatisfiableRangeError("zero-length suffix range")
        start = max(0, size - suffix_length)
        return ByteRange(start=start, end=size - 1)
    start = int(start_part)
    if start >= size:
        raise UnsatisfiableRangeError("range starts past the end")
    if not end_part:
        return ByteRange(start=start, end=size - 1)
    end = int(end_part)
    if end < start:
        raise UnsatisfiableRangeError("range end precedes start")
    return ByteRange(start=start, end=min(end, size - 1))
