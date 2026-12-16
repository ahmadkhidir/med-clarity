"""Read-only medicine reference lookup and name normalization (FEAT-004, NFR-026, NFR-031)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.medicine import MedicineReference


def normalize_medicine_name(value: str) -> str:
    """Normalize a spoken medicine name for unique generic or brand matching.

    Trims, lowercases, ignores punctuation, and collapses whitespace. Strength, form, and dose
    tokens are not part of a medicine name and are expected to be passed separately.
    """
    if not isinstance(value, str):
        return ""
    lowered = value.strip().lower()
    cleaned = "".join(
        " " if not character.isalnum() and not character.isspace() else character
        for character in lowered
    )
    return " ".join(cleaned.split())


@dataclass(frozen=True)
class MedicineReferenceMatch:
    """The single MedicineReference entry matched by a normalized spoken name."""

    reference_id: str
    generic_name: str
    matched_name: str
    matched_as: Literal["generic", "brand"]


class MedicineReferenceService:
    """Match spoken medicine names against generic and brand names in the reference store."""

    def __init__(self, *, session: Session) -> None:
        self._session = session

    def match_name(self, spoken_name: str) -> MedicineReferenceMatch | None:
        """Return the unique matching reference entry, or None when zero or many match."""
        normalized = normalize_medicine_name(spoken_name)
        if not normalized:
            return None
        candidates: dict[str, tuple[MedicineReference, Literal["generic", "brand"], str]] = {}
        references = self._session.scalars(
            select(MedicineReference).order_by(MedicineReference.id.asc())
        )
        for reference in references:
            matched_as: Literal["generic", "brand"] | None = None
            matched_name = spoken_name.strip()
            if normalize_medicine_name(reference.generic_name) == normalized:
                matched_as = "generic"
                matched_name = reference.generic_name
            else:
                for brand in reference.brand_names:
                    if normalize_medicine_name(brand) == normalized:
                        matched_as = "brand"
                        matched_name = brand
                        break
            if matched_as is None:
                continue
            existing = candidates.get(reference.id)
            if existing is None or (existing[1] != "generic" and matched_as == "generic"):
                candidates[reference.id] = (reference, matched_as, matched_name)
        if len(candidates) != 1:
            return None
        reference, matched_as, matched_name = next(iter(candidates.values()))
        return MedicineReferenceMatch(
            reference_id=reference.id,
            generic_name=reference.generic_name,
            matched_name=matched_name,
            matched_as=matched_as,
        )

    def lookup(self, spoken_name: str) -> MedicineReferenceMatch | None:
        """Alias for `match_name` used by callers that describe the operation as a lookup."""
        return self.match_name(spoken_name)

    def reference_name_entries(self) -> list[dict[str, object]]:
        """Return compact public generic/brand names for extraction prompt grounding data."""
        entries: list[dict[str, object]] = []
        for reference in self._session.scalars(
            select(MedicineReference).order_by(MedicineReference.id.asc())
        ):
            entries.append(
                {
                    "genericName": reference.generic_name,
                    "brandNames": list(reference.brand_names),
                }
            )
        return entries


def medicine_reference_name_entries(session: Session) -> list[dict[str, object]]:
    """Load compact reference name entries in a short transaction for prompt input."""
    return MedicineReferenceService(session=session).reference_name_entries()
