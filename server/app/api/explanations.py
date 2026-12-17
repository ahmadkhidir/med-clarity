"""Grounded explanation routes implementing C-018, C-019, and C-020 (FEAT-005, FEAT-007)."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.adapters.language_model import (
    LanguageModelAdapter,
    LanguageModelConfigurationError,
    build_language_model_adapter,
)
from app.core.auth import (
    get_app_settings,
    get_clock,
    get_db_session,
    require_consultation_access,
)
from app.core.config import Settings
from app.core.errors import error_response, request_correlation_id
from app.jobs.clock import Clock
from app.schemas.consent import ConsultationResponse, consultation_response
from app.schemas.explanation import (
    ExplanationLanguage,
    GetExplanationResponse,
    TranslateExplanationRequest,
    TranslateExplanationResponse,
    get_explanation_response,
)
from app.services.consent.access import AccessContext
from app.services.explanation.service import ExplanationService, ExplanationServiceError
from app.services.translation.service import TranslationService, TranslationServiceError

router = APIRouter(tags=["explanation"])


def get_translation_language_model(request: Request) -> LanguageModelAdapter | None:
    """Return the injected or configured pinned language-model adapter for translation."""
    existing = getattr(request.app.state, "language_model", None)
    if existing is not None:
        return cast(LanguageModelAdapter, existing)
    settings = get_app_settings(request)
    try:
        return build_language_model_adapter(settings)
    except LanguageModelConfigurationError:
        return None


def _translation_error(request: Request, exc: TranslationServiceError) -> JSONResponse:
    """Map a status-only translation failure to the frozen ErrorResponse envelope."""
    return error_response(
        exc.status_code,
        request_correlation_id(request),
        message=exc.message,
        retryable=True if exc.retryable else None,
    )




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
    "/consultations/{consultationId}/explanation/translations",
    operation_id="translateExplanation",
    summary="Request an explanation in a target language.",
    response_model=TranslateExplanationResponse,
)
def translate_explanation(
    request: Request,
    body: TranslateExplanationRequest,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    language_model: Annotated[
        LanguageModelAdapter | None, Depends(get_translation_language_model)
    ],
) -> Response:
    """Create or return the explanation version in the target language (C-019)."""
    service = TranslationService(
        session=session,
        clock=clock,
        settings=settings,
        language_model=language_model,
    )
    try:
        view = service.translate_explanation(access, body.language)
    except TranslationServiceError as exc:
        return _translation_error(request, exc)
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
