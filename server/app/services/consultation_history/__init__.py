"""Consultation history service package for FEAT-011 (C-005)."""

from __future__ import annotations

from app.services.consultation_history.service import (
    ConsultationHistoryRow,
    ConsultationHistoryService,
)

__all__ = ["ConsultationHistoryRow", "ConsultationHistoryService"]
