"""Transcript routes implementing C-015 and C-016 (FEAT-003)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.core.auth import get_clock, get_db_session, require_consultation_access
from app.core.errors import error_response, request_correlation_id
from app.jobs.clock import Clock
from app.schemas.consent import ConsultationResponse, consultation_response
from app.schemas.errors import ErrorDetail, ErrorResponse
from app.schemas.transcript import (
    GetTranscriptResponse,
    transcript_segment_response,
)
from app.services.consent.access import AccessContext
from app.services.transcription import TranscriptService, TranscriptServiceError

router = APIRouter(tags=["transcript"])


def _transcript_conflict(request: Request, *, retryable: bool) -> JSONResponse:
    """Build a C-015 409 envelope with the explicit transport retryable hint."""
    detail = ErrorDetail(
        code="conflict",
        message="The transcript is not available.",
        correlationId=request_correlation_id(request),
        retryable=retryable,
    )
    payload = ErrorResponse(error=detail).model_dump(exclude_none=True)
    return JSONResponse(status_code=409, content=payload)


@router.get(
    "/consultations/{consultationId}/transcript",
    operation_id="getTranscript",
    summary="Read the speaker-labelled transcript.",
    response_model=GetTranscriptResponse,
)
def get_transcript(
    request: Request,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> Response:
    """Return ordered TranscriptSegment rows or the settled 409 outcome (C-015)."""
    service = TranscriptService(session=session, clock=clock)
    try:
        segments = service.get_transcript(access)
    except TranscriptServiceError as exc:
        if exc.status_code == 409:
            return _transcript_conflict(request, retryable=bool(exc.retryable))
        raise HTTPException(status_code=exc.status_code) from exc
    payload = GetTranscriptResponse(
        segments=[transcript_segment_response(segment) for segment in segments]
    )
    return JSONResponse(status_code=200, content=payload.model_dump(mode="json"))


@router.post(
    "/consultations/{consultationId}/transcription/retry",
    operation_id="retryTranscription",
    summary="Retry transcription for a failed recording.",
    status_code=202,
    response_model=ConsultationResponse,
)
def retry_transcription(
    request: Request,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> Response:
    """Re-queue transcription only for a retained-audio provider failure (C-016)."""
    service = TranscriptService(session=session, clock=clock)
    try:
        consultation = service.retry_transcription(access)
    except TranscriptServiceError as exc:
        if exc.status_code == 409:
            return error_response(409, request_correlation_id(request))
        raise HTTPException(status_code=exc.status_code) from exc
    payload = consultation_response(consultation)
    return JSONResponse(status_code=202, content=payload.model_dump(mode="json"))
