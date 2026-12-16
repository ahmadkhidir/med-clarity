"""Transcription service package (FEAT-003, C-015, C-016)."""

from __future__ import annotations

from app.services.transcription.normalization import (
    NormalizedSegment,
    SegmentValidationError,
    has_usable_speech,
    normalize_segments,
)
from app.services.transcription.service import (
    TranscriptService,
    TranscriptServiceError,
    audio_is_retained,
)

__all__ = [
    "NormalizedSegment",
    "SegmentValidationError",
    "TranscriptService",
    "TranscriptServiceError",
    "audio_is_retained",
    "has_usable_speech",
    "normalize_segments",
]
