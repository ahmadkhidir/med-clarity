"""Request/response schemas derived from C-004 and C-008-C-011 and entity contracts."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, StrictBool

from app.models.consultation import ConsentRecord, Consultation

ConsultationStatus = Literal[
    "consent_pending",
    "recording",
    "processing",
    "ready",
    "failed",
    "deleted",
]
ConsentMethod = Literal["screen", "spoken", "mixed"]
ClinicianConsentMethod = Literal["screen", "spoken"]


class ConsultationResponse(BaseModel):
    """`Consultation` entity response shape (Consultation.json, C-004)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    status: ConsultationStatus
    createdAt: datetime
    updatedAt: datetime
    followUpDate: date | None
    retentionExpiresAt: datetime


class ConsentRecordResponse(BaseModel):
    """`ConsentRecord` entity response shape (ConsentRecord.json, C-008-C-011)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    consultationId: str
    patientConsented: bool
    clinicianConsented: bool
    patientConsentedAt: datetime | None
    clinicianConsentedAt: datetime | None
    consentMethod: ConsentMethod
    declinedAt: datetime | None
    revokedAt: datetime | None
    createdAt: datetime


class StartConsultationResponse(BaseModel):
    """Response body for `POST /consultations/start` (C-004)."""

    model_config = ConfigDict(extra="forbid")

    consultation: ConsultationResponse
    accessToken: str


class GetConsentResponse(BaseModel):
    """Response body for `GET /consultations/{consultationId}/consent` (C-008)."""

    model_config = ConfigDict(extra="forbid")

    consent: ConsentRecordResponse | None


class CaptureClinicianConsentRequest(BaseModel):
    """Request body for `POST /consultations/{consultationId}/consent/clinician` (C-010)."""

    model_config = ConfigDict(extra="forbid")

    approved: StrictBool
    method: ClinicianConsentMethod


def consultation_response(consultation: Consultation) -> ConsultationResponse:
    """Project an ORM Consultation row onto the frozen contract entity shape."""
    return ConsultationResponse(
        id=consultation.id,
        status=cast(ConsultationStatus, consultation.status),
        createdAt=consultation.created_at,
        updatedAt=consultation.updated_at,
        followUpDate=consultation.follow_up_date,
        retentionExpiresAt=consultation.retention_expires_at,
    )


def consent_record_response(record: ConsentRecord) -> ConsentRecordResponse:
    """Project an ORM ConsentRecord row onto the frozen contract entity shape."""
    return ConsentRecordResponse(
        id=record.id,
        consultationId=record.consultation_id,
        patientConsented=record.patient_consented,
        clinicianConsented=record.clinician_consented,
        patientConsentedAt=record.patient_consented_at,
        clinicianConsentedAt=record.clinician_consented_at,
        consentMethod=cast(ConsentMethod, record.consent_method),
        declinedAt=record.declined_at,
        revokedAt=record.revoked_at,
        createdAt=record.created_at,
    )
