"""Consultation routes implementing C-004 (`POST /consultations/start`)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import (
    get_app_settings,
    get_clock,
    get_db_session,
    require_session_key,
)
from app.core.config import Settings
from app.jobs.clock import Clock
from app.schemas.consent import StartConsultationResponse, consultation_response
from app.services.consent import ConsentService, ConsentServiceError

router = APIRouter(tags=["consultations"])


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
