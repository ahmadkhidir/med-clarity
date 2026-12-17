"""Consultation routes implementing C-004 (`POST /consultations/start`), C-005
(`GET /consultations`), C-006 (`GET /consultations/{consultationId}`), and C-007
(delete consultation content)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.object_store import ObjectStore, ObjectStoreConfigurationError
from app.core.auth import (
    get_app_settings,
    get_clock,
    get_db_session,
    get_object_store,
    get_session_factory,
    require_consultation_access,
    require_session_key,
)
from app.core.config import Settings
from app.jobs.clock import Clock
from app.jobs.deletion import delete_consultation_content
from app.models.consultation import Consultation
from app.schemas.consent import (
    ConsultationResponse,
    StartConsultationResponse,
    consultation_response,
)
from app.schemas.consultation import (
    ListConsultationsResponse,
    consultation_list_item_response,
)
from app.services.consent import AccessContext, ConsentService, ConsentServiceError
from app.services.consultation_history import ConsultationHistoryService

router = APIRouter(tags=["consultations"])


@router.get(
    "/consultations",
    operation_id="listConsultations",
    summary="List saved consultations for the current session.",
    response_model=ListConsultationsResponse,
)
def list_consultations(
    session_key: Annotated[str, Depends(require_session_key)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> ListConsultationsResponse:
    """Return the session's saved consultations, newest first, with medicine names (C-005)."""
    service = ConsultationHistoryService(session=session, settings=settings, clock=clock)
    rows = service.list_consultations(session_key)
    return ListConsultationsResponse(
        consultations=[
            consultation_list_item_response(row.consultation, row.medicines) for row in rows
        ]
    )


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


@router.delete(
    "/consultations/{consultationId}/content",
    operation_id="deleteConsultation",
    summary="Delete a consultation and its stored content.",
    response_model=ConsultationResponse,
)
def delete_consultation(
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    session_factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
    clock: Annotated[Clock, Depends(get_clock)],
    object_store: Annotated[ObjectStore | None, Depends(get_object_store)],
) -> ConsultationResponse:
    """Delete consultation content through the shared deletion path and append audit (C-007)."""
    consultation_id = access.consultation.id
    if access.consultation.status == "deleted":
        raise HTTPException(status_code=409)
    if object_store is None:
        raise ObjectStoreConfigurationError(
            "object store is required to delete consultation content"
        )
    # Release the request read transaction before the shared deletion path opens its own
    # short transactions around object-store cleanup.
    session.rollback()
    outcome = delete_consultation_content(
        session_factory=session_factory,
        object_store=object_store,
        consultation_id=consultation_id,
        now=clock.now(),
        actor_role="patient",
    )
    if not outcome.found:
        raise HTTPException(status_code=404)
    if outcome.already_deleted:
        raise HTTPException(status_code=409)
    session.expire_all()
    consultation = session.get(Consultation, consultation_id)
    if consultation is None:
        raise HTTPException(status_code=404)
    return consultation_response(consultation)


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
