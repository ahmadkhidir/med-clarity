"""Versioned structured-output schema for grounded follow-up answers (FEAT-006, FEAT-009)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

FOLLOW_UP_SCHEMA_VERSION = "follow-up-answer-v1"

Classification = Literal["answerable", "unclear", "out_of_scope", "emergency"]
ReferenceField = Literal["uses", "warnings", "dose"]
RefusalCategory = Literal[
    "diagnosis", "medication_change", "treatment_advice", "unrelated", "abusive"
]
EscalationCategory = Literal["unclear_recording", "not_in_visit", "dose_not_stated"]


class DraftCitation(BaseModel):
    """One proposed reply citation emitted by the model."""

    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)

    segmentId: str | None = Field(default=None, min_length=1, max_length=128)
    medicineReferenceId: str | None = Field(default=None, min_length=1, max_length=128)
    referenceField: ReferenceField | None = None
    quote: str = Field(min_length=1, max_length=2000)
    quoteTranslation: str | None = Field(default=None, min_length=1, max_length=2000)

    @model_validator(mode="before")
    @classmethod
    def _accept_citation_aliases(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        payload: dict[str, object] = {str(key): value for key, value in data.items()}
        for snake, camel in (
            ("segment_id", "segmentId"),
            ("medicine_reference_id", "medicineReferenceId"),
            ("reference_field", "referenceField"),
            ("quote_translation", "quoteTranslation"),
        ):
            if camel not in payload and snake in payload:
                payload[camel] = payload.pop(snake)
        return payload

    @model_validator(mode="after")
    def _exactly_one_source(self) -> DraftCitation:
        if (self.segmentId is None) == (self.medicineReferenceId is None):
            raise ValueError("a citation must reference exactly one segment or medicine reference")
        if self.referenceField is not None and self.medicineReferenceId is None:
            raise ValueError("referenceField is only valid with a medicine reference")
        if self.medicineReferenceId is not None and self.referenceField is None:
            raise ValueError("medicine reference citations require referenceField")
        return self


class FollowUpOutput(BaseModel):
    """Versioned top-level model output for one follow-up question."""

    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)

    schemaVersion: str = Field(default=FOLLOW_UP_SCHEMA_VERSION, min_length=1, max_length=64)
    classification: Classification
    text: str = Field(default="", max_length=4000)
    refusalCategory: RefusalCategory | None = None
    escalationCategory: EscalationCategory | None = None
    visitInstructionUnclear: bool = False
    citations: list[DraftCitation] = Field(default_factory=list)

    @field_validator("schemaVersion")
    @classmethod
    def _version_is_current(cls, value: str) -> str:
        if value != FOLLOW_UP_SCHEMA_VERSION:
            raise ValueError("unsupported follow-up schema version")
        return value

    @model_validator(mode="before")
    @classmethod
    def _accept_prompt_aliases(cls, data: object) -> object:
        """Accept common model field aliases while keeping the canonical schema strict."""
        if not isinstance(data, dict):
            return data
        payload: dict[str, object] = {str(key): value for key, value in data.items()}
        for snake, camel in (
            ("schema_version", "schemaVersion"),
            ("refusal_category", "refusalCategory"),
            ("escalation_category", "escalationCategory"),
            ("visit_instruction_unclear", "visitInstructionUnclear"),
            ("answer_text", "text"),
        ):
            if camel not in payload and snake in payload:
                payload[camel] = payload.pop(snake)
        if "text" not in payload:
            for alias in ("answerText", "answer"):
                if alias in payload:
                    payload["text"] = payload.pop(alias)
                    break
        if "refusalCategory" not in payload and "refusalReason" in payload:
            payload["refusalCategory"] = payload.pop("refusalReason")
        if "escalationCategory" not in payload and "escalationReason" in payload:
            payload["escalationCategory"] = payload.pop("escalationReason")
        if "classification" not in payload and "kind" in payload:
            kind_map = {
                "answer": "answerable",
                "refusal": "out_of_scope",
                "escalation": "unclear",
                "emergency": "emergency",
            }
            kind_value = str(payload.get("kind"))
            if kind_value in kind_map:
                payload["classification"] = kind_map[kind_value]
        classification = payload.get("classification")
        if classification in ("answer", "refusal", "escalation"):
            payload["classification"] = {
                "answer": "answerable",
                "refusal": "out_of_scope",
                "escalation": "unclear",
            }[str(classification)]
        return payload


def follow_up_response_schema() -> dict[str, object]:
    """Return the JSON schema supplied to the pinned language-model provider."""
    return FollowUpOutput.model_json_schema()
