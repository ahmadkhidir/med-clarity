"""SQLAlchemy models for all 17 entities in `docs/MedClarity/schema.md`."""

from __future__ import annotations

from app.models.audit import AuditEvent
from app.models.consultation import AccessLink, ConsentRecord, Consultation
from app.models.conversation import Message, MessageCitation
from app.models.explanation import (
    Explanation,
    ExplanationCitation,
    ExplanationJob,
    ExplanationStatement,
)
from app.models.extraction import ExtractionJob, VisitExtractionJob
from app.models.medicine import MedicineCheck, MedicineReference
from app.models.preference import Preference
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary
from app.models.transcription import TranscriptionJob
from app.services.follow_up.models import FollowUpRequest

__all__ = [
    "AccessLink",
    "AuditEvent",
    "ConsentRecord",
    "Consultation",
    "Explanation",
    "ExplanationCitation",
    "ExplanationJob",
    "ExplanationStatement",
    "ExtractionJob",
    "FollowUpRequest",
    "MedicineCheck",
    "MedicineReference",
    "Message",
    "MessageCitation",
    "Preference",
    "Recording",
    "SummaryItem",
    "SummarySource",
    "TranscriptSegment",
    "TranscriptionJob",
    "VisitExtractionJob",
    "VisitSummary",
]
