"""Preference routes implementing C-002 and C-003 (FEAT-012)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import get_clock, get_db_session, require_session_key
from app.jobs.clock import Clock
from app.schemas.preference import (
    GetPreferencesResponse,
    PreferenceResponse,
    SavePreferencesRequest,
    preference_response,
)
from app.services.preferences import PreferenceService

router = APIRouter(tags=["preferences"])


@router.get(
    "/preferences",
    operation_id="readPreferences",
    summary="Read the current browser session's preferences.",
    response_model=GetPreferencesResponse,
)
def read_preferences(
    session_key: Annotated[str, Depends(require_session_key)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> GetPreferencesResponse:
    """Return the saved Preference for this session, or null on first visit (C-002)."""
    service = PreferenceService(session=session, clock=clock)
    preference = service.get_preference(session_key)
    return GetPreferencesResponse(
        preference=preference_response(preference) if preference is not None else None
    )


@router.put(
    "/preferences/current",
    operation_id="savePreferences",
    summary="Save the current browser session's preferences.",
    response_model=PreferenceResponse,
)
def save_preferences(
    body: SavePreferencesRequest,
    session_key: Annotated[str, Depends(require_session_key)],
    session: Annotated[Session, Depends(get_db_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> PreferenceResponse:
    """Upsert the single Preference row for this session (C-003, FEAT-012)."""
    service = PreferenceService(session=session, clock=clock)
    preference = service.save_preference(
        session_key,
        language=body.language,
        text_size=body.textSize,
        high_contrast=body.highContrast,
        autoplay=body.autoplay,
        reduce_motion=body.reduceMotion,
    )
    return preference_response(preference)