"""Consent routes implementing C-008, C-009, C-010, and C-011."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.adapters.object_store import ObjectStore
from app.core.auth import (
    get_app_settings,
    get_clock,
    get_db_session,
    get_object_store,
    require_consultation_access,
)
from app.core.config import Settings
from app.jobs.clock import Clock
from app.schemas.consent import (
    CaptureClinicianConsentRequest,
    ConsentRecordResponse,
    GetConsentResponse,
    consent_record_response,
)
from app.services.consent import AccessContext, ConsentService, ConsentServiceError

router = APIRouter(tags=["consent"])


def _http_exception(exc: ConsentServiceError) -> HTTPException:
    return HTTPException(status_code=exc.status_code)


@router.get(
    "/consultations/{consultationId}/consent",
    operation_id="getConsent",
    summary="Read the consultation's consent record.",
    response_model=GetConsentResponse,
)
def get_consent(
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> GetConsentResponse:
    """Return the ConsentRecord or null before any consent action (C-008)."""
    service = ConsentService(session=session, settings=settings, clock=clock)
    try:
        record = service.get_consent(access)
    except ConsentServiceError as exc:
        raise _http_exception(exc) from exc
    return GetConsentResponse(
        consent=consent_record_response(record) if record is not None else None
    )


@router.post(
    "/consultations/{consultationId}/consent/patient",
    operation_id="capturePatientConsent",
    summary="Record the patient's consent for recording.",
    response_model=ConsentRecordResponse,
)
def capture_patient_consent(
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> ConsentRecordResponse:
    """Create the ConsentRecord when the patient confirms on screen (C-009)."""
    service = ConsentService(session=session, settings=settings, clock=clock)
    try:
        record = service.capture_patient_consent(access)
    except ConsentServiceError as exc:
        raise _http_exception(exc) from exc
    return consent_record_response(record)


@router.post(
    "/consultations/{consultationId}/consent/clinician",
    operation_id="captureClinicianConsent",
    summary="Record the clinician's approval or decline.",
    response_model=ConsentRecordResponse,
)
def capture_clinician_consent(
    body: CaptureClinicianConsentRequest,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> ConsentRecordResponse:
    """Record clinician approval/decline and append consent_captured audit (C-010)."""
    service = ConsentService(session=session, settings=settings, clock=clock)
    try:
        record = service.capture_clinician_consent(
            access, approved=body.approved, method=body.method
        )
    except ConsentServiceError as exc:
        raise _http_exception(exc) from exc
    return consent_record_response(record)


@router.post(
    "/consultations/{consultationId}/consent/revoke",
    operation_id="revokeConsent",
    summary="Revoke consent and end access to the consultation.",
    response_model=ConsentRecordResponse,
)
def revoke_consent(
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
    object_store: Annotated[ObjectStore | None, Depends(get_object_store)],
) -> ConsentRecordResponse:
    """Revoke consent, delete recorded content, and close the link (C-011)."""
    service = ConsentService(
        session=session,
        settings=settings,
        clock=clock,
        object_store=object_store,
    )
    try:
        record = service.revoke_consent(access)
    except ConsentServiceError as exc:
        raise _http_exception(exc) from exc
    return consent_record_response(record)
