"""Grounded explanation routes implementing C-018 and C-020 (FEAT-005)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.core.auth import get_clock, get_db_session, require_consultation_access
from app.core.errors import error_response, request_correlation_id
from app.jobs.clock import Clock
from app.schemas.consent import ConsultationResponse, consultation_response
from app.schemas.explanation import (
    ExplanationLanguage,
    GetExplanationResponse,
    get_explanation_response,
)
from app.services.consent.access import AccessContext
from app.services.explanation.service import ExplanationService, ExplanationServiceError

router = APIRouter(tags=["explanation"])


def _explanation_conflict(
    request: Request, exc: ExplanationServiceError
) -> JSONResponse:
    """Build the C-018 409 envelope without returning statements or partial text."""
    return error_response(
        409,
        request_correlation_id(request),
        message=exc.message or "The explanation is unavailable.",
        retryable=exc.retryable,
    )


@router.get(
    "/consultations/{consultationId}/explanation",
    operation_id="getExplanation",
    summary="Read a grounded explanation with statements and citations.",
    response_model=GetExplanationResponse,
)
def get_explanation(
    request: Request,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    language: Annotated[ExplanationLanguage | None, Query()] = None,
) -> Response:
    """Return the ready Explanation and ordered statements with citations (C-018)."""
    service = ExplanationService(session=session, clock=clock)
    try:
        view = service.get_explanation(access, language or "en-NG")
    except ExplanationServiceError as exc:
        if exc.status_code == 409:
            return _explanation_conflict(request, exc)
        raise HTTPException(status_code=exc.status_code) from exc
    payload = get_explanation_response(view)
    return JSONResponse(status_code=200, content=payload.model_dump(mode="json"))


@router.post(
    "/consultations/{consultationId}/explanation/retry",
    operation_id="retryExplanation",
    summary="Retry explanation generation after a model failure.",
    status_code=202,
    response_model=ConsultationResponse,
)
def retry_explanation(
    request: Request,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> Response:
    """Re-queue a failed explanation and return the processing Consultation (C-020)."""
    service = ExplanationService(session=session, clock=clock)
    try:
        consultation = service.retry_explanation(access)
    except ExplanationServiceError as exc:
        raise HTTPException(status_code=exc.status_code) from exc
    payload = consultation_response(consultation)
    return JSONResponse(status_code=202, content=payload.model_dump(mode="json"))
