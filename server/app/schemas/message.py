"""Request/response schemas derived from C-022, C-023, Message, and MessageCitation."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.conversation import Message, MessageCitation
from app.services.follow_up.service import (
    ConversationMessageWithCitations,
    ConversationView,
    FollowUpExchangeView,
)

MessageLanguage = Literal["en-NG", "pcm", "ha", "yo", "ig"]
MessageRole = Literal["patient", "agent"]
MessageKind = Literal["question", "answer", "refusal", "escalation", "emergency"]
MessageClassification = Literal["answerable", "unclear", "out_of_scope", "emergency"]
MessageReferenceField = Literal["uses", "warnings", "dose"]


class MessageResponse(BaseModel):
    """`Message` entity response shape (Message.json, C-022, C-023)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    consultationId: str
    role: MessageRole
    kind: MessageKind
    text: str = Field(max_length=4000)
    language: MessageLanguage
    classification: MessageClassification | None
    reason: str | None = Field(max_length=1000)
    nextStep: str | None = Field(max_length=1000)
    createdAt: datetime


class MessageCitationResponse(BaseModel):
    """`MessageCitation` entity response shape (MessageCitation.json, C-022, C-023)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    messageId: str
    segmentId: str | None
    medicineReferenceId: str | None
    referenceField: MessageReferenceField | None
    quote: str = Field(max_length=2000)
    quoteTranslation: str | None = Field(default=None, max_length=2000)
    quoteLanguage: MessageLanguage | None
    createdAt: datetime
    quoteStartSeconds: float | None = Field(default=None, ge=0, le=600)


class ConversationMessageResponse(MessageResponse):
    """One stored conversation message plus its ordered citations (C-022)."""

    citations: list[MessageCitationResponse]


class GetConversationResponse(BaseModel):
    """Response body for `GET /consultations/{consultationId}/conversation` (C-022)."""

    model_config = ConfigDict(extra="forbid")

    messages: list[ConversationMessageResponse]


class AskFollowUpRequest(BaseModel):
    """Request body for `POST /consultations/{consultationId}/messages` (C-023)."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=4000)
    language: MessageLanguage

    @field_validator("text", mode="before")
    @classmethod
    def _strip_nonempty_text(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                raise ValueError("question text must not be empty")
            return stripped
        return value


class AskFollowUpResponse(BaseModel):
    """Response body for `POST /consultations/{consultationId}/messages` (C-023)."""

    model_config = ConfigDict(extra="forbid")

    patientMessage: MessageResponse
    reply: MessageResponse
    citations: list[MessageCitationResponse]


def message_response(message: Message) -> MessageResponse:
    """Project an ORM Message row onto the frozen contract entity shape."""
    return MessageResponse(
        id=message.id,
        consultationId=message.consultation_id,
        role=cast(MessageRole, message.role),
        kind=cast(MessageKind, message.kind),
        text=message.text,
        language=cast(MessageLanguage, message.language),
        classification=cast(MessageClassification | None, message.classification),
        reason=message.reason,
        nextStep=message.next_step,
        createdAt=message.created_at,
    )


def message_citation_response(citation: MessageCitation) -> MessageCitationResponse:
    """Project an ORM MessageCitation row onto the frozen contract entity shape."""
    return MessageCitationResponse(
        id=citation.id,
        messageId=citation.message_id,
        segmentId=citation.segment_id,
        medicineReferenceId=citation.medicine_reference_id,
        referenceField=cast(MessageReferenceField | None, citation.reference_field),
        quote=citation.quote,
        quoteTranslation=citation.quote_translation,
        quoteLanguage=cast(MessageLanguage | None, citation.quote_language),
        createdAt=citation.created_at,
        quoteStartSeconds=citation.quote_start_seconds,
    )


def conversation_message_response(
    message_with_citations: ConversationMessageWithCitations,
) -> ConversationMessageResponse:
    """Project a Message with citations onto the C-022 embedded message shape."""
    message = message_with_citations.message
    return ConversationMessageResponse(
        **message_response(message).model_dump(),
        citations=[
            message_citation_response(citation)
            for citation in message_with_citations.citations
        ],
    )


def get_conversation_response(view: ConversationView) -> GetConversationResponse:
    """Build the full C-022 response body from the conversation service view."""
    return GetConversationResponse(
        messages=[
            conversation_message_response(message) for message in view.messages
        ]
    )


def ask_follow_up_response(view: FollowUpExchangeView) -> AskFollowUpResponse:
    """Build the full C-023 response body from the stored exchange view."""
    return AskFollowUpResponse(
        patientMessage=message_response(view.patient_message),
        reply=message_response(view.reply),
        citations=[
            message_citation_response(citation) for citation in view.citations
        ],
    )
