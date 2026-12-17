"""Prescription-photo and medicine-check service for C-024 to C-027 (FEAT-010, NFR-007, NFR-020).

The photo is read by the pinned provider outside any database transaction, validated against
the service output schema, then stored in the photo bucket with one pending MedicineCheck per
medicine found. Each entry is compared with the medicines named in the ready visit summary and
linked to a MedicineReference only when the reference uniquely confirms the name (brand or
generic); a medicine that differs from the visit is a mismatch, and one outside the reference
set is unverified. Unreadable, blurry, rejected, or handwritten photos persist nothing. Manual
entry and confirmation require the user to confirm the medicine belongs to this consultation;
confirmation resolves to confirmed only with a reference match. Logs carry pseudonymous
identifiers and fixed error codes only; no photo bytes or extracted fields enter logs.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.object_store import Bucket, ObjectStore, ObjectStoreConfigurationError
from app.adapters.prescription_photo import (
    PrescriptionPhotoAdapter,
    PrescriptionPhotoError,
)
from app.db.base import new_id
from app.jobs.clock import Clock
from app.models.consultation import ConsentRecord, Consultation
from app.models.medicine import MedicineCheck
from app.models.summary import SummaryItem, VisitSummary
from app.services.consent.access import AccessContext
from app.services.medicine_reference.service import (
    MedicineReferenceMatch,
    MedicineReferenceService,
    normalize_medicine_name,
)
from app.services.prescription_photo.errors import PrescriptionPhotoServiceError
from app.services.prescription_photo.multipart import PhotoUploadForm
from app.services.prescription_photo.schema import ReadMedicine, validate_read_medicines

logger = logging.getLogger("medclarity.prescription_photo")

PHOTO_RETENTION = timedelta(hours=24)  # NFR-037: photo deleted 24 hours after extraction

_UNREADABLE_MESSAGE = (
    "The photo could not be read. Please take a clearer photo of the printed pack "
    "or type the medicine details."
)
_BELONGS_MESSAGE = "Confirm that the medicine belongs to this consultation before saving it."
_SUMMARY_NOT_READY_MESSAGE = (
    "The visit summary is not ready yet, so the photo cannot be checked yet."
)
_ALREADY_CONFIRMED_MESSAGE = "This medicine check has already been confirmed."


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("prescription-photo timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


def build_photo_object_key(consultation_id: str) -> str:
    """Return the server-side object-store key for one uploaded prescription photo."""
    key = f"photos/{consultation_id}/{new_id()}"
    if len(key) > 256:
        raise ValueError("photo object key exceeds the schema limit")
    return key


class PrescriptionPhotoService:
    """List, read, create, and confirm medicine checks for one consultation (C-024 to C-027)."""

    def __init__(
        self,
        *,
        session: Session,
        clock: Clock,
        object_store: ObjectStore | None = None,
        photo_adapter: PrescriptionPhotoAdapter | None = None,
    ) -> None:
        self._session = session
        self._clock = clock
        self._object_store = object_store
        self._photo_adapter = photo_adapter

    def _now(self) -> datetime:
        return _utc(self._clock.now())

    def _live_consultation(self, consultation_id: str) -> Consultation:
        consultation = self._session.get(Consultation, consultation_id)
        if consultation is None:
            raise PrescriptionPhotoServiceError(404)
        if (
            consultation.status == "deleted"
            or _utc(consultation.retention_expires_at) <= self._now()
        ):
            raise PrescriptionPhotoServiceError(410)
        return consultation

    def _require_granted_consent(self, consultation_id: str) -> ConsentRecord:
        record = self._session.scalar(
            select(ConsentRecord).where(ConsentRecord.consultation_id == consultation_id)
        )
        if (
            record is None
            or not record.patient_consented
            or not record.clinician_consented
            or record.declined_at is not None
            or record.revoked_at is not None
        ):
            raise PrescriptionPhotoServiceError(403)
        return record

    def _ready_summary(self, consultation_id: str) -> VisitSummary:
        summary = self._session.scalar(
            select(VisitSummary).where(VisitSummary.consultation_id == consultation_id)
        )
        if summary is None or summary.status != "ready":
            raise PrescriptionPhotoServiceError(409, message=_SUMMARY_NOT_READY_MESSAGE)
        return summary

    def _visit_medicine_names(self, summary_id: str) -> list[str]:
        """Return the medicine names named in the visit, in summary order."""
        items = self._session.scalars(
            select(SummaryItem)
            .where(
                SummaryItem.summary_id == summary_id,
                SummaryItem.section == "medicines",
            )
            .order_by(SummaryItem.position.asc())
        )
        names: list[str] = []
        for item in items:
            candidate = (item.generic_name or item.text or "").strip()
            if candidate:
                names.append(candidate)
        return names

    def _matches_visit(
        self,
        medicine_name: str,
        visit_names: list[str],
        reference_match: MedicineReferenceMatch | None,
        references: MedicineReferenceService,
    ) -> bool:
        """Whether a read medicine is the medicine named in the visit.

        Names match directly when normalized equal, or through the reference set when the
        photo name (brand or generic) and a visit name resolve to the same reference record.
        """
        normalized = normalize_medicine_name(medicine_name)
        for visit_name in visit_names:
            if normalize_medicine_name(visit_name) == normalized:
                return True
            if reference_match is not None:
                visit_match = references.match_name(visit_name)
                if (
                    visit_match is not None
                    and visit_match.reference_id == reference_match.reference_id
                ):
                    return True
        return False

    def list_checks(self, access: AccessContext) -> list[MedicineCheck]:
        """Return the consultation's medicine checks ordered by uploadedAt (C-024, FEAT-010)."""
        consultation = self._live_consultation(access.consultation.id)
        checks = self._session.scalars(
            select(MedicineCheck)
            .where(MedicineCheck.consultation_id == consultation.id)
            .order_by(MedicineCheck.uploaded_at.asc(), MedicineCheck.id.asc())
        )
        return list(checks)

    def check_photo(self, access: AccessContext, upload: PhotoUploadForm) -> list[MedicineCheck]:
        """Read one photo and persist one pending check per medicine found (C-025, FEAT-010)."""
        consultation_id = access.consultation.id
        consultation = self._live_consultation(consultation_id)
        self._require_granted_consent(consultation.id)
        summary = self._ready_summary(consultation.id)
        visit_names = self._visit_medicine_names(summary.id)
        if self._photo_adapter is None:
            raise PrescriptionPhotoServiceError(502, retryable=True)
        adapter = self._photo_adapter

        # Release the read transaction before the provider call (server AGENTS rule).
        self._session.rollback()
        try:
            result = adapter.read_photo(
                upload.photo_bytes,
                mime_type=upload.mime_type,
                idempotency_key=f"prescription-photo:{consultation_id}:{new_id()}",
            )
        except PrescriptionPhotoError as exc:
            logger.warning(
                "prescription_photo_provider_failed",
                extra={"consultation_id": consultation_id, "error_code": exc.code},
            )
            raise PrescriptionPhotoServiceError(502, retryable=True) from None

        medicines = validate_read_medicines(result.medicines)
        if not medicines:
            raise PrescriptionPhotoServiceError(422, message=_UNREADABLE_MESSAGE)

        # Re-check gates after the provider call so withdrawn consent stores nothing.
        consultation = self._live_consultation(consultation_id)
        self._require_granted_consent(consultation.id)
        summary = self._ready_summary(consultation.id)
        visit_names = self._visit_medicine_names(summary.id)
        references = MedicineReferenceService(session=self._session)
        now = self._now()
        prepared = [self._photo_check_fields(m, visit_names, references) for m in medicines]

        if self._object_store is None:
            raise ObjectStoreConfigurationError("object store is required to store a photo")
        object_key = build_photo_object_key(consultation_id)
        self._session.rollback()
        self._object_store.put_bytes(
            Bucket.PHOTO, object_key, upload.photo_bytes, upload.mime_type
        )
        try:
            checks = [
                MedicineCheck(
                    id=new_id(),
                    consultation_id=consultation_id,
                    belongs_to_consultation=False,
                    photo_object_key=object_key,
                    medicine_name=fields.medicine_name,
                    strength=fields.strength,
                    printed_dose=fields.printed_dose,
                    confidence=fields.confidence,
                    status=fields.status,
                    medicine_reference_id=fields.reference_id,
                    uploaded_at=now + timedelta(microseconds=index),
                    expires_at=now + PHOTO_RETENTION,
                    confirmed_at=None,
                )
                for index, fields in enumerate(prepared)
            ]
            for check in checks:
                self._session.add(check)
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._delete_object_quietly(object_key)
            raise
        logger.info(
            "prescription_photo_read_completed",
            extra={
                "consultation_id": consultation_id,
                "medicine_count": len(checks),
                "mismatch_count": sum(1 for c in checks if c.status == "mismatch"),
                "unverified_count": sum(1 for c in checks if c.status == "unverified"),
            },
        )
        return checks

    def _photo_check_fields(
        self,
        medicine: ReadMedicine,
        visit_names: list[str],
        references: MedicineReferenceService,
    ) -> _PreparedCheck:
        """Attach the comparison outcome to one read medicine via its status fields."""
        reference_match = references.match_name(medicine.medicine_name)
        status = self._photo_status(
            medicine.medicine_name, visit_names, reference_match, references
        )
        return _PreparedCheck(
            medicine_name=medicine.medicine_name,
            strength=medicine.strength,
            printed_dose=medicine.printed_dose,
            confidence=medicine.confidence,
            status=status,
            reference_id=reference_match.reference_id if reference_match else None,
        )

    def _photo_status(
        self,
        medicine_name: str,
        visit_names: list[str],
        reference_match: MedicineReferenceMatch | None,
        references: MedicineReferenceService,
    ) -> str:
        """Resolve a photo entry's initial status: mismatch, then unverified, then pending."""
        if visit_names and not self._matches_visit(
            medicine_name, visit_names, reference_match, references
        ):
            return "mismatch"
        if reference_match is None:
            return "unverified"
        return "pending"

    def create_manual(
        self,
        access: AccessContext,
        *,
        medicine_name: str,
        strength: str,
        printed_dose: str,
        belongs_to_consultation: bool,
    ) -> MedicineCheck:
        """Create a medicine check from typed fields the user confirmed belong here (C-026)."""
        consultation = self._live_consultation(access.consultation.id)
        self._require_granted_consent(consultation.id)
        if not belongs_to_consultation:
            raise PrescriptionPhotoServiceError(422, message=_BELONGS_MESSAGE)
        references = MedicineReferenceService(session=self._session)
        reference_match = references.match_name(medicine_name)
        now = self._now()
        check = MedicineCheck(
            id=new_id(),
            consultation_id=consultation.id,
            belongs_to_consultation=True,
            photo_object_key=None,
            medicine_name=medicine_name,
            strength=strength,
            printed_dose=printed_dose,
            confidence=None,
            status="confirmed" if reference_match else "unverified",
            medicine_reference_id=reference_match.reference_id if reference_match else None,
            uploaded_at=now,
            expires_at=None,
            confirmed_at=now,
        )
        self._session.add(check)
        self._session.commit()
        logger.info(
            "medicine_check_manual_created",
            extra={"consultation_id": consultation.id, "check_status": check.status},
        )
        return check

    def confirm(
        self,
        access: AccessContext,
        medicine_check_id: str,
        *,
        medicine_name: str,
        strength: str,
        printed_dose: str,
        belongs_to_consultation: bool,
    ) -> MedicineCheck:
        """Confirm a check's chosen fields for this consultation (C-027, FEAT-010).

        Confirmation is blocked unless the user confirms the medicine belongs to this
        consultation. The chosen values (visit or photo after a mismatch) are re-matched
        against the reference set: confirmed with a match, unverified without one.
        """
        consultation = self._live_consultation(access.consultation.id)
        self._require_granted_consent(consultation.id)
        check = self._session.get(MedicineCheck, medicine_check_id)
        if check is None or check.consultation_id != consultation.id:
            raise PrescriptionPhotoServiceError(404)
        if not belongs_to_consultation:
            raise PrescriptionPhotoServiceError(422, message=_BELONGS_MESSAGE)
        if check.confirmed_at is not None:
            raise PrescriptionPhotoServiceError(409, message=_ALREADY_CONFIRMED_MESSAGE)
        references = MedicineReferenceService(session=self._session)
        reference_match = references.match_name(medicine_name)
        check.medicine_name = medicine_name
        check.strength = strength
        check.printed_dose = printed_dose
        check.belongs_to_consultation = True
        check.medicine_reference_id = reference_match.reference_id if reference_match else None
        check.status = "confirmed" if reference_match else "unverified"
        check.confirmed_at = self._now()
        self._session.commit()
        logger.info(
            "medicine_check_confirmed",
            extra={"consultation_id": consultation.id, "check_status": check.status},
        )
        return check

    def _delete_object_quietly(self, object_key: str) -> None:
        if self._object_store is None:
            return
        try:
            self._object_store.delete(Bucket.PHOTO, object_key)
        except Exception as exc:
            logger.warning(
                "prescription_photo_object_cleanup_failed",
                extra={"error_type": type(exc).__name__},
            )


class _PreparedCheck:
    """Validated photo fields plus the comparison outcome for one medicine (FEAT-010)."""

    def __init__(
        self,
        *,
        medicine_name: str,
        strength: str,
        printed_dose: str,
        confidence: float,
        status: str,
        reference_id: str | None,
    ) -> None:
        self.medicine_name = medicine_name
        self.strength = strength
        self.printed_dose = printed_dose
        self.confidence = confidence
        self.status = status
        self.reference_id = reference_id
