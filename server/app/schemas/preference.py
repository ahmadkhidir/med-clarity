"""Request/response schemas derived from C-002, C-003, and Preference.json."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.models.preference import Preference

PreferenceLanguage = Literal["en-NG", "pcm", "ha", "yo", "ig"]
PreferenceTextSize = Literal["default", "large", "xlarge"]


class PreferenceResponse(BaseModel):
    """Preference entity response shape (Preference.json, C-002, C-003)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    sessionKey: str = Field(max_length=128)
    language: PreferenceLanguage
    textSize: PreferenceTextSize
    highContrast: bool
    autoplay: bool
    reduceMotion: bool
    updatedAt: datetime


class GetPreferencesResponse(BaseModel):
    """Response body for GET /preferences (C-002)."""

    model_config = ConfigDict(extra="forbid")

    preference: PreferenceResponse | None


class SavePreferencesRequest(BaseModel):
    """Request body for PUT /preferences/current (C-003, FEAT-012).

    The server assigns id, sessionKey, and updatedAt; clients send only the
    editable values. Strict types reject coercible substitutes (e.g. a string
    or integer for a boolean) with the contract 422 envelope.
    """

    model_config = ConfigDict(extra="forbid")

    language: PreferenceLanguage
    textSize: PreferenceTextSize
    highContrast: StrictBool
    autoplay: StrictBool
    reduceMotion: StrictBool


def preference_response(preference: Preference) -> PreferenceResponse:
    """Project an ORM Preference row onto the frozen contract entity shape."""
    return PreferenceResponse(
        id=preference.id,
        sessionKey=preference.session_key,
        language=cast(PreferenceLanguage, preference.language),
        textSize=cast(PreferenceTextSize, preference.text_size),
        highContrast=preference.high_contrast,
        autoplay=preference.autoplay,
        reduceMotion=preference.reduce_motion,
        updatedAt=preference.updated_at,
    )
