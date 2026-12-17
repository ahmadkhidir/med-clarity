"""Request/response schemas derived from C-024 to C-027 and MedicineCheck.json (FEAT-010)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.medicine import MedicineCheck

MedicineCheckStatus = Literal["pending", "confirmed", "mismatch", "unverified"]


class MedicineCheckResponse(BaseModel):
    """`MedicineCheck` entity response shape; `photoObjectKey` is never exposed (C-024)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    consultationId: str
    belongsToConsultation: bool
    photoObjectKey: str | None = Field(max_length=256)
    medicineName: str = Field(max_length=200)
    strength: str = Field(max_length=100)
    printedDose: str = Field(max_length=200)
    confidence: float | None = Field(ge=0.0, le=1.0)
    status: MedicineCheckStatus
    medicineReferenceId: str | None
    uploadedAt: datetime
    expiresAt: datetime | None
    confirmedAt: datetime | None


class MedicineCheckFieldsRequest(BaseModel):
    """Chosen medicine fields shared by manual entry (C-026) and confirmation (C-027)."""

    model_config = ConfigDict(extra="forbid")

    medicineName: str = Field(min_length=1, max_length=200)
    strength: str = Field(min_length=1, max_length=100)
    printedDose: str = Field(min_length=1, max_length=200)
    belongsToConsultation: bool

    @field_validator("medicineName", "strength", "printedDose", mode="before")
    @classmethod
    def _strip_nonempty(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                raise ValueError("medicine field must not be empty")
            return stripped
        return value


class CreateManualMedicineCheckRequest(MedicineCheckFieldsRequest):
    """Request body for `POST /consultations/{consultationId}/medicine-checks/manual` (C-026)."""


class ConfirmMedicineCheckRequest(MedicineCheckFieldsRequest):
    """Request body for the confirm route (C-027)."""


class ListMedicineChecksResponse(BaseModel):
    """Response body for `GET /consultations/{consultationId}/medicine-checks` (C-024)."""

    model_config = ConfigDict(extra="forbid")

    checks: list[MedicineCheckResponse]


class CheckPrescriptionPhotoResponse(BaseModel):
    """Response body for the photo check route (C-025)."""

    model_config = ConfigDict(extra="forbid")

    checks: list[MedicineCheckResponse]


def medicine_check_response(check: MedicineCheck) -> MedicineCheckResponse:
    """Project an ORM MedicineCheck row onto the frozen shape, hiding the photo key (C-024)."""
    return MedicineCheckResponse(
        id=check.id,
        consultationId=check.consultation_id,
        belongsToConsultation=check.belongs_to_consultation,
        photoObjectKey=None,
        medicineName=check.medicine_name,
        strength=check.strength,
        printedDose=check.printed_dose,
        confidence=check.confidence,
        status=cast(MedicineCheckStatus, check.status),
        medicineReferenceId=check.medicine_reference_id,
        uploadedAt=check.uploaded_at,
        expiresAt=check.expires_at,
        confirmedAt=check.confirmed_at,
    )


def list_medicine_checks_response(
    checks: list[MedicineCheck],
) -> ListMedicineChecksResponse:
    """Build the full C-024 response body from stored medicine checks."""
    return ListMedicineChecksResponse(
        checks=[medicine_check_response(check) for check in checks]
    )


def check_prescription_photo_response(
    checks: list[MedicineCheck],
) -> CheckPrescriptionPhotoResponse:
    """Build the full C-025 response body from the checks created for one photo."""
    return CheckPrescriptionPhotoResponse(
        checks=[medicine_check_response(check) for check in checks]
    )
