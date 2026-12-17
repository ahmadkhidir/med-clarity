"""Medicine-check routes implementing C-024, C-025, C-026, and C-027."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.adapters.object_store import ObjectStore
from app.adapters.prescription_photo import (
    PrescriptionPhotoAdapter,
    PrescriptionPhotoConfigurationError,
    build_prescription_photo_adapter,
)
from app.core.auth import (
    get_app_settings,
    get_clock,
    get_db_session,
    get_object_store,
    require_consultation_access,
)
from app.core.errors import error_response, request_correlation_id
from app.jobs.clock import Clock
from app.schemas.medicine_check import (
    CheckPrescriptionPhotoResponse,
    ConfirmMedicineCheckRequest,
    CreateManualMedicineCheckRequest,
    ListMedicineChecksResponse,
    MedicineCheckResponse,
    check_prescription_photo_response,
    list_medicine_checks_response,
    medicine_check_response,
)
from app.services.consent.access import AccessContext
from app.services.prescription_photo import (
    PrescriptionPhotoService,
    PrescriptionPhotoServiceError,
    parse_photo_request,
)

router = APIRouter(tags=["medicine-checks"])


def get_prescription_photo_adapter(request: Request) -> PrescriptionPhotoAdapter | None:
    """Return the injected or configured pinned photo-reading adapter."""
    existing = getattr(request.app.state, "prescription_photo_adapter", None)
    if existing is not None:
        return cast(PrescriptionPhotoAdapter, existing)
    settings = get_app_settings(request)
    try:
        return build_prescription_photo_adapter(settings)
    except PrescriptionPhotoConfigurationError:
        return None


def _service_error(request: Request, exc: PrescriptionPhotoServiceError) -> JSONResponse:
    """Map a status-only medicine-check failure to the frozen ErrorResponse envelope."""
    return error_response(
        exc.status_code,
        request_correlation_id(request),
        message=exc.message,
        retryable=True if exc.retryable else None,
    )


@router.get(
    "/consultations/{consultationId}/medicine-checks",
    operation_id="listMedicineChecks",
    summary="List the consultation's medicine checks.",
    response_model=ListMedicineChecksResponse,
)
def list_medicine_checks(
    request: Request,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> Response:
    """Return stored medicine checks ordered by uploadedAt ascending (C-024)."""
    service = PrescriptionPhotoService(session=session, clock=clock)
    try:
        checks = service.list_checks(access)
    except PrescriptionPhotoServiceError as exc:
        return _service_error(request, exc)
    payload = list_medicine_checks_response(checks)
    return JSONResponse(status_code=200, content=payload.model_dump(mode="json"))


@router.post(
    "/consultations/{consultationId}/medicine-checks/photo",
    operation_id="checkPrescriptionPhoto",
    summary="Read medicine fields from a prescription or pack photo.",
    response_model=CheckPrescriptionPhotoResponse,
)
async def check_prescription_photo(
    request: Request,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    object_store: Annotated[ObjectStore | None, Depends(get_object_store)],
    photo_adapter: Annotated[
        PrescriptionPhotoAdapter | None, Depends(get_prescription_photo_adapter)
    ],
) -> Response:
    """Validate the photo upload, then read and compare its printed medicines (C-025)."""
    try:
        upload = await parse_photo_request(request)
        service = PrescriptionPhotoService(
            session=session,
            clock=clock,
            object_store=object_store,
            photo_adapter=photo_adapter,
        )
        checks = service.check_photo(access, upload)
    except PrescriptionPhotoServiceError as exc:
        return _service_error(request, exc)
    payload = check_prescription_photo_response(checks)
    return JSONResponse(status_code=201, content=payload.model_dump(mode="json"))


@router.post(
    "/consultations/{consultationId}/medicine-checks/manual",
    operation_id="createManualMedicineCheck",
    summary="Create a medicine check from manual entry.",
    response_model=MedicineCheckResponse,
)
def create_manual_medicine_check(
    request: Request,
    body: CreateManualMedicineCheckRequest,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> Response:
    """Store typed medicine fields the user confirmed belong here (C-026)."""
    service = PrescriptionPhotoService(session=session, clock=clock)
    try:
        check = service.create_manual(
            access,
            medicine_name=body.medicineName,
            strength=body.strength,
            printed_dose=body.printedDose,
            belongs_to_consultation=body.belongsToConsultation,
        )
    except PrescriptionPhotoServiceError as exc:
        return _service_error(request, exc)
    payload = medicine_check_response(check)
    return JSONResponse(status_code=201, content=payload.model_dump(mode="json"))


@router.post(
    "/consultations/{consultationId}/medicine-checks/{medicineCheckId}/confirm",
    operation_id="confirmMedicineCheck",
    summary="Confirm a medicine check's fields for the consultation.",
    response_model=MedicineCheckResponse,
)
def confirm_medicine_check(
    request: Request,
    medicineCheckId: str,
    body: ConfirmMedicineCheckRequest,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> Response:
    """Confirm the chosen medicine fields for this consultation (C-027)."""
    service = PrescriptionPhotoService(session=session, clock=clock)
    try:
        check = service.confirm(
            access,
            medicineCheckId,
            medicine_name=body.medicineName,
            strength=body.strength,
            printed_dose=body.printedDose,
            belongs_to_consultation=body.belongsToConsultation,
        )
    except PrescriptionPhotoServiceError as exc:
        return _service_error(request, exc)
    payload = medicine_check_response(check)
    return JSONResponse(status_code=200, content=payload.model_dump(mode="json"))
