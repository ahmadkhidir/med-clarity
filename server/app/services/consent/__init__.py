"""Consent and access service package (FEAT-001, NFR-015, NFR-021, NFR-023)."""

from __future__ import annotations

from app.services.consent.access import AccessContext, AccessError, resolve_consultation_access
from app.services.consent.service import (
    ConsentService,
    ConsentServiceError,
    StartedConsultation,
)

__all__ = [
    "AccessContext",
    "AccessError",
    "ConsentService",
    "ConsentServiceError",
    "StartedConsultation",
    "resolve_consultation_access",
]
