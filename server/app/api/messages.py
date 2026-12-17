"""Follow-up conversation and question routes implementing C-022 and C-023."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import APIRouter, Depends, Header, Request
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
from app.schemas.message import (
    AskFollowUpRequest,
    AskFollowUpResponse,
    GetConversationResponse,
    ask_follow_up_response,
    get_conversation_response,
)
from app.services.consent.access import AccessContext
from app.services.follow_up.service import FollowUpService, FollowUpServiceError

router = APIRouter(tags=["messages"])


def get_follow_up_language_model(request: Request) -> LanguageModelAdapter | None:
    """Return the injected or configured pinned language-model adapter for follow-up answers."""
    existing = getattr(request.app.state, "language_model", None)
    if existing is not None:
        return cast(LanguageModelAdapter, existing)
    settings = get_app_settings(request)
    try:
        return build_language_model_adapter(settings)
    except LanguageModelConfigurationError:
        return None


def _service_error(request: Request, exc: FollowUpServiceError) -> JSONResponse:
    """Map a status-only follow-up failure to the frozen ErrorResponse envelope."""
    response = error_response(
        exc.status_code,
        request_correlation_id(request),
        message=exc.message,
        retryable=True if exc.retryable else None,
    )
    if exc.retry_after is not None:
        response.headers["Retry-After"] = str(max(0, exc.retry_after))
    return response


@router.get(
    "/consultations/{consultationId}/conversation",
    operation_id="getConversation",
    summary="Read the consultation follow-up conversation.",
    response_model=GetConversationResponse,
)
def get_conversation(
    request: Request,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> Response:
    """Return stored messages with citations ordered oldest to newest (C-022)."""
    service = FollowUpService(session=session, clock=clock, settings=settings)
    try:
        view = service.get_conversation(access)
    except FollowUpServiceError as exc:
        return _service_error(request, exc)
    payload = get_conversation_response(view)
    return JSONResponse(status_code=200, content=payload.model_dump(mode="json"))


@router.post(
    "/consultations/{consultationId}/messages",
    operation_id="askFollowUp",
    summary="Ask a follow-up question about the visit.",
    response_model=AskFollowUpResponse,
)
def ask_follow_up(
    request: Request,
    body: AskFollowUpRequest,
    request_token: Annotated[str, Header(alias="X-Request-Token")],
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    language_model: Annotated[
        LanguageModelAdapter | None, Depends(get_follow_up_language_model)
    ],
) -> Response:
    """Store one grounded follow-up exchange and return it (C-023)."""
    service = FollowUpService(
        session=session,
        clock=clock,
        settings=settings,
        language_model=language_model,
    )
    try:
        exchange = service.ask_follow_up(
            access,
            text=body.text,
            language=body.language,
            request_token=request_token,
        )
    except FollowUpServiceError as exc:
        return _service_error(request, exc)
    payload = ask_follow_up_response(exchange)
    return JSONResponse(status_code=200, content=payload.model_dump(mode="json"))
