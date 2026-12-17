"""Top-level API router registration."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.consent import router as consent_router
from app.api.consultations import router as consultations_router
from app.api.explanations import router as explanations_router
from app.api.health import router as health_router
from app.api.medicine_checks import router as medicine_checks_router
from app.api.messages import router as messages_router
from app.api.preferences import router as preferences_router
from app.api.recordings import router as recordings_router
from app.api.summaries import router as summaries_router
from app.api.transcripts import router as transcripts_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(consultations_router)
api_router.include_router(consent_router)
api_router.include_router(recordings_router)
api_router.include_router(transcripts_router)
api_router.include_router(summaries_router)
api_router.include_router(explanations_router)
api_router.include_router(messages_router)
api_router.include_router(medicine_checks_router)
api_router.include_router(preferences_router)
