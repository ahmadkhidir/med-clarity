"""Transcript segment output validation and clarity policy (FEAT-003, C-015).

Provider segments are treated as untrusted structured output: every field is validated against
the TranscriptSegment bounds before anything is normalized or stored. Text is never corrected,
filled in, or dropped: raw words are preserved, or an empty string stands in when no words were
recognized. Confidence strictly below 0.70 or speaker overlap marks a segment unclear; overlap
also sets the stored speaker to `unclear` regardless of confidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Speaker = Literal["clinician", "patient", "unclear"]
MAX_SEGMENT_SECONDS = 600.0
MAX_SEGMENT_TEXT_LENGTH = 4000
UNCLEAR_CONFIDENCE_THRESHOLD = 0.70


class SegmentValidationError(ValueError):
    """Raised when provider output violates the TranscriptSegment bounds or shape."""


class RecognizedSegmentValidator(BaseModel):
    """Structured-output schema for one raw provider segment."""

    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)

    speaker: Speaker
    start_seconds: float = Field(ge=0.0, le=MAX_SEGMENT_SECONDS, allow_inf_nan=False)
    end_seconds: float = Field(ge=0.0, le=MAX_SEGMENT_SECONDS, allow_inf_nan=False)
    text: str = Field(max_length=MAX_SEGMENT_TEXT_LENGTH)
    confidence: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    overlap: bool = False

    @model_validator(mode="after")
    def _end_not_before_start(self) -> RecognizedSegmentValidator:
        if self.end_seconds < self.start_seconds:
            raise ValueError("segment endSeconds must not precede startSeconds")
        return self


@dataclass(frozen=True)
class NormalizedSegment:
    """Validated segment ready for atomic persistence as a TranscriptSegment row."""

    speaker: Speaker
    start_seconds: float
    end_seconds: float
    text: str
    confidence: float
    unclear: bool


def normalize_segments(raw_segments: object) -> list[NormalizedSegment]:
    """Validate raw provider segments and apply the settled unclear/overlap policy."""
    if not isinstance(raw_segments, tuple | list):
        raise SegmentValidationError("transcript segments must be a sequence")

    normalized: list[NormalizedSegment] = []
    for raw in raw_segments:
        try:
            validated = RecognizedSegmentValidator.model_validate(raw)
        except Exception as exc:
            raise SegmentValidationError("provider segment failed contract validation") from exc
        speaker: Speaker = "unclear" if validated.overlap else validated.speaker
        unclear = (
            validated.overlap
            or speaker == "unclear"
            or validated.confidence < UNCLEAR_CONFIDENCE_THRESHOLD
        )
        normalized.append(
            NormalizedSegment(
                speaker=speaker,
                start_seconds=float(validated.start_seconds),
                end_seconds=float(validated.end_seconds),
                text=validated.text,
                confidence=float(validated.confidence),
                unclear=unclear,
            )
        )
    normalized.sort(key=lambda segment: segment.start_seconds)
    return normalized


def has_usable_speech(segments: list[NormalizedSegment]) -> bool:
    """Return False when no segment contains any recognized words."""
    return any(segment.text.strip() for segment in segments)
