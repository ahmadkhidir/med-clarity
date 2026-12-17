"""Grounded explanation routes: C-018, C-019, C-020, and C-021 (FEAT-005, FEAT-007, FEAT-008)."""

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
from app.adapters.speech_synthesis import (
    SpeechSynthesisAdapter,
    SpeechSynthesisConfigurationError,
    build_speech_synthesis_adapter,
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
    ExplanationAudioRequest,
    ExplanationLanguage,
    GetExplanationResponse,
    TranslateExplanationRequest,
    TranslateExplanationResponse,
    get_explanation_response,
)
from app.services.consent.access import AccessContext
from app.services.explanation.service import ExplanationService, ExplanationServiceError
from app.services.speech_synthesis.service import (
    ExplanationAudioPart,
    SpeechSynthesisService,
    SpeechSynthesisServiceError,
)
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


def get_speech_synthesis_adapter(request: Request) -> SpeechSynthesisAdapter | None:
    """Return the injected or configured pinned speech-synthesis adapter for C-021."""
    for attribute in (
        "speech_synthesis",
        "speech_synthesis_adapter",
        "text_to_speech",
        "tts",
    ):
        existing = getattr(request.app.state, attribute, None)
        if existing is not None:
            return cast(SpeechSynthesisAdapter, existing)
    settings = get_app_settings(request)
    try:
        return build_speech_synthesis_adapter(settings)
    except SpeechSynthesisConfigurationError:
        return None


def get_speech_synthesis_cache(request: Request) -> dict[str, ExplanationAudioPart]:
    """Return the process cache of already generated explanation audio parts (C-021)."""
    existing = getattr(request.app.state, "speech_synthesis_cache", None)
    if isinstance(existing, dict):
        return cast(dict[str, ExplanationAudioPart], existing)
    cache: dict[str, ExplanationAudioPart] = {}
    request.app.state.speech_synthesis_cache = cache
    return cache


def _audio_error(request: Request, exc: SpeechSynthesisServiceError) -> JSONResponse:
    """Map a status-only speech-synthesis failure to the frozen ErrorResponse envelope."""
    return error_response(
        exc.status_code,
        request_correlation_id(request),
        code=exc.code,
        message=exc.message,
        retryable=True if exc.retryable else None,
    )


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


@router.post(
    "/consultations/{consultationId}/explanation/audio",
    operation_id="getExplanationAudio",
    summary="Generate or fetch spoken explanation audio.",
)
def get_explanation_audio(
    request: Request,
    body: ExplanationAudioRequest,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    speech_synthesis: Annotated[
        SpeechSynthesisAdapter | None, Depends(get_speech_synthesis_adapter)
    ],
    cache: Annotated[
        dict[str, ExplanationAudioPart], Depends(get_speech_synthesis_cache)
    ],
) -> Response:
    """Return one spoken part of the ready Explanation as audio/mpeg (C-021)."""
    service = SpeechSynthesisService(
        session=session,
        clock=clock,
        speech_synthesis=speech_synthesis,
        cache=cache,
    )
    try:
        audio = service.get_explanation_audio(access, body.language, body.part)
    except SpeechSynthesisServiceError as exc:
        return _audio_error(request, exc)
    return Response(
        content=audio.audio,
        media_type="audio/mpeg",
        headers={
            "X-Audio-Duration-Seconds": f"{audio.duration_seconds:.3f}",
            "X-Audio-Part-Index": str(audio.part_index),
            "X-Audio-Part-Count": str(audio.part_count),
        },
    )
