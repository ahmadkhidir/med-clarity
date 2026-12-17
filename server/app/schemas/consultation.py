"""Response schemas derived from C-005 and the Consultation/SummaryItem entities."""

from __future__ import annotations

from datetime import date, datetime
from typing import cast

from pydantic import BaseModel, ConfigDict

from app.models.consultation import Consultation
from app.schemas.consent import ConsultationStatus


class ConsultationListItemResponse(BaseModel):
    """One History row for `GET /consultations` (Consultation.json, C-005, FEAT-011)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    status: ConsultationStatus
    createdAt: datetime
    followUpDate: date | None
    retentionExpiresAt: datetime
    medicines: list[str]


class ListConsultationsResponse(BaseModel):
    """Response body for `GET /consultations` (C-005)."""

    model_config = ConfigDict(extra="forbid")

    consultations: list[ConsultationListItemResponse]


def consultation_list_item_response(
    consultation: Consultation,
    medicines: list[str],
) -> ConsultationListItemResponse:
    """Project one Consultation plus its medicine names onto the C-005 row shape."""
    return ConsultationListItemResponse(
        id=consultation.id,
        status=cast(ConsultationStatus, consultation.status),
        createdAt=consultation.created_at,
        followUpDate=consultation.follow_up_date,
        retentionExpiresAt=consultation.retention_expires_at,
        medicines=list(medicines),
    )
