"""Versioned structured-output schema for explanation translation (FEAT-007, NFR-028)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TRANSLATION_SCHEMA_VERSION = "explanation-translation-v1"

Section = Literal["condition", "tests", "medicines", "follow_up", "warning_signs"]
ReferenceField = Literal["uses", "warnings", "dose"]


class DraftTranslatedCitation(BaseModel):
    """One proposed translated citation emitted by the model (FEAT-007)."""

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


class DraftTranslatedStatement(BaseModel):
    """One proposed translated statement emitted by the model (FEAT-007)."""

    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)

    sourceStatementId: str | None = Field(default=None, min_length=1, max_length=128)
    section: Section | None = None
    position: int | None = Field(default=None, ge=0)
    text: str = Field(min_length=1, max_length=4000)
    citations: list[DraftTranslatedCitation] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _accept_statement_aliases(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        payload: dict[str, object] = {str(key): value for key, value in data.items()}
        for snake, camel in (
            ("source_statement_id", "sourceStatementId"),
            ("source_statement", "sourceStatementId"),
        ):
            if camel not in payload and snake in payload:
                payload[camel] = payload.pop(snake)
        return payload


class TranslationOutput(BaseModel):
    """Versioned top-level model output for one translated explanation (FEAT-007)."""

    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)

    schemaVersion: str = Field(
        default=TRANSLATION_SCHEMA_VERSION, min_length=1, max_length=64
    )
    language: str | None = Field(default=None, min_length=1, max_length=16)
    statements: list[DraftTranslatedStatement] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _accept_output_aliases(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        payload: dict[str, object] = {str(key): value for key, value in data.items()}
        if "schemaVersion" not in payload and "schema_version" in payload:
            payload["schemaVersion"] = payload.pop("schema_version")
        return payload

    @model_validator(mode="after")
    def _version_is_current(self) -> TranslationOutput:
        if self.schemaVersion != TRANSLATION_SCHEMA_VERSION:
            raise ValueError("unsupported translation schema version")
        return self


def translation_response_schema() -> dict[str, object]:
    """Return the JSON schema supplied to the pinned language-model provider."""
    return TranslationOutput.model_json_schema()
