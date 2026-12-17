"""Request/response schemas derived from C-018 and the Explanation schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field

from app.models.explanation import (
    Explanation,
    ExplanationCitation,
    ExplanationStatement,
)
from app.services.explanation.service import (
    ExplanationStatementWithCitations,
    ExplanationView,
)

ExplanationLanguage = Literal["en-NG", "pcm", "ha", "yo", "ig"]
ExplanationStatus = Literal["pending", "ready", "failed"]
ExplanationSection = Literal[
    "condition",
    "tests",
    "medicines",
    "follow_up",
    "warning_signs",
]
ExplanationReferenceField = Literal["uses", "warnings", "dose"]


class ExplanationResponse(BaseModel):
    """`Explanation` entity response shape (Explanation.json, C-018)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    consultationId: str
    language: ExplanationLanguage
    status: ExplanationStatus
    createdAt: datetime
    updatedAt: datetime


class ExplanationCitationResponse(BaseModel):
    """`ExplanationCitation` entity response shape (ExplanationCitation.json, C-018)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    statementId: str
    segmentId: str | None
    medicineReferenceId: str | None
    referenceField: ExplanationReferenceField | None
    quote: str = Field(max_length=2000)
    quoteTranslation: str | None = Field(default=None, max_length=2000)
    quoteLanguage: ExplanationLanguage | None
    createdAt: datetime
    quoteStartSeconds: float | None = Field(default=None, ge=0, le=600)


class ExplanationStatementResponse(BaseModel):
    """`ExplanationStatement` response with citations (C-018)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    explanationId: str
    section: ExplanationSection
    text: str = Field(max_length=4000)
    position: int = Field(ge=0)
    createdAt: datetime
    citations: list[ExplanationCitationResponse] = Field(min_length=1)


class GetExplanationResponse(BaseModel):
    """Response body for `GET /consultations/{consultationId}/explanation` (C-018)."""

    model_config = ConfigDict(extra="forbid")

    explanation: ExplanationResponse
    statements: list[ExplanationStatementResponse]


class TranslateExplanationRequest(BaseModel):
    """Request body for the explanation translations route (C-019, FEAT-007)."""

    model_config = ConfigDict(extra="forbid")

    language: str = Field(min_length=1, max_length=16)


# The C-019 success body has exactly the C-018 explanation/statement shape (FEAT-007).
TranslateExplanationResponse = GetExplanationResponse


class ExplanationAudioRequest(BaseModel):
    """Request body for spoken explanation audio (C-021, FEAT-008).

    ``language`` stays a plain string so languages without a voice (pcm, yo, ig) reach the
    service and return the contract's ``audio_unavailable`` 422 instead of a generic shape
    validation error. ``part`` is the transport-only zero-based part index.
    """

    model_config = ConfigDict(extra="forbid")

    language: str = Field(min_length=1, max_length=16)
    part: int = Field(default=0, ge=0)


def explanation_response(explanation: Explanation) -> ExplanationResponse:
    """Project an ORM Explanation row onto the frozen contract entity shape."""
    return ExplanationResponse(
        id=explanation.id,
        consultationId=explanation.consultation_id,
        language=cast(ExplanationLanguage, explanation.language),
        status=cast(ExplanationStatus, explanation.status),
        createdAt=explanation.created_at,
        updatedAt=explanation.updated_at,
    )


def explanation_citation_response(
    citation: ExplanationCitation,
) -> ExplanationCitationResponse:
    """Project an ORM ExplanationCitation row onto the frozen contract entity shape."""
    return ExplanationCitationResponse(
        id=citation.id,
        statementId=citation.statement_id,
        segmentId=citation.segment_id,
        medicineReferenceId=citation.medicine_reference_id,
        referenceField=cast(ExplanationReferenceField | None, citation.reference_field),
        quote=citation.quote,
        quoteTranslation=citation.quote_translation,
        quoteLanguage=cast(ExplanationLanguage | None, citation.quote_language),
        createdAt=citation.created_at,
        quoteStartSeconds=citation.quote_start_seconds,
    )


def explanation_statement_response(
    statement_with_citations: ExplanationStatementWithCitations,
) -> ExplanationStatementResponse:
    """Project an ORM ExplanationStatement with citations onto the C-018 shape."""
    statement: ExplanationStatement = statement_with_citations.statement
    return ExplanationStatementResponse(
        id=statement.id,
        explanationId=statement.explanation_id,
        section=cast(ExplanationSection, statement.section),
        text=statement.text,
        position=statement.position,
        createdAt=statement.created_at,
        citations=[
            explanation_citation_response(citation)
            for citation in statement_with_citations.citations
        ],
    )


def get_explanation_response(view: ExplanationView) -> GetExplanationResponse:
    """Build the full C-018 response from the explanation service view."""
    return GetExplanationResponse(
        explanation=explanation_response(view.explanation),
        statements=[
            explanation_statement_response(statement) for statement in view.statements
        ],
    )
