"""Resolve unique MedicineReference matches for visit-summary medicine items (FEAT-005)."""

from __future__ import annotations

from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.medicine import MedicineReference
from app.services.explanation.policy import (
    MatchedReferenceSnapshot,
    MedicineReferenceSnapshot,
    SummaryItemSnapshot,
)
from app.services.medicine_reference import normalize_medicine_name


def _name_in_text(name: str, text: str) -> bool:
    normalized_name = normalize_medicine_name(name)
    if not normalized_name:
        return False
    normalized_text = normalize_medicine_name(text)
    return f" {normalized_name} " in f" {normalized_text} "


def _to_snapshot(reference: MedicineReference) -> MedicineReferenceSnapshot:
    return MedicineReferenceSnapshot(
        id=reference.id,
        generic_name=reference.generic_name,
        brand_names=tuple(str(name) for name in reference.brand_names),
        uses=reference.uses,
        warnings=tuple(str(warning) for warning in reference.warnings),
        dose=reference.dose,
    )


def resolve_matched_references(
    session: Session,
    items: list[SummaryItemSnapshot],
) -> dict[str, MatchedReferenceSnapshot]:
    """Return the unique reference match for each medicine item that has exactly one."""
    snapshots = [
        _to_snapshot(reference)
        for reference in session.scalars(
            select(MedicineReference).order_by(MedicineReference.id.asc())
        )
    ]
    result: dict[str, MatchedReferenceSnapshot] = {}
    for item in items:
        if item.section != "medicines":
            continue
        candidates: dict[str, MedicineReferenceSnapshot] = {}
        generic_name = normalize_medicine_name(item.generic_name or "")
        if generic_name:
            for snapshot in snapshots:
                if normalize_medicine_name(snapshot.generic_name) == generic_name:
                    candidates[snapshot.id] = snapshot
            if len(candidates) > 1:
                brand_candidates = {
                    snapshot_id: snapshot
                    for snapshot_id, snapshot in candidates.items()
                    if any(_name_in_text(brand, item.text) for brand in snapshot.brand_names)
                }
                if brand_candidates:
                    candidates = brand_candidates
        if not candidates:
            for snapshot in snapshots:
                names = [snapshot.generic_name, *snapshot.brand_names]
                if any(_name_in_text(name, item.text) for name in names):
                    candidates[snapshot.id] = snapshot
        if len(candidates) != 1:
            continue
        reference = next(iter(candidates.values()))
        matched_as: Literal["brand", "generic"] = "generic"
        matched_name = reference.generic_name
        for brand in reference.brand_names:
            if _name_in_text(brand, item.text):
                matched_as = "brand"
                matched_name = brand
                break
        result[item.id] = MatchedReferenceSnapshot(
            reference=reference,
            matched_name=matched_name,
            matched_as=matched_as,
        )
    return result
