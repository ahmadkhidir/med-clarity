"""Recording upload, status, and audio streaming service (FEAT-002, C-012-C-014)."""

from __future__ import annotations

from app.services.recordings.content import (
    ACCEPTED_MIME_TYPES,
    MAX_AUDIO_BYTES,
    MAX_DURATION_SECONDS,
    ContentValidationResult,
    validate_audio_content,
)
from app.services.recordings.errors import RecordingServiceError
from app.services.recordings.multipart import UploadRecordingForm, parse_upload_request
from app.services.recordings.service import RecordingService, StoredAudio

__all__ = [
    "ACCEPTED_MIME_TYPES",
    "MAX_AUDIO_BYTES",
    "MAX_DURATION_SECONDS",
    "ContentValidationResult",
    "RecordingService",
    "RecordingServiceError",
    "StoredAudio",
    "UploadRecordingForm",
    "parse_upload_request",
    "validate_audio_content",
]
