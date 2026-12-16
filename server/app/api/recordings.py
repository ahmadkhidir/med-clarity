"""Recording routes implementing C-012, C-013, and C-014."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.adapters.object_store import ObjectStore
from app.core.auth import (
    get_clock,
    get_db_session,
    get_object_store,
    require_consultation_access,
)
from app.core.errors import error_response, request_correlation_id
from app.jobs.clock import Clock
from app.schemas.recording import (
    GetRecordingStatusResponse,
    UploadRecordingResponse,
    recording_response,
)
from app.services.consent.access import AccessContext
from app.services.recordings import (
    RecordingService,
    RecordingServiceError,
    parse_upload_request,
)
from app.services.recordings.range import UnsatisfiableRangeError, parse_range_header

router = APIRouter(tags=["recording"])


def _http_exception(exc: RecordingServiceError) -> HTTPException:
    return HTTPException(status_code=exc.status_code)


@router.post(
    "/consultations/{consultationId}/recording",
    operation_id="uploadRecording",
    summary="Upload a consultation audio recording.",
    status_code=201,
    response_model=UploadRecordingResponse,
)
async def upload_recording(
    request: Request,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    object_store: Annotated[ObjectStore | None, Depends(get_object_store)],
) -> UploadRecordingResponse:
    """Validate transport and content, then create the Recording (C-012)."""
    try:
        upload = await parse_upload_request(request)
        service = RecordingService(
            session=session, clock=clock, object_store=object_store
        )
        recording = service.upload_recording(access, upload)
    except RecordingServiceError as exc:
        raise _http_exception(exc) from exc
    return UploadRecordingResponse(recording=recording_response(recording))


@router.get(
    "/consultations/{consultationId}/recording/status",
    operation_id="getRecordingStatus",
    summary="Read the consultation recording status.",
    response_model=GetRecordingStatusResponse,
)
def get_recording_status(
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> GetRecordingStatusResponse:
    """Return client-visible Recording fields or null before upload (C-013)."""
    service = RecordingService(session=session, clock=clock)
    try:
        recording = service.get_recording_status(access)
    except RecordingServiceError as exc:
        raise _http_exception(exc) from exc
    return GetRecordingStatusResponse(
        recording=recording_response(recording) if recording is not None else None
    )


@router.get(
    "/consultations/{consultationId}/recording/audio",
    operation_id="getRecordingAudio",
    summary="Stream the consultation recording for playback.",
)
def get_recording_audio(
    request: Request,
    access: Annotated[AccessContext, Depends(require_consultation_access)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    object_store: Annotated[ObjectStore | None, Depends(get_object_store)],
) -> Response:
    """Stream stored audio with byte-range support until expiresAt (C-014)."""
    service = RecordingService(session=session, clock=clock, object_store=object_store)
    try:
        audio = service.get_audio(access)
    except RecordingServiceError as exc:
        raise _http_exception(exc) from exc

    total_bytes = len(audio.data)
    try:
        byte_range = parse_range_header(request.headers.get("range"), total_bytes)
    except UnsatisfiableRangeError:
        response = error_response(416, request_correlation_id(request))
        response.headers["Content-Range"] = f"bytes */{total_bytes}"
        return response

    if byte_range is None:
        return Response(
            content=audio.data,
            status_code=200,
            media_type=audio.mime_type,
            headers={
                "Accept-Ranges": "bytes",
                "Content-Length": str(total_bytes),
            },
        )

    chunk = audio.data[byte_range.start : byte_range.end + 1]
    return Response(
        content=chunk,
        status_code=206,
        media_type=audio.mime_type,
        headers={
            "Accept-Ranges": "bytes",
            "Content-Range": f"bytes {byte_range.start}-{byte_range.end}/{total_bytes}",
            "Content-Length": str(len(chunk)),
        },
    )
