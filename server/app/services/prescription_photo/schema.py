"""Provider output validation for prescription-photo reading (FEAT-010, NFR-020, NFR-031).

The pinned provider returns structured JSON medicine fields. Every field is validated against
this schema before a MedicineCheck is created; an entry with a missing, empty, over-long, or
out-of-range confidence value is dropped rather than guessed, and a photo with no valid entry
is unreadable. Photo text stays untrusted data and never enters logs.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.adapters.prescription_photo import ReadMedicineFields


class ReadMedicine(BaseModel):
    """One validated printed medicine read from a photo (MedicineCheck fields)."""

    model_config = ConfigDict(extra="forbid")

    medicine_name: str = Field(min_length=1, max_length=200)
    strength: str = Field(min_length=1, max_length=100)
    printed_dose: str = Field(min_length=1, max_length=200)
    confidence: float = Field(ge=0.0, le=1.0)

    @field_validator("medicine_name", "strength", "printed_dose", mode="before")
    @classmethod
    def _strip_nonempty(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                raise ValueError("medicine field must not be empty")
            return stripped
        return value


def validate_read_medicines(
    fields: tuple[ReadMedicineFields, ...],
) -> list[ReadMedicine]:
    """Validate provider fields, dropping entries that fail the output contract."""
    validated: list[ReadMedicine] = []
    for entry in fields:
        try:
            validated.append(
                ReadMedicine(
                    medicine_name=entry.medicine_name,
                    strength=entry.strength,
                    printed_dose=entry.printed_dose,
                    confidence=entry.confidence,
                )
            )
        except ValidationError:
            continue
    return validated
