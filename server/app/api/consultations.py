"""Consultation routes implementing C-004 (`POST /consultations/start`) and C-006
(`GET /consultations/{consultationId}`)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import (
    get_app_settings,
    get_clock,
    get_db_session,
    require_consultation_access,
    require_session_key,
)
from app.core.config import Settings
from app.jobs.clock import Clock
from app.schemas.consent import (
    ConsultationResponse,
    StartConsultationResponse,
    consultation_response,
)
from app.services.consent import AccessContext, ConsentService, ConsentServiceError

router = APIRouter(tags=["consultations"])


@router.get(
    "/consultations/{consultationId}",
    operation_id="getConsultation",
    summary="Read one consultation's lifecycle state.",
    response_model=ConsultationResponse,
)
def get_consultation(
    access: Annotated[AccessContext, Depends(require_consultation_access)],
) -> ConsultationResponse:
    """Return the Consultation lifecycle record for signed-link or session access (C-006)."""
    if access.consultation.status == "deleted":
        raise HTTPException(status_code=410)
    return consultation_response(access.consultation)


@router.post(
    "/consultations/start",
    operation_id="startConsultation",
    summary="Start a new consultation and issue its signed access link.",
    status_code=201,
    response_model=StartConsultationResponse,
)
def start_consultation(
    session_key: Annotated[str, Depends(require_session_key)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> StartConsultationResponse:
    """Create a `consent_pending` Consultation and issue one signed access token (C-004)."""
    service = ConsentService(session=session, settings=settings, clock=clock)
    try:
        started = service.start_consultation(session_key)
    except ConsentServiceError as exc:
        raise HTTPException(status_code=exc.status_code) from exc
    return StartConsultationResponse(
        consultation=consultation_response(started.consultation),
        accessToken=started.access_token,
    )
