"""Versioned structured-output schema for grounded explanations (FEAT-005, NFR-026)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EXPLANATION_SCHEMA_VERSION = "visit-explanation-v1"

Section = Literal["condition", "tests", "medicines", "follow_up", "warning_signs"]
ReferenceField = Literal["uses", "warnings", "dose"]

# Minor model-emitted variants of the current version (FEAT-005, #147): the pinned model
# returned integer ``1`` / ``"1.0"`` live instead of the canonical string, so these
# normalize to it before strict validation while genuinely different versions stay rejected.
_SCHEMA_VERSION_ALIASES = frozenset(
    {"1", "1.0", "v1", EXPLANATION_SCHEMA_VERSION, f"{EXPLANATION_SCHEMA_VERSION}.0"}
)


def _normalize_schema_version(value: object) -> object:
    """Map a minor ``schemaVersion`` variant to the canonical explanation version."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return EXPLANATION_SCHEMA_VERSION if value == 1 else value
    if isinstance(value, float):
        return EXPLANATION_SCHEMA_VERSION if value == 1.0 else value
    if isinstance(value, str):
        normalized = value.strip().casefold().replace("_", "-")
        if normalized in _SCHEMA_VERSION_ALIASES:
            return EXPLANATION_SCHEMA_VERSION
    return value


class DraftCitation(BaseModel):
    """One proposed citation emitted by the model."""

    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)

    segmentId: str | None = Field(default=None, min_length=1, max_length=128)
    medicineReferenceId: str | None = Field(default=None, min_length=1, max_length=128)
    referenceField: ReferenceField | None = None
    quote: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def _exactly_one_source(self) -> DraftCitation:
        if (self.segmentId is None) == (self.medicineReferenceId is None):
            raise ValueError("a citation must reference exactly one segment or medicine reference")
        if self.referenceField is not None and self.medicineReferenceId is None:
            raise ValueError("referenceField is only valid with a medicine reference")
        if self.medicineReferenceId is not None and self.referenceField is None:
            raise ValueError("medicine reference citations require referenceField")
        return self


class DraftStatement(BaseModel):
    """One proposed plain-language explanation statement."""

    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)

    section: Section
    text: str = Field(min_length=1, max_length=4000)
    summaryItemIds: list[str] = Field(min_length=1)
    citations: list[DraftCitation] = Field(min_length=1)

    @field_validator("summaryItemIds")
    @classmethod
    def _unique_item_ids(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("summaryItemIds must be unique")
        if any(not item_id or len(item_id) > 128 for item_id in value):
            raise ValueError("invalid summary item identifier")
        return value


class ExplanationOutput(BaseModel):
    """Versioned top-level model output for one en-NG explanation."""

    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)

    schemaVersion: str = Field(min_length=1, max_length=64)
    statements: list[DraftStatement] = Field(default_factory=list)

    @field_validator("schemaVersion")
    @classmethod
    def _version_is_current(cls, value: str) -> str:
        if value != EXPLANATION_SCHEMA_VERSION:
            raise ValueError("unsupported explanation schema version")
        return value

    @model_validator(mode="before")
    @classmethod
    def _normalize_minor_version(cls, data: object) -> object:
        """Normalize minor ``schemaVersion`` variants, following FollowUpOutput alias tolerance."""
        if not isinstance(data, dict):
            return data
        payload: dict[str, object] = {str(key): value for key, value in data.items()}
        if "schemaVersion" not in payload and "schema_version" in payload:
            payload["schemaVersion"] = payload.pop("schema_version")
        if "schemaVersion" in payload:
            payload["schemaVersion"] = _normalize_schema_version(payload["schemaVersion"])
        return payload


def explanation_response_schema() -> dict[str, object]:
    """Return the JSON schema supplied to the pinned language-model provider."""
    return ExplanationOutput.model_json_schema()
