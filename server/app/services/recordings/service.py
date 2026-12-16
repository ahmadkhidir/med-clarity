"""Recording domain service for C-012, C-013, and C-014 (FEAT-002, NFR-020, NFR-021, NFR-035)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.adapters.object_store import (
    Bucket,
    ObjectStore,
    ObjectStoreConfigurationError,
    ObjectStoreError,
)
from app.db.base import new_id
from app.jobs.clock import Clock
from app.models.consultation import ConsentRecord, Consultation
from app.models.recording import Recording
from app.services.consent.access import AccessContext
from app.services.recordings.content import (
    MAX_AUDIO_BYTES,
    MAX_DURATION_SECONDS,
    RejectionReason,
    validate_audio_content,
)
from app.services.recordings.errors import RecordingServiceError
from app.services.recordings.multipart import UploadRecordingForm

logger = logging.getLogger("medclarity.recording")

AUDIO_RETENTION = timedelta(hours=24)  # NFR-035: audio purged 24 hours after transcript/upload
RECORDABLE_STATUSES = frozenset({"consent_pending", "recording"})
STREAMABLE_STATUSES = frozenset({"uploaded", "accepted", "transcribed"})
_MISSING_OBJECT_CODES = frozenset({"NoSuchKey", "404", "NotFound"})


@dataclass(frozen=True)
class StoredAudio:
    """Audio bytes loaded from the object store for one streamable Recording."""

    data: bytes
    mime_type: str


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("recording timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


def build_object_key(consultation_id: str, recording_id: str) -> str:
    """Return the server-side object-store key for one consultation recording."""
    key = f"audio/{consultation_id}/{recording_id}"
    if len(key) > 256:
        raise ValueError("recording object key exceeds the schema limit")
    return key


class RecordingService:
    """Gate, validate, store, and stream consultation recordings."""

    def __init__(
        self,
        *,
        session: Session,
        clock: Clock,
        object_store: ObjectStore | None = None,
    ) -> None:
        self._session = session
        self._clock = clock
        self._object_store = object_store

    def _now(self) -> datetime:
        return _utc(self._clock.now())

    def _load_gated_consultation(
        self, consultation_id: str
    ) -> tuple[Consultation, ConsentRecord]:
        """Enforce deleted, dual-consent, recordable-state, and one-recording gates."""
        consultation = self._session.get(Consultation, consultation_id)
        if consultation is None:
            raise RecordingServiceError(404)
        if consultation.status == "deleted":
            raise RecordingServiceError(410)
        consent = self._session.scalar(
            select(ConsentRecord).where(ConsentRecord.consultation_id == consultation_id)
        )
        if (
            consent is None
            or not consent.patient_consented
            or not consent.clinician_consented
            or consent.declined_at is not None
            or consent.revoked_at is not None
        ):
            raise RecordingServiceError(403)
        if consultation.status not in RECORDABLE_STATUSES:
            raise RecordingServiceError(409)
        existing_id = self._session.scalar(
            select(Recording.id).where(Recording.consultation_id == consultation_id)
        )
        if existing_id is not None:
            raise RecordingServiceError(409)
        return consultation, consent

    def upload_recording(
        self, access: AccessContext, upload: UploadRecordingForm
    ) -> Recording:
        """Validate content, store accepted audio, and persist the Recording (C-012)."""
        consultation_id = access.consultation.id
        now = self._now()
        self._load_gated_consultation(consultation_id)

        validation = validate_audio_content(
            upload.file_bytes,
            duration_seconds=upload.duration_seconds,
            mime_type=upload.mime_type,
        )
        recording_id = new_id()
        object_key = build_object_key(consultation_id, recording_id)
        rejection_reason = validation.rejection_reason

        if rejection_reason is None:
            if len(upload.file_bytes) > MAX_AUDIO_BYTES:
                raise RecordingServiceError(413)
            if self._object_store is None:
                raise ObjectStoreConfigurationError(
                    "object store is required to store a consultation recording"
                )
            # Release the read transaction before the object-store call (server AGENTS rule).
            self._session.rollback()
            self._object_store.put_bytes(
                Bucket.AUDIO, object_key, upload.file_bytes, upload.mime_type
            )
            try:
                recording = self._persist_recording(
                    consultation_id=consultation_id,
                    recording_id=recording_id,
                    object_key=object_key,
                    duration_seconds=validation.duration_seconds,
                    mime_type=upload.mime_type,
                    size_bytes=len(upload.file_bytes),
                    status="accepted",
                    rejection_reason=None,
                    now=now,
                )
            except Exception:
                self._delete_object_quietly(object_key, recording_id)
                raise
        else:
            recording = self._persist_recording(
                consultation_id=consultation_id,
                recording_id=recording_id,
                object_key=object_key,
                duration_seconds=validation.duration_seconds,
                mime_type=upload.mime_type,
                size_bytes=len(upload.file_bytes),
                status="rejected",
                rejection_reason=rejection_reason,
                now=now,
            )

        logger.info(
            "recording_upload_completed",
            extra={
                "consultation_id": consultation_id,
                "recording_id": recording.id,
                "recording_status": recording.status,
                "rejection_reason": recording.rejection_reason,
                "duration_seconds": recording.duration_seconds,
                "size_bytes": recording.size_bytes,
            },
        )
        return recording

    def _persist_recording(
        self,
        *,
        consultation_id: str,
        recording_id: str,
        object_key: str,
        duration_seconds: int,
        mime_type: str,
        size_bytes: int,
        status: str,
        rejection_reason: RejectionReason | None,
        now: datetime,
    ) -> Recording:
        """Re-check gates inside the write transaction and persist one Recording row."""
        if duration_seconds > MAX_DURATION_SECONDS:
            raise RecordingServiceError(422)
        consultation, _consent = self._load_gated_consultation(consultation_id)
        recording = Recording(
            id=recording_id,
            consultation_id=consultation_id,
            object_key=object_key,
            duration_seconds=duration_seconds,
            mime_type=mime_type,
            size_bytes=size_bytes,
            status=status,
            rejection_reason=rejection_reason,
            uploaded_at=now,
            expires_at=now + AUDIO_RETENTION,
        )
        if status == "accepted":
            consultation.status = "processing"
            consultation.updated_at = now
        try:
            self._session.add(recording)
            self._session.commit()
        except IntegrityError:
            self._session.rollback()
            raise RecordingServiceError(409) from None
        except RecordingServiceError:
            self._session.rollback()
            raise
        except Exception:
            self._session.rollback()
            raise
        return recording

    def _delete_object_quietly(self, object_key: str, recording_id: str) -> None:
        if self._object_store is None:
            return
        try:
            self._object_store.delete(Bucket.AUDIO, object_key)
        except Exception as exc:
            # Best-effort cleanup of a stored object that has no persisted Recording row.
            logger.warning(
                "recording_object_cleanup_failed",
                extra={"recording_id": recording_id, "error_type": type(exc).__name__},
            )

    def get_recording_status(self, access: AccessContext) -> Recording | None:
        """Return the consultation's Recording or None before upload (C-013)."""
        consultation = access.consultation
        if consultation.status == "deleted":
            raise RecordingServiceError(410)
        return self._session.scalar(
            select(Recording).where(Recording.consultation_id == consultation.id)
        )

    def get_audio(self, access: AccessContext) -> StoredAudio:
        """Load recording bytes for playback when the audio is still within its 24-hour window."""
        now = self._now()
        consultation = access.consultation
        if consultation.status == "deleted":
            raise RecordingServiceError(410)
        recording = self._session.scalar(
            select(Recording).where(Recording.consultation_id == consultation.id)
        )
        if recording is None:
            raise RecordingServiceError(404)
        if recording.status not in STREAMABLE_STATUSES:
            raise RecordingServiceError(410)
        if _utc(recording.expires_at) <= now:
            raise RecordingServiceError(410)
        object_key = recording.object_key
        mime_type = recording.mime_type
        # Release the read transaction before the object-store call (server AGENTS rule).
        self._session.rollback()
        if self._object_store is None:
            raise ObjectStoreConfigurationError(
                "object store is required to stream a consultation recording"
            )
        try:
            data = self._object_store.get_bytes(Bucket.AUDIO, object_key)
        except ObjectStoreError as exc:
            if exc.code in _MISSING_OBJECT_CODES:
                raise RecordingServiceError(410) from None
            raise
        return StoredAudio(data=data, mime_type=mime_type)
