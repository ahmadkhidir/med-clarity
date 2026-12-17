"""Prescription-photo provider output validation tests (FEAT-010, NFR-031)."""

from __future__ import annotations

from app.adapters.prescription_photo import ReadMedicineFields
from app.services.prescription_photo.schema import validate_read_medicines


def _fields(**overrides: object) -> ReadMedicineFields:
    values: dict[str, object] = {
        "medicine_name": " Paracetamol ",
        "strength": "500 mg",
        "printed_dose": "One tablet twice daily",
        "confidence": 0.9,
    }
    values.update(overrides)
    return ReadMedicineFields(**values)  # type: ignore[arg-type]


def test_valid_fields_are_stripped_and_kept() -> None:
    validated = validate_read_medicines((_fields(),))
    assert len(validated) == 1
    assert validated[0].medicine_name == "Paracetamol"
    assert validated[0].confidence == 0.9


def test_invalid_entries_are_dropped_not_guessed() -> None:
    validated = validate_read_medicines(
        (
            _fields(medicine_name="   "),
            _fields(strength="x" * 101),
            _fields(printed_dose=""),
            _fields(confidence=1.5),
            _fields(confidence=-0.1),
            _fields(),
        )
    )
    assert len(validated) == 1
    assert validated[0].medicine_name == "Paracetamol"


def test_no_valid_entries_means_unreadable_photo() -> None:
    assert validate_read_medicines((_fields(medicine_name=""),)) == []
    assert validate_read_medicines(()) == []
