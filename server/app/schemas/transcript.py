"""Request/response schemas derived from C-015 and TranscriptSegment.json."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, cast

from pydantic import BaseModel, ConfigDict, Field

from app.models.recording import TranscriptSegment

Speaker = Literal["clinician", "patient", "unclear"]
Seconds = Annotated[float, Field(ge=0.0, le=600.0, allow_inf_nan=False)]
Confidence = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]


class TranscriptSegmentResponse(BaseModel):
    """One TranscriptSegment entity row (TranscriptSegment.json, C-015)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    consultationId: str
    recordingId: str
    speaker: Speaker
    startSeconds: Seconds
    endSeconds: Seconds
    text: str = Field(max_length=4000)
    confidence: Confidence
    unclear: bool
    createdAt: datetime


class GetTranscriptResponse(BaseModel):
    """Response body for `GET /consultations/{consultationId}/transcript` (C-015)."""

    model_config = ConfigDict(extra="forbid")

    segments: list[TranscriptSegmentResponse]


def transcript_segment_response(segment: TranscriptSegment) -> TranscriptSegmentResponse:
    """Project an ORM TranscriptSegment row onto the frozen contract entity shape."""
    return TranscriptSegmentResponse(
        id=segment.id,
        consultationId=segment.consultation_id,
        recordingId=segment.recording_id,
        speaker=cast(Speaker, segment.speaker),
        startSeconds=segment.start_seconds,
        endSeconds=segment.end_seconds,
        text=segment.text,
        confidence=segment.confidence,
        unclear=segment.unclear,
        createdAt=segment.created_at,
    )
