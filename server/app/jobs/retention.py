"""Hourly retention and deletion job covering every database retention policy (NFR-023, 035-042).

Policies enforced here:
- Consultation audio: purged 24 hours after transcript (`Recording.expiresAt`, NFR-035).
- Prescription photo: purged 24 hours after extraction (`MedicineCheck.expiresAt`, NFR-037).
- Consultation content and access links: purged 14 days after recording
  (`Consultation.retentionExpiresAt`, NFR-036).
- Consent withdrawal: audio and transcript removed on the next hourly run (NFR-035, NFR-036).
- Consent records: removed 12 months after creation (NFR-038).
- Preferences: removed 30 days after last use (`Preference.updatedAt`, NFR-042).
- Audit events: removed 90 days after occurrence through the controlled append-only purge path
  (NFR-023). Operational log and external feedback retention (NFR-039, NFR-040) live outside the
  session store.

Each phase guards state transitions in a transaction and is naturally idempotent: retries see the
already-updated rows, object deletion is idempotent, and audit events are written only when state
changes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.sql import Select

from app.adapters.object_store import Bucket, ObjectStore
from app.db.audit_store import AuditStore, purge_expired_audit_events
from app.db.session import session_scope
from app.jobs.clock import Clock
from app.jobs.deletion import delete_consultation_content
from app.models.consultation import AccessLink, ConsentRecord, Consultation
from app.models.medicine import MedicineCheck
from app.models.preference import Preference
from app.models.recording import Recording

logger = logging.getLogger("medclarity.jobs.retention")

CONSENT_RETENTION_MONTHS = 12  # NFR-038
PREFERENCE_RETENTION = timedelta(days=30)  # NFR-042
AUDIT_RETENTION = timedelta(days=90)  # NFR-023


@dataclass
class RetentionRunResult:
    """Counts of rows and objects handled by one retention job run."""

    revoked_consent_consultations_deleted: int = 0
    consultations_deleted: int = 0
    audio_objects_deleted: int = 0
    recording_rows_marked_deleted: int = 0
    photo_objects_deleted: int = 0
    medicine_checks_cleared: int = 0
    access_links_purged: int = 0
    preferences_deleted: int = 0
    consents_deleted: int = 0
    audit_events_purged: int = 0


def _months_before(instant: datetime, months: int) -> datetime:
    """Subtract calendar months from a UTC instant, clamping the day to the month length."""
    month_index = instant.year * 12 + (instant.month - 1) - months
    year, zero_based_month = divmod(month_index, 12)
    month = zero_based_month + 1
    if month == 12:
        next_month = datetime(year + 1, 1, 1, tzinfo=UTC)
    else:
        next_month = datetime(year, month + 1, 1, tzinfo=UTC)
    days_in_month = (next_month - timedelta(days=1)).day
    day = min(instant.day, days_in_month)
    return instant.replace(year=year, month=month, day=day)


class RetentionJob:
    """Scheduled deletion job with an injectable clock and object store."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        object_store: ObjectStore,
        clock: Clock,
    ) -> None:
        self._session_factory = session_factory
        self._object_store = object_store
        self._clock = clock

    def __call__(self, idempotency_key: str) -> RetentionRunResult:
        return self.run(idempotency_key)

    def run(self, idempotency_key: str) -> RetentionRunResult:
        """Run every retention phase, skipping work already completed by an earlier attempt."""
        if not idempotency_key or not idempotency_key.strip():
            raise ValueError("an idempotency key is required for every job run")
        now = self._clock.now()
        if now.tzinfo is None:
            raise ValueError("job clock must return a timezone-aware datetime")
        now = now.astimezone(UTC)

        result = RetentionRunResult()

        # Consent withdrawal removes consultation audio and transcript on the next hourly run.
        revoked_ids = self._select_ids(
            select(Consultation.id)
            .join(ConsentRecord, ConsentRecord.consultation_id == Consultation.id)
            .where(
                ConsentRecord.revoked_at.is_not(None),
                ConsentRecord.revoked_at <= now,
                Consultation.status != "deleted",
            )
        )
        for consultation_id in revoked_ids:
            outcome = delete_consultation_content(
                session_factory=self._session_factory,
                object_store=self._object_store,
                consultation_id=consultation_id,
                now=now,
            )
            if outcome.found and not outcome.already_deleted:
                result.revoked_consent_consultations_deleted += 1
                result.audio_objects_deleted += outcome.audio_objects_deleted
                result.photo_objects_deleted += outcome.photo_objects_deleted

        expired_ids = self._select_ids(
            select(Consultation.id).where(
                Consultation.retention_expires_at <= now,
                Consultation.status != "deleted",
            )
        )
        for consultation_id in expired_ids:
            outcome = delete_consultation_content(
                session_factory=self._session_factory,
                object_store=self._object_store,
                consultation_id=consultation_id,
                now=now,
            )
            if outcome.found and not outcome.already_deleted:
                result.consultations_deleted += 1
                result.audio_objects_deleted += outcome.audio_objects_deleted
                result.photo_objects_deleted += outcome.photo_objects_deleted

        self._purge_expired_audio(now, result)
        self._purge_expired_photos(now, result)
        self._purge_expired_access_links(now, result)
        self._purge_expired_preferences(now, result)
        self._purge_expired_consents(now, result)
        self._purge_expired_audit_events(now, result)

        logger.info(
            "retention_job_completed",
            extra={
                "idempotency_key": idempotency_key,
                "revoked_consent_consultations_deleted": (
                    result.revoked_consent_consultations_deleted
                ),
                "consultations_purged": result.consultations_deleted,
                "recordings_purged": result.recording_rows_marked_deleted,
                "medicine_images_purged": result.medicine_checks_cleared,
                "links_purged": result.access_links_purged,
                "preferences_purged": result.preferences_deleted,
                "consents_purged": result.consents_deleted,
                "audit_events_purged": result.audit_events_purged,
            },
        )
        return result

    def _select_ids(self, statement: Select[str]) -> list[str]:
        with session_scope(self._session_factory) as session:
            return list(session.scalars(statement))

    def _purge_expired_audio(self, now: datetime, result: RetentionRunResult) -> None:
        with session_scope(self._session_factory) as session:
            due = [
                (recording.id, recording.consultation_id, recording.object_key)
                for recording in session.scalars(
                    select(Recording).where(
                        Recording.expires_at <= now,
                        Recording.status != "deleted",
                    )
                )
            ]
        if not due:
            return
        for _recording_id, _consultation_id, object_key in due:
            self._object_store.delete(Bucket.AUDIO, object_key)
            result.audio_objects_deleted += 1
        with session_scope(self._session_factory) as session:
            for recording_id, consultation_id, _object_key in due:
                recording = session.get(Recording, recording_id)
                if recording is None or recording.status == "deleted":
                    continue
                recording.status = "deleted"
                result.recording_rows_marked_deleted += 1
                AuditStore(session).append(
                    actor_role="system",
                    action="consultation_deleted",
                    target_type="consultation",
                    target_id=consultation_id,
                    consultation_id=consultation_id,
                    occurred_at=now,
                )

    def _purge_expired_photos(self, now: datetime, result: RetentionRunResult) -> None:
        with session_scope(self._session_factory) as session:
            due = [
                (check.id, check.consultation_id, check.photo_object_key)
                for check in session.scalars(
                    select(MedicineCheck).where(
                        MedicineCheck.expires_at.is_not(None),
                        MedicineCheck.expires_at <= now,
                        MedicineCheck.photo_object_key.is_not(None),
                    )
                )
            ]
        if not due:
            return
        for _check_id, _consultation_id, photo_key in due:
            if photo_key is None:
                continue
            self._object_store.delete(Bucket.PHOTO, photo_key)
            result.photo_objects_deleted += 1
        with session_scope(self._session_factory) as session:
            for check_id, consultation_id, _photo_key in due:
                check = session.get(MedicineCheck, check_id)
                if check is None or check.photo_object_key is None:
                    continue
                check.photo_object_key = None
                result.medicine_checks_cleared += 1
                AuditStore(session).append(
                    actor_role="system",
                    action="consultation_deleted",
                    target_type="photo",
                    target_id=check_id,
                    consultation_id=consultation_id,
                    occurred_at=now,
                )

    def _purge_expired_access_links(self, now: datetime, result: RetentionRunResult) -> None:
        with session_scope(self._session_factory) as session:
            deleted = session.execute(delete(AccessLink).where(AccessLink.expires_at <= now))
            result.access_links_purged += int(getattr(deleted, "rowcount", 0) or 0)

    def _purge_expired_preferences(self, now: datetime, result: RetentionRunResult) -> None:
        cutoff = now - PREFERENCE_RETENTION
        with session_scope(self._session_factory) as session:
            due_ids = list(
                session.scalars(select(Preference.id).where(Preference.updated_at <= cutoff))
            )
            for preference_id in due_ids:
                preference = session.get(Preference, preference_id)
                if preference is None:
                    continue
                session.delete(preference)
                result.preferences_deleted += 1
                AuditStore(session).append(
                    actor_role="system",
                    action="consultation_deleted",
                    target_type="preference",
                    target_id=preference_id,
                    occurred_at=now,
                )

    def _purge_expired_consents(self, now: datetime, result: RetentionRunResult) -> None:
        cutoff = _months_before(now, CONSENT_RETENTION_MONTHS)
        with session_scope(self._session_factory) as session:
            due = list(
                session.scalars(select(ConsentRecord).where(ConsentRecord.created_at <= cutoff))
            )
            for consent in due:
                consent_id = consent.id
                consultation_id = consent.consultation_id
                session.delete(consent)
                result.consents_deleted += 1
                AuditStore(session).append(
                    actor_role="system",
                    action="consultation_deleted",
                    target_type="consent",
                    target_id=consent_id,
                    consultation_id=consultation_id,
                    occurred_at=now,
                )

    def _purge_expired_audit_events(self, now: datetime, result: RetentionRunResult) -> None:
        cutoff = now - AUDIT_RETENTION
        with session_scope(self._session_factory) as session:
            result.audit_events_purged += purge_expired_audit_events(session, cutoff)
