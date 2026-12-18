"""Versioned structured-output schema for visit extraction (FEAT-004, NFR-025)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EXTRACTION_SCHEMA_VERSION = "visit-extraction-v1"

Section = Literal["condition", "tests", "medicines", "follow_up", "warning_signs"]
SummaryFlag = Literal[
    "unconfirmed_dose",
    "corrected_instruction",
    "result_not_in_visit",
    "similar_medicine_name",
    "unverified_medicine",
]
MODEL_FLAG_HINTS = frozenset({"corrected_instruction", "result_not_in_visit"})

# Minor model-emitted variants of the current version (FEAT-004, #147): the pinned model
# returned integer ``1`` live instead of the canonical string, so these normalize to it
# before strict validation while genuinely different versions (e.g. ``-v2``) stay rejected.
_SCHEMA_VERSION_ALIASES = frozenset(
    {"1", "1.0", "v1", EXTRACTION_SCHEMA_VERSION, f"{EXTRACTION_SCHEMA_VERSION}.0"}
)


def _normalize_schema_version(value: object) -> object:
    """Map a minor ``schemaVersion`` variant to the canonical extraction version."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return EXTRACTION_SCHEMA_VERSION if value == 1 else value
    if isinstance(value, float):
        return EXTRACTION_SCHEMA_VERSION if value == 1.0 else value
    if isinstance(value, str):
        normalized = value.strip().casefold().replace("_", "-")
        if normalized in _SCHEMA_VERSION_ALIASES:
            return EXTRACTION_SCHEMA_VERSION
    return value


class ExtractedSource(BaseModel):
    """One transcript citation emitted by the model."""

    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)

    segmentId: str = Field(min_length=1, max_length=128)
    quote: str = Field(min_length=1, max_length=2000)


class ExtractedItem(BaseModel):
    """One proposed visit-summary item with its cited transcript quotes."""

    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)

    section: Section
    text: str = Field(min_length=1, max_length=2000)
    sources: list[ExtractedSource] = Field(min_length=1)
    flags: list[SummaryFlag] = Field(default_factory=list)
    medicineName: str | None = Field(default=None, min_length=1, max_length=200)
    dose: str | None = Field(default=None, min_length=1, max_length=500)

    @field_validator("flags")
    @classmethod
    def _unique_flags(cls, value: list[SummaryFlag]) -> list[SummaryFlag]:
        if len(set(value)) != len(value):
            raise ValueError("flags must be unique")
        return value

    @model_validator(mode="after")
    def _medicine_fields_match_section(self) -> ExtractedItem:
        if self.section == "medicines":
            if self.medicineName is None or not self.medicineName.strip():
                raise ValueError("medicine items require medicineName")
        elif self.medicineName is not None or self.dose is not None:
            raise ValueError("medicineName and dose are only valid for medicines")
        return self


class ExtractionOutput(BaseModel):
    """Versioned top-level model output for one transcript extraction."""

    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)

    schemaVersion: str = Field(default=EXTRACTION_SCHEMA_VERSION, min_length=1, max_length=64)
    items: list[ExtractedItem] = Field(default_factory=list)

    @field_validator("schemaVersion")
    @classmethod
    def _version_is_current(cls, value: str) -> str:
        if value != EXTRACTION_SCHEMA_VERSION:
            raise ValueError("unsupported extraction schema version")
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


def extraction_response_schema() -> dict[str, object]:
    """Return the JSON schema supplied to the pinned language-model provider."""
    return ExtractionOutput.model_json_schema()
