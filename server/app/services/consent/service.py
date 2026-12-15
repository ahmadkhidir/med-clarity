"""Consent and access domain service for FEAT-001 / contracts C-004, C-008-C-011."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.adapters.object_store import Bucket, ObjectStore, ObjectStoreConfigurationError
from app.core.config import Settings
from app.db.audit_store import AuditStore
from app.db.base import new_id
from app.jobs.clock import Clock
from app.models.consultation import AccessLink, ConsentRecord, Consultation
from app.models.conversation import Message
from app.models.explanation import Explanation
from app.models.medicine import MedicineCheck
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import VisitSummary
from app.services.consent.access import AccessContext
from app.services.consent.tokens import hash_access_token, issue_access_token

RETENTION_DAYS = 14  # NFR-021, NFR-036
LINK_ACCEPTED_METHODS = frozenset({"screen", "spoken"})


class ConsentServiceError(Exception):
    """Status-only domain failure translated to the shared HTTP error envelope."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"consent operation failed with status {status_code}")
        self.status_code = status_code


@dataclass(frozen=True)
class StartedConsultation:
    """C-004 result carrying the entity plus its one-time transport token."""

    consultation: Consultation
    access_token: str


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("consent timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


class ConsentService:
    """Capture dual consent, issue consultation links, and revoke consent with deletion."""

    def __init__(
        self,
        *,
        session: Session,
        settings: Settings,
        clock: Clock,
        object_store: ObjectStore | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._clock = clock
        self._object_store = object_store

    def _now(self) -> datetime:
        return _utc(self._clock.now())

    def start_consultation(self, session_key: str) -> StartedConsultation:
        """Create a `consent_pending` Consultation and issue one hashed `AccessLink` (C-004)."""
        now = self._now()
        consultation_id = new_id()
        retention_expires_at = now + timedelta(days=RETENTION_DAYS)
        consultation = Consultation(
            id=consultation_id,
            status="consent_pending",
            created_at=now,
            updated_at=now,
            follow_up_date=None,
            retention_expires_at=retention_expires_at,
        )
        access_token = issue_access_token(
            consultation_id=consultation_id,
            created_at=now,
            expires_at=retention_expires_at,
            session_key=session_key,
            settings=self._settings,
        )
        link = AccessLink(
            id=new_id(),
            consultation_id=consultation_id,
            token_hash=hash_access_token(access_token),
            expires_at=retention_expires_at,
            revoked_at=None,
            created_at=now,
        )
        try:
            # Flush the parent first: the models declare no ORM relationship ordering.
            self._session.add(consultation)
            self._session.flush()
            self._session.add(link)
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        return StartedConsultation(consultation=consultation, access_token=access_token)

    def get_consent(self, access: AccessContext) -> ConsentRecord | None:
        """Return the consultation's consent record or None before any action (C-008)."""
        consultation = access.consultation
        if consultation.status == "deleted":
            raise ConsentServiceError(410)
        return self._session.scalar(
            select(ConsentRecord).where(ConsentRecord.consultation_id == consultation.id)
        )

    def capture_patient_consent(self, access: AccessContext) -> ConsentRecord:
        """Create the consent record when the patient confirms on screen (C-009)."""
        consultation = access.consultation
        record = self._session.scalar(
            select(ConsentRecord).where(ConsentRecord.consultation_id == consultation.id)
        )
        if record is not None:
            self._reject_repeated_consent(consultation, record)
            raise ConsentServiceError(409)
        if consultation.status == "deleted":
            raise ConsentServiceError(410)
        if consultation.status != "consent_pending":
            raise ConsentServiceError(409)

        now = self._now()
        record = ConsentRecord(
            id=new_id(),
            consultation_id=consultation.id,
            patient_consented=True,
            clinician_consented=False,
            patient_consented_at=now,
            clinician_consented_at=None,
            consent_method="screen",
            declined_at=None,
            revoked_at=None,
            created_at=now,
        )
        try:
            self._session.add(record)
            self._session.commit()
        except IntegrityError:
            self._session.rollback()
            raise ConsentServiceError(409) from None
        except Exception:
            self._session.rollback()
            raise
        return record

    def capture_clinician_consent(
        self,
        access: AccessContext,
        *,
        approved: bool,
        method: str,
    ) -> ConsentRecord:
        """Record the clinician's approval or decline after patient consent (C-010)."""
        if method not in LINK_ACCEPTED_METHODS:
            raise ConsentServiceError(422)
        consultation = access.consultation
        record = self._session.scalar(
            select(ConsentRecord).where(ConsentRecord.consultation_id == consultation.id)
        )
        if record is None:
            raise ConsentServiceError(409)
        if consultation.status == "deleted":
            if record.revoked_at is not None:
                raise ConsentServiceError(409)
            raise ConsentServiceError(410)
        self._reject_repeated_consent(consultation, record)
        if consultation.status != "consent_pending":
            raise ConsentServiceError(409)
        if record.clinician_consented or record.clinician_consented_at is not None:
            raise ConsentServiceError(409)

        now = self._now()
        try:
            if approved:
                record.clinician_consented = True
                record.clinician_consented_at = now
                record.consent_method = "mixed" if method == "spoken" else "screen"
                AuditStore(self._session).append(
                    actor_role="clinician",
                    action="consent_captured",
                    target_type="consent",
                    target_id=record.id,
                    consultation_id=consultation.id,
                    occurred_at=now,
                )
            else:
                record.clinician_consented = False
                record.clinician_consented_at = None
                record.declined_at = now
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        return record

    def revoke_consent(self, access: AccessContext) -> ConsentRecord:
        """Revoke consent, delete recorded content, and close access (C-011)."""
        consultation_id = access.consultation.id
        now = self._now()

        consultation = self._session.get(Consultation, consultation_id)
        if consultation is None:
            raise ConsentServiceError(404)
        record = self._session.scalar(
            select(ConsentRecord).where(ConsentRecord.consultation_id == consultation_id)
        )
        if consultation.status == "deleted":
            raise ConsentServiceError(409)
        if record is None:
            raise ConsentServiceError(404)
        if record.revoked_at is not None:
            raise ConsentServiceError(409)

        audio_keys = sorted(
            set(
                self._session.scalars(
                    select(Recording.object_key).where(
                        Recording.consultation_id == consultation_id,
                        Recording.status != "deleted",
                    )
                )
            )
        )
        photo_keys = sorted(
            {
                key
                for key in self._session.scalars(
                    select(MedicineCheck.photo_object_key).where(
                        MedicineCheck.consultation_id == consultation_id,
                        MedicineCheck.photo_object_key.is_not(None),
                    )
                )
                if key is not None
            }
        )

        # Release the read transaction before any object-store call (txn rule in server AGENTS).
        self._session.rollback()

        if audio_keys or photo_keys:
            if self._object_store is None:
                raise ObjectStoreConfigurationError(
                    "object store is required to delete recorded consultation content"
                )
            for key in audio_keys:
                self._object_store.delete(Bucket.AUDIO, key)
            for key in photo_keys:
                self._object_store.delete(Bucket.PHOTO, key)

        try:
            consultation = self._session.get(Consultation, consultation_id)
            if consultation is None:
                raise ConsentServiceError(404)
            record = self._session.scalar(
                select(ConsentRecord).where(ConsentRecord.consultation_id == consultation_id)
            )
            if consultation.status == "deleted":
                raise ConsentServiceError(409)
            if record is None:
                raise ConsentServiceError(404)
            if record.revoked_at is not None:
                raise ConsentServiceError(409)

            record.revoked_at = now
            consultation.status = "deleted"
            consultation.updated_at = now
            consultation.follow_up_date = None

            links = list(
                self._session.scalars(
                    select(AccessLink).where(AccessLink.consultation_id == consultation_id)
                )
            )
            for link in links:
                if link.revoked_at is None:
                    link.revoked_at = now

            for model, criterion in (
                (Explanation, Explanation.consultation_id == consultation_id),
                (VisitSummary, VisitSummary.consultation_id == consultation_id),
                (Message, Message.consultation_id == consultation_id),
                (TranscriptSegment, TranscriptSegment.consultation_id == consultation_id),
                (MedicineCheck, MedicineCheck.consultation_id == consultation_id),
            ):
                self._session.execute(delete(model).where(criterion))
            self._session.execute(
                update(Recording)
                .where(
                    Recording.consultation_id == consultation_id,
                    Recording.status != "deleted",
                )
                .values(status="deleted")
            )
            AuditStore(self._session).append(
                actor_role="patient",
                action="consent_revoked",
                target_type="consent",
                target_id=record.id,
                consultation_id=consultation_id,
                occurred_at=now,
            )
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise
        return record

    @staticmethod
    def _reject_repeated_consent(consultation: Consultation, record: ConsentRecord) -> None:
        if record.revoked_at is not None:
            raise ConsentServiceError(409)
        if record.declined_at is not None:
            raise ConsentServiceError(409)
        if consultation.status == "deleted":
            raise ConsentServiceError(410)
        if consultation.status != "consent_pending":
            raise ConsentServiceError(409)
