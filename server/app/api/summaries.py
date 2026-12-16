"""Visit summary routes implementing C-017 and C-028 (FEAT-004)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.core.auth import get_clock, get_db_session, require_consultation_access
from app.core.errors import error_response, request_correlation_id
from app.jobs.clock import Clock
from app.schemas.consent import ConsultationResponse, consultation_response
from app.schemas.summary import GetVisitSummaryResponse, get_visit_summary_response
from app.services.consent.access import AccessContext
from app.services.extraction.service import SummaryService, SummaryServiceError

router = APIRouter(tags=["summary"])


def _summary_conflict(request: Request) -> JSONResponse:
    """Build the C-017/C-028 409 envelope without returning any summary items."""
    return error_response(
        409,
        request_correlation_id(request),
        message="The visit summary is not available.",
    )


@router.get(
    "/consultations/{consultationId}/summary",
    operation_id="getVisitSummary",
    summary="Read the five-section visit summary with sources.",
    response_model=GetVisitSummaryResponse,
)
def get_visit_summary(
    request: Request,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> Response:
    """Return the ready VisitSummary and ordered items with sources, or 409 (C-017)."""
    service = SummaryService(session=session, clock=clock)
    try:
        view = service.get_summary(access)
    except SummaryServiceError as exc:
        if exc.status_code == 409:
            return _summary_conflict(request)
        raise HTTPException(status_code=exc.status_code) from exc
    payload = get_visit_summary_response(view)
    return JSONResponse(status_code=200, content=payload.model_dump(mode="json"))


@router.post(
    "/consultations/{consultationId}/summary/retry",
    operation_id="retrySummary",
    summary="Retry visit summary extraction after a model failure.",
    status_code=202,
    response_model=ConsultationResponse,
)
def retry_summary(
    request: Request,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> Response:
    """Re-queue extraction for a failed summary and return processing Consultation (C-028)."""
    service = SummaryService(session=session, clock=clock)
    try:
        consultation = service.retry_summary(access)
    except SummaryServiceError as exc:
        if exc.status_code == 409:
            return _summary_conflict(request)
        raise HTTPException(status_code=exc.status_code) from exc
    payload = consultation_response(consultation)
    return JSONResponse(status_code=202, content=payload.model_dump(mode="json"))
