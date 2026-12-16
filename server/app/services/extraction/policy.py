"""Server-side policy rules for grounded visit extraction (FEAT-004, NFR-020, NFR-025).

The model output is treated as untrusted structured data. Every item must cite a transcript
segment from the same consultation with a quote contained in that segment. Deterministic policy
then applies unclear-segment dose exclusion, medicine-reference matching, similar-name flags,
canonical flag ordering, and section-local ordering before anything is persisted.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from pydantic import ValidationError

from app.services.extraction.schema import (
    MODEL_FLAG_HINTS,
    ExtractionOutput,
    SummaryFlag,
)
from app.services.medicine_reference import (
    MedicineReferenceMatch,
    normalize_medicine_name,
)

SECTION_ORDER: tuple[str, ...] = (
    "condition",
    "tests",
    "medicines",
    "follow_up",
    "warning_signs",
)
FLAG_ORDER: tuple[SummaryFlag, ...] = (
    "unconfirmed_dose",
    "corrected_instruction",
    "result_not_in_visit",
    "similar_medicine_name",
    "unverified_medicine",
)
_MEDICINE_GENERIC_MAX_LENGTH = 200


class ExtractionOutputError(ValueError):
    """Fixed-code validation failure for malformed, invalid, or ungrounded model output."""

    def __init__(self, code: str) -> None:
        super().__init__(f"visit extraction output rejected: {code}")
        self.code = code


class MedicineNameMatcher(Protocol):
    """Minimal medicine-reference lookup contract used by extraction policy."""

    def match_name(self, spoken_name: str) -> MedicineReferenceMatch | None:
        """Return the unique matched reference entry or None."""


@dataclass(frozen=True)
class TranscriptSegmentSnapshot:
    """Immutable transcript segment data loaded before a provider call."""

    id: str
    speaker: str
    start_seconds: float
    end_seconds: float
    text: str
    confidence: float
    unclear: bool


@dataclass(frozen=True)
class PreparedSource:
    """Validated summary-source link ready for persistence."""

    segment_id: str
    quote: str


@dataclass(frozen=True)
class PreparedItem:
    """Validated, policy-adjusted summary item ready for persistence."""

    section: str
    text: str
    position: int
    flags: tuple[SummaryFlag, ...]
    generic_name: str | None
    medicine_name: str | None
    sources: tuple[PreparedSource, ...]


@dataclass
class _WorkingItem:
    section: str
    text: str
    flags: set[SummaryFlag]
    generic_name: str | None
    medicine_name: str | None
    sources: list[PreparedSource]
    sort_key: tuple[float, int]


def _normalize_phrase(value: str) -> str:
    """Normalize free text for grounded phrase containment checks."""
    separated = "".join(
        character if character.isalnum() or character.isspace() else " "
        for character in value.strip().lower()
    )
    return " ".join(separated.split())


def _compact(value: str) -> str:
    return "".join(value.split())


def _phrase_in_text(phrase: str, text: str) -> bool:
    normalized_phrase = _normalize_phrase(phrase)
    if not normalized_phrase:
        return False
    normalized_text = _normalize_phrase(text)
    if normalized_phrase in normalized_text:
        return True
    return _compact(normalized_phrase) in _compact(normalized_text)


def _medicine_name_in_text(name: str, text: str) -> bool:
    normalized_name = normalize_medicine_name(name)
    if not normalized_name:
        return False
    normalized_text = _normalize_phrase(text)
    if normalized_name in normalized_text:
        return True
    return _compact(normalized_name) in _compact(normalized_text)


def _bounded_levenshtein(left: str, right: str, *, limit: int = 2) -> int:
    """Return edit distance capped above `limit` to keep pair comparisons linear."""
    if left == right:
        return 0
    if abs(len(left) - len(right)) > limit:
        return limit + 1
    previous = list(range(len(right) + 1))
    for left_index, left_char in enumerate(left, start=1):
        current = [left_index]
        row_minimum = left_index
        for right_index, right_char in enumerate(right, start=1):
            substitution = previous[right_index - 1] + (
                0 if left_char == right_char else 1
            )
            value = min(
                previous[right_index] + 1,
                current[right_index - 1] + 1,
                substitution,
            )
            current.append(value)
            row_minimum = min(row_minimum, value)
        if row_minimum > limit:
            return limit + 1
        previous = current
    return previous[-1]


def _strip_dose_from_text(text: str, dose: str) -> str:
    """Omit an unclear-only dose value from item text while preserving the rest."""
    import re

    tokens = _normalize_phrase(dose).split()
    result = text
    if tokens:
        pattern = r"\s*[,;:()\-–—]*\s*".join(re.escape(token) for token in tokens)
        result = re.sub(pattern, " ", result, flags=re.IGNORECASE)
    if result == text:
        direct = re.sub(re.escape(dose.strip()), " ", result, flags=re.IGNORECASE)
        result = direct
    result = re.sub(r"\s+", " ", result).strip()
    result = result.strip(" ,;:.-–—()[]")
    return result


def _dedupe_sources(sources: list[PreparedSource]) -> list[PreparedSource]:
    seen: set[tuple[str, str]] = set()
    result: list[PreparedSource] = []
    for source in sources:
        key = (source.segment_id, source.quote)
        if key in seen:
            continue
        seen.add(key)
        result.append(source)
    return result


def _segment_for_quote(
    source_segment_id: str,
    quote: str,
    segments_by_id: dict[str, TranscriptSegmentSnapshot],
) -> TranscriptSegmentSnapshot:
    segment = segments_by_id.get(source_segment_id)
    if segment is None:
        raise ExtractionOutputError("ungrounded_output")
    stripped_quote = quote.strip()
    if not stripped_quote or len(stripped_quote) > 2000 or stripped_quote not in segment.text:
        raise ExtractionOutputError("ungrounded_output")
    return segment


def _matching_segments(
    phrase: str,
    transcript: list[TranscriptSegmentSnapshot],
) -> list[TranscriptSegmentSnapshot]:
    return [segment for segment in transcript if _phrase_in_text(phrase, segment.text)]


def _canonical_flags(flags: set[SummaryFlag]) -> tuple[SummaryFlag, ...]:
    return tuple(flag for flag in FLAG_ORDER if flag in flags)


def _mark_similar_medicine_names(items: list[_WorkingItem]) -> None:
    medicine_items = [item for item in items if item.section == "medicines"]
    for first_index, first in enumerate(medicine_items):
        first_name = normalize_medicine_name(first.medicine_name or "")
        first_generic = normalize_medicine_name(first.generic_name or "")
        for second in medicine_items[first_index + 1 :]:
            second_name = normalize_medicine_name(second.medicine_name or "")
            second_generic = normalize_medicine_name(second.generic_name or "")
            if not first_name or not second_name or first_name == second_name:
                continue
            shares_generic = bool(
                first_generic
                and second_generic
                and first_generic == second_generic
            )
            if shares_generic or _bounded_levenshtein(first_name, second_name) <= 2:
                first.flags.add("similar_medicine_name")
                second.flags.add("similar_medicine_name")


def build_prepared_items(
    raw_output: object,
    *,
    transcript: list[TranscriptSegmentSnapshot],
    medicine_references: MedicineNameMatcher,
) -> list[PreparedItem]:
    """Validate model output and apply every deterministic FEAT-004 grounding rule."""
    try:
        output = ExtractionOutput.model_validate(raw_output)
    except ValidationError:
        raise ExtractionOutputError("schema_invalid") from None

    segments_by_id = {segment.id: segment for segment in transcript}
    if not any(
        segment.speaker == "clinician" and segment.text.strip() and not segment.unclear
        for segment in transcript
    ):
        return []

    working_items: list[_WorkingItem] = []
    for original_index, item in enumerate(output.items):
        text = item.text.strip()
        if not text or len(text) > 2000:
            raise ExtractionOutputError("schema_invalid")

        sources: list[PreparedSource] = []
        source_segments: list[TranscriptSegmentSnapshot] = []
        for source in item.sources:
            segment = _segment_for_quote(
                source.segmentId, source.quote, segments_by_id
            )
            sources.append(
                PreparedSource(segment_id=segment.id, quote=source.quote.strip())
            )
            source_segments.append(segment)
        sources = _dedupe_sources(sources)
        if not source_segments:
            raise ExtractionOutputError("schema_invalid")

        flags: set[SummaryFlag] = {
            flag for flag in item.flags if flag in MODEL_FLAG_HINTS
        }
        if item.section != "tests":
            flags.discard("result_not_in_visit")

        generic_name: str | None = None
        medicine_name: str | None = None
        if item.section == "medicines":
            assert item.medicineName is not None
            medicine_name = item.medicineName.strip()
            if not medicine_name or len(medicine_name) > 200:
                raise ExtractionOutputError("schema_invalid")
            if not _medicine_name_in_text(medicine_name, text):
                raise ExtractionOutputError("schema_invalid")
            clear_name_segments = [
                segment
                for segment in transcript
                if not segment.unclear
                and _medicine_name_in_text(medicine_name, segment.text)
            ]
            if not clear_name_segments:
                # Medicine names supported only by unclear speech are excluded.
                continue

            if item.dose is not None:
                dose = item.dose.strip()
                if not dose or len(dose) > 500:
                    raise ExtractionOutputError("schema_invalid")
                dose_segments = _matching_segments(dose, transcript)
                if not dose_segments:
                    raise ExtractionOutputError("ungrounded_output")
                if not any(not segment.unclear for segment in dose_segments):
                    flags.add("unconfirmed_dose")
                    text = _strip_dose_from_text(text, dose)
                    if not text or not _medicine_name_in_text(medicine_name, text):
                        text = medicine_name
                    dose_segment_ids = {segment.id for segment in dose_segments}
                    if not any(source.segment_id in dose_segment_ids for source in sources):
                        unclear_match = next(
                            segment for segment in dose_segments if segment.unclear
                        )
                        sources.append(
                            PreparedSource(
                                segment_id=unclear_match.id,
                                quote=unclear_match.text[:2000],
                            )
                        )
                        sources = _dedupe_sources(sources)

            match = medicine_references.match_name(medicine_name)
            if match is not None and len(match.generic_name) <= _MEDICINE_GENERIC_MAX_LENGTH:
                generic_name = match.generic_name
                flags.discard("unverified_medicine")
            else:
                generic_name = None
                flags.add("unverified_medicine")
        else:
            if all(segment.unclear for segment in source_segments):
                # Non-medicine statements supported only by unclear speech are never confirmed.
                continue

        min_start = min(segment.start_seconds for segment in source_segments)
        working_items.append(
            _WorkingItem(
                section=item.section,
                text=text,
                flags=flags,
                generic_name=generic_name,
                medicine_name=medicine_name,
                sources=sources,
                sort_key=(min_start, original_index),
            )
        )

    _mark_similar_medicine_names(working_items)

    prepared: list[PreparedItem] = []
    for section in SECTION_ORDER:
        section_items = sorted(
            (working_item for working_item in working_items if working_item.section == section),
            key=lambda working_item: working_item.sort_key,
        )
        for position, working_item in enumerate(section_items):
            prepared.append(
                PreparedItem(
                    section=working_item.section,
                    text=working_item.text,
                    position=position,
                    flags=_canonical_flags(working_item.flags),
                    generic_name=working_item.generic_name,
                    medicine_name=working_item.medicine_name,
                    sources=tuple(working_item.sources),
                )
            )
    return prepared
