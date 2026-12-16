"""MedicineReference generic/brand matching and normalization tests (FEAT-004, NFR-026)."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.medicine import MedicineReference
from app.services.medicine_reference import (
    MedicineReferenceService,
    normalize_medicine_name,
)

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


def _reference(
    reference_id: str,
    generic_name: str,
    brand_names: list[str],
) -> MedicineReference:
    return MedicineReference(
        id=reference_id,
        generic_name=generic_name,
        brand_names=brand_names,
        strength="500 mg",
        form="tablet",
        uses="Symptom relief",
        warnings=["Follow the label"],
        dose="As directed",
        source="NEML 2020",
        source_version="2020",
        updated_at=NOW,
    )


def test_normalize_medicine_name_trims_collapses_case_and_ignores_punctuation() -> None:
    assert normalize_medicine_name("  PaNaDoL,  ") == "panadol"
    assert normalize_medicine_name("Co-trimoxazole.") == "co trimoxazole"
    assert normalize_medicine_name("  Vitamin   B-12 ") == "vitamin b 12"
    assert normalize_medicine_name(" , ") == ""


def test_matches_unique_generic_and_brand_names_and_missing_or_ambiguous_returns_none(
    sqlite_session: Session,
) -> None:
    sqlite_session.add_all(
        [
            _reference("med-paracetamol", "Paracetamol", ["Panadol", "Tylenol"]),
            _reference("med-ibuprofen", "Ibuprofen", ["Brufen"]),
        ]
    )
    sqlite_session.commit()
    service = MedicineReferenceService(session=sqlite_session)

    generic = service.match_name("  paracetamol ")
    assert generic is not None
    assert generic.reference_id == "med-paracetamol"
    assert generic.generic_name == "Paracetamol"
    assert generic.matched_as == "generic"

    brand = service.match_name("PANADOL.")
    assert brand is not None
    assert brand.reference_id == "med-paracetamol"
    assert brand.generic_name == "Paracetamol"
    assert brand.matched_as == "brand"

    assert service.match_name("Unknown medicine") is None
    assert service.match_name("Panadol 500 mg") is None
    assert service.match_name("") is None

    # More than one reference entry matching the same normalized name means no match.
    sqlite_session.add(_reference("med-duplicate", "Other generic", ["Panadol"]))
    sqlite_session.commit()
    assert service.match_name("Panadol") is None


def test_reference_name_entries_expose_only_public_generic_and_brand_names(
    sqlite_session: Session,
) -> None:
    sqlite_session.add(_reference("med-paracetamol", "Paracetamol", ["Panadol"]))
    sqlite_session.commit()
    service = MedicineReferenceService(session=sqlite_session)

    assert service.reference_name_entries() == [
        {"genericName": "Paracetamol", "brandNames": ["Panadol"]}
    ]
