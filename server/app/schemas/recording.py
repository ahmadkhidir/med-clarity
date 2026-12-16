"""Request/response schemas derived from C-012, C-013, C-014 and Recording.json."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict

from app.models.recording import Recording

RecordingStatus = Literal["uploaded", "accepted", "rejected", "transcribed", "deleted"]
RecordingMimeType = Literal["audio/webm", "audio/mp4", "audio/mpeg", "audio/wav"]
RejectionReason = Literal[
    "microphone_denied",
    "no_speech",
    "too_long",
    "unsupported_format",
    "upload_failed",
]


class RecordingResponse(BaseModel):
    """Client-visible `Recording` fields; `objectKey` is never exposed (C-012, C-013)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    status: RecordingStatus
    durationSeconds: int
    mimeType: RecordingMimeType
    sizeBytes: int
    rejectionReason: RejectionReason | None
    uploadedAt: datetime
    expiresAt: datetime


class UploadRecordingResponse(BaseModel):
    """Response body for `POST /consultations/{consultationId}/recording` (C-012)."""

    model_config = ConfigDict(extra="forbid")

    recording: RecordingResponse


class GetRecordingStatusResponse(BaseModel):
    """Response body for `GET /consultations/{consultationId}/recording/status` (C-013)."""

    model_config = ConfigDict(extra="forbid")

    recording: RecordingResponse | None


def recording_response(recording: Recording) -> RecordingResponse:
    """Project an ORM Recording row onto the frozen client-visible contract shape."""
    return RecordingResponse(
        id=recording.id,
        status=cast(RecordingStatus, recording.status),
        durationSeconds=recording.duration_seconds,
        mimeType=cast(RecordingMimeType, recording.mime_type),
        sizeBytes=recording.size_bytes,
        rejectionReason=cast(RejectionReason | None, recording.rejection_reason),
        uploadedAt=recording.uploaded_at,
        expiresAt=recording.expires_at,
    )
