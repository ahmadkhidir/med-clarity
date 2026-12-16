"""Server-side grounding policy for plain-language explanations (FEAT-005, NFR-026).

Model output is untrusted structured data. Every persisted statement must map to existing visit
summary items and carry at least one valid citation: a same-consultation transcript segment quoted
verbatim at its exact start offset, or a matched MedicineReference field quoted verbatim. The
policy deterministically drops unsupported statements and applies the settled flag, ambiguity,
generic-name, dose-isolation, corrected-instruction, and incomplete-ending rules.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Literal

from pydantic import ValidationError

from app.services.explanation.schema import DraftStatement, ExplanationOutput

SECTION_ORDER: tuple[str, ...] = (
    "condition",
    "tests",
    "medicines",
    "follow_up",
    "warning_signs",
)
FLAG_ORDER: tuple[str, ...] = (
    "unconfirmed_dose",
    "corrected_instruction",
    "result_not_in_visit",
    "similar_medicine_name",
    "unverified_medicine",
)

AMBIGUITY_TEXT = "The clinician's meaning here is unclear. Ask the clinician to explain it."
UNCONFIRMED_DOSE_TEXT = (
    "The dose was not clear in this recording. Check the medicine pack or ask the clinician."
)
RESULT_NOT_IN_VISIT_TEXT = "The result is not in this visit."
SIMILAR_MEDICINE_TEXT = (
    "This name is similar to another medicine mentioned in this recording. "
    "Check the medicine pack or ask the clinician which one to take."
)
UNVERIFIED_MEDICINE_TEXT = (
    "This medicine is not in the medicine reference. Check the pack or ask the clinician."
)
INCOMPLETE_ENDING_TEXT = (
    "The recording ended before this instruction was finished. "
    "Check with the clinician before acting on it."
)
GENERAL_MEDICINE_LABEL = "General medicine information"

_REFERENCE_FIELD_ORDER = {"uses": 0, "warnings": 1, "dose": 2}


class ExplanationOutputError(ValueError):
    """Fixed-code validation failure for malformed or schema-invalid model output."""

    def __init__(self, code: str) -> None:
        super().__init__(f"explanation output rejected: {code}")
        self.code = code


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
class SummarySourceSnapshot:
    """One stored SummarySource link."""

    segment_id: str
    quote: str


@dataclass(frozen=True)
class SummaryItemSnapshot:
    """Immutable visit-summary item data loaded before a provider call."""

    id: str
    section: str
    text: str
    position: int
    flags: tuple[str, ...]
    generic_name: str | None
    sources: tuple[SummarySourceSnapshot, ...]


@dataclass(frozen=True)
class MedicineReferenceSnapshot:
    """Public medicine reference fields usable for grounded references."""

    id: str
    generic_name: str
    brand_names: tuple[str, ...]
    uses: str
    warnings: tuple[str, ...]
    dose: str


@dataclass(frozen=True)
class MatchedReferenceSnapshot:
    """A MedicineReference uniquely matched to one visit-summary medicine item."""

    reference: MedicineReferenceSnapshot
    matched_name: str
    matched_as: Literal["brand", "generic"]


@dataclass(frozen=True)
class PreparedCitation:
    """Validated citation ready for persistence."""

    segment_id: str | None
    medicine_reference_id: str | None
    reference_field: str | None
    quote: str
    quote_language: str | None
    quote_start_seconds: float | None


@dataclass(frozen=True)
class PreparedStatement:
    """Validated, policy-adjusted explanation statement ready for persistence."""

    section: str
    text: str
    position: int
    citations: tuple[PreparedCitation, ...]


@dataclass
class _WorkingStatement:
    section: str
    text: str
    item_ids: tuple[str, ...]
    citations: list[PreparedCitation]
    original_index: int


def _cap_with_suffix(text: str, suffix: str) -> str:
    """Return text within the 4000-character statement limit, preserving the suffix."""
    if suffix in text:
        return text[:4000]
    base = text.strip()
    if not base:
        return suffix[:4000]
    if base[-1] not in ".!?":
        base = f"{base}."
    room = 4000 - len(suffix) - 1
    if len(base) > room:
        base = base[:room].rstrip()
    return f"{base} {suffix}" if base else suffix[:4000]


def _apply_corrected_template(earlier: str, later: str) -> str:
    """Build the fixed corrected-instruction sentence from summary item texts."""
    earlier_text = earlier.strip().rstrip(" .")
    later_text = later.strip().rstrip(" .")
    return f"The clinician first said {earlier_text}, then corrected it later to {later_text}."


def _latest_source_start(
    item: SummaryItemSnapshot,
    segments_by_id: dict[str, TranscriptSegmentSnapshot],
) -> float:
    starts = [
        segments_by_id[source.segment_id].start_seconds
        for source in item.sources
        if source.segment_id in segments_by_id
    ]
    return max(starts) if starts else -1.0


def _build_corrected_pairs(
    summary_items: list[SummaryItemSnapshot],
    segments_by_id: dict[str, TranscriptSegmentSnapshot],
) -> dict[str, str]:
    """Pair each earlier corrected_instruction item with the later unflagged item."""
    earlier_items = [
        item for item in summary_items if "corrected_instruction" in item.flags
    ]
    later_candidates = [
        item for item in summary_items if "corrected_instruction" not in item.flags
    ]
    pair_map: dict[str, str] = {}
    used_later: set[str] = set()
    for earlier in sorted(
        earlier_items,
        key=lambda item: (_latest_source_start(item, segments_by_id), item.position, item.id),
    ):
        earlier_start = _latest_source_start(earlier, segments_by_id)
        candidates = [
            item
            for item in later_candidates
            if item.id not in used_later
            and item.id != earlier.id
            and _latest_source_start(item, segments_by_id) > earlier_start
        ]
        same_section = [item for item in candidates if item.section == earlier.section]
        pool = same_section or candidates
        if not pool:
            continue
        later = min(
            pool,
            key=lambda item: (_latest_source_start(item, segments_by_id), item.position, item.id),
        )
        pair_map[earlier.id] = later.id
        used_later.add(later.id)
    return pair_map


def _is_general_reference_dose(
    text: str, citations: list[PreparedCitation]
) -> bool:
    """Return True for a separate reference-only dose statement labelled general information."""
    if GENERAL_MEDICINE_LABEL.casefold() not in text.casefold():
        return False
    if any(citation.segment_id is not None for citation in citations):
        return False
    return any(citation.reference_field == "dose" for citation in citations)


def _strip_quote_from_text(text: str, quote: str) -> str:
    if not quote:
        return text
    if quote in text:
        text = text.replace(quote, " ")
    text = re.sub(r"\s+", " ", text).strip(" ,;:-")
    return text


_DOSE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|tablets?|capsules?|pills?|drops?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:once|twice|three times|four times)\s+(?:a day|daily|per day)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bevery\s+\d+\s+hours?\b", re.IGNORECASE),
    re.compile(r"\bfor\s+\d+\s+days?\b", re.IGNORECASE),
    re.compile(r"\bdaily\b", re.IGNORECASE),
)


def _strip_dose_details(text: str) -> str:
    """Remove stated dose/frequency details from an unconfirmed-dose statement."""
    result = text
    for pattern in _DOSE_PATTERNS:
        result = pattern.sub(" ", result)
    result = re.sub(r"\s+", " ", result).strip(" ,;:-.")
    return result


def _ensure_phrase(text: str, phrase: str) -> str:
    if phrase in text:
        return text[:4000]
    return _cap_with_suffix(text, phrase)


def _dedupe_citations(citations: list[PreparedCitation]) -> list[PreparedCitation]:
    seen: set[tuple[str | None, str | None, str | None, str]] = set()
    result: list[PreparedCitation] = []
    for citation in citations:
        key = (
            citation.segment_id,
            citation.medicine_reference_id,
            citation.reference_field,
            citation.quote,
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(citation)
    return result


def _prepare_statement(
    draft: DraftStatement,
    original_index: int,
    *,
    segments_by_id: dict[str, TranscriptSegmentSnapshot],
    items_by_id: dict[str, SummaryItemSnapshot],
    matched_references: dict[str, MatchedReferenceSnapshot],
    pair_map: dict[str, str],
) -> _WorkingStatement | None:
    if any(item_id not in items_by_id for item_id in draft.summaryItemIds):
        return None
    items = [items_by_id[item_id] for item_id in draft.summaryItemIds]
    item_ids = tuple(draft.summaryItemIds)
    text = draft.text.strip()
    if not text:
        return None

    item_matched_refs = {
        item.id: matched_references[item.id]
        for item in items
        if item.id in matched_references
    }
    allowed_reference_fields: dict[str, MedicineReferenceSnapshot] = {
        match.reference.id: match.reference for match in item_matched_refs.values()
    }

    citations: list[PreparedCitation] = []
    for draft_citation in draft.citations:
        quote = draft_citation.quote
        if len(quote) > 2000 or not quote:
            continue
        if draft_citation.segmentId is not None:
            segment = segments_by_id.get(draft_citation.segmentId)
            if segment is None or segment.text != quote:
                continue
            citations.append(
                PreparedCitation(
                    segment_id=segment.id,
                    medicine_reference_id=None,
                    reference_field=None,
                    quote=quote,
                    quote_language="en-NG",
                    quote_start_seconds=segment.start_seconds,
                )
            )
        else:
            reference_id = draft_citation.medicineReferenceId
            field = draft_citation.referenceField
            if reference_id is None or field is None:
                continue
            reference = allowed_reference_fields.get(reference_id)
            if reference is None:
                continue
            expected_values: tuple[str, ...]
            if field == "uses":
                expected_values = (reference.uses,)
            elif field == "dose":
                expected_values = (reference.dose,)
            else:
                expected_values = reference.warnings
            if not quote or quote not in expected_values:
                continue
            citations.append(
                PreparedCitation(
                    segment_id=None,
                    medicine_reference_id=reference.id,
                    reference_field=field,
                    quote=quote,
                    quote_language=None,
                    quote_start_seconds=None,
                )
            )
    citations = _dedupe_citations(citations)
    if not citations:
        return None

    flags = {flag for item in items for flag in item.flags}
    has_unverified = "unverified_medicine" in flags
    if has_unverified:
        citations = [citation for citation in citations if citation.segment_id is not None]
        if not citations:
            return None

    is_ambiguous = AMBIGUITY_TEXT in text
    is_unconfirmed_text = UNCONFIRMED_DOSE_TEXT in text
    unclear_segment_ids = {
        citation.segment_id
        for citation in citations
        if citation.segment_id is not None
        and segments_by_id[citation.segment_id].unclear
    }
    if is_ambiguous:
        # An ambiguous statement carries only the fixed wording and its source quote, with no
        # confirmed claim.
        text = AMBIGUITY_TEXT
        citations = [citation for citation in citations if citation.segment_id is not None]
        if not citations:
            return None
    elif unclear_segment_ids:
        allow_unconfirmed = is_unconfirmed_text or "unconfirmed_dose" in flags
        if not allow_unconfirmed:
            grounded_citations = [
                citation
                for citation in citations
                if citation.segment_id is None
                or not segments_by_id[citation.segment_id].unclear
            ]
            if grounded_citations:
                citations = grounded_citations
            else:
                # A statement supported only by unclear speech becomes the fixed ambiguity
                # statement with its source quote and no confirmed claim.
                text = AMBIGUITY_TEXT
                citations = [
                    citation for citation in citations if citation.segment_id is not None
                ]

    is_general_reference = _is_general_reference_dose(text, citations)
    transcript_present = any(citation.segment_id is not None for citation in citations)
    filtered_citations: list[PreparedCitation] = []
    removed_dose_quotes: list[str] = []
    for citation in citations:
        if citation.reference_field == "dose":
            allowed = (
                GENERAL_MEDICINE_LABEL.casefold() in text.casefold()
                and not transcript_present
                and not is_unconfirmed_text
            )
            if allowed:
                filtered_citations.append(citation)
            else:
                reference_id = citation.medicine_reference_id
                reference = allowed_reference_fields.get(reference_id or "")
                if reference is not None:
                    removed_dose_quotes.append(reference.dose)
        else:
            filtered_citations.append(citation)
    citations = _dedupe_citations(filtered_citations)
    if removed_dose_quotes and not is_general_reference:
        for dose_quote in removed_dose_quotes:
            text = _strip_quote_from_text(text, dose_quote)
        if not text:
            return None
    if not citations:
        return None

    # Corrected-instruction pairing must combine the earlier flagged item with a later unflagged
    # item in the later item's section and cite both source segments.
    corrected_ids = [
        item.id for item in items if "corrected_instruction" in item.flags
    ]
    corrected_pairs: list[tuple[SummaryItemSnapshot, SummaryItemSnapshot]] = []
    if corrected_ids:
        for earlier_id in corrected_ids:
            later_id = pair_map.get(earlier_id)
            if later_id is None or later_id not in item_ids:
                return None
            corrected_pairs.append((items_by_id[earlier_id], items_by_id[later_id]))
        earlier_item, later_item = corrected_pairs[0]
        if (
            "The clinician first said" not in text
            or "then corrected it later to" not in text
        ):
            text = _apply_corrected_template(earlier_item.text, later_item.text)
        for target_item in (earlier_item, later_item):
            source_segment_ids = {
                source.segment_id for source in target_item.sources
            }
            if any(
                citation.segment_id in source_segment_ids for citation in citations
            ):
                continue
            added_citation: PreparedCitation | None = None
            for source in target_item.sources:
                segment = segments_by_id.get(source.segment_id)
                if (
                    segment is None
                    or segment.unclear
                    or not segment.text
                    or len(segment.text) > 2000
                ):
                    continue
                added_citation = PreparedCitation(
                    segment_id=segment.id,
                    medicine_reference_id=None,
                    reference_field=None,
                    quote=segment.text,
                    quote_language="en-NG",
                    quote_start_seconds=segment.start_seconds,
                )
                break
            if added_citation is None:
                return None
            citations.append(added_citation)
        citations = _dedupe_citations(citations)

    is_general_reference = _is_general_reference_dose(text, citations)

    # Generic-name convention for matched brand names and redundant-label removal for generics.
    for item in items:
        matched = matched_references.get(item.id)
        generic_name = item.generic_name.strip() if item.generic_name else None
        if matched is None or not generic_name:
            continue
        if matched.matched_as == "brand":
            expected_label = f"{matched.matched_name} (generic: {generic_name})"
            if expected_label.casefold() not in text.casefold():
                brand_pattern = re.compile(re.escape(matched.matched_name), re.IGNORECASE)
                if brand_pattern.search(text):
                    text = brand_pattern.sub(expected_label, text, count=1)
        else:
            redundant = f"{matched.matched_name} (generic: {generic_name})"
            text = re.sub(re.escape(redundant), matched.matched_name, text, flags=re.IGNORECASE)
            text = re.sub(
                rf"\s*\(generic:\s*{re.escape(generic_name)}\)",
                "",
                text,
                flags=re.IGNORECASE,
            )
            text = re.sub(r"\s+", " ", text).strip()

    if not is_general_reference:
        if "unconfirmed_dose" in flags:
            stripped = _strip_dose_details(text)
            if stripped:
                text = stripped
            text = _ensure_phrase(text, UNCONFIRMED_DOSE_TEXT)
        if "result_not_in_visit" in flags:
            text = _ensure_phrase(text, RESULT_NOT_IN_VISIT_TEXT)
        if "similar_medicine_name" in flags:
            text = _ensure_phrase(text, SIMILAR_MEDICINE_TEXT)
        if "unverified_medicine" in flags:
            text = _ensure_phrase(text, UNVERIFIED_MEDICINE_TEXT)

    section: str = draft.section
    if corrected_pairs:
        section = corrected_pairs[0][1].section

    if not text or len(text) > 4000:
        text = text[:4000]
    if not text:
        return None
    return _WorkingStatement(
        section=section,
        text=text,
        item_ids=item_ids,
        citations=citations,
        original_index=original_index,
    )


def _synthesize_corrected(
    earlier: SummaryItemSnapshot,
    later: SummaryItemSnapshot,
    *,
    segments_by_id: dict[str, TranscriptSegmentSnapshot],
    original_index: int,
) -> _WorkingStatement | None:
    """Create the required combined statement if the model omitted a corrected pair."""
    citations: list[PreparedCitation] = []
    for target_item in (earlier, later):
        found = False
        for source in target_item.sources:
            segment = segments_by_id.get(source.segment_id)
            if (
                segment is None
                or segment.unclear
                or not segment.text
                or len(segment.text) > 2000
            ):
                continue
            candidate = PreparedCitation(
                segment_id=segment.id,
                medicine_reference_id=None,
                reference_field=None,
                quote=segment.text,
                quote_language="en-NG",
                quote_start_seconds=segment.start_seconds,
            )
            if not any(
                existing.segment_id == candidate.segment_id for existing in citations
            ):
                citations.append(candidate)
            found = True
        if not found:
            return None
    text = _apply_corrected_template(earlier.text, later.text)
    flags = {flag for item in (earlier, later) for flag in item.flags}
    if "unconfirmed_dose" in flags:
        text = _ensure_phrase(text, UNCONFIRMED_DOSE_TEXT)
    if "result_not_in_visit" in flags:
        text = _ensure_phrase(text, RESULT_NOT_IN_VISIT_TEXT)
    if "similar_medicine_name" in flags:
        text = _ensure_phrase(text, SIMILAR_MEDICINE_TEXT)
    if "unverified_medicine" in flags:
        text = _ensure_phrase(text, UNVERIFIED_MEDICINE_TEXT)
    return _WorkingStatement(
        section=later.section,
        text=text[:4000],
        item_ids=(earlier.id, later.id),
        citations=citations,
        original_index=original_index,
    )


def _apply_incomplete_ending(
    statements: list[PreparedStatement],
    segments_by_id: dict[str, TranscriptSegmentSnapshot],
) -> list[PreparedStatement]:
    trailing_index: int | None = None
    trailing_start = -1.0
    for index, statement in enumerate(statements):
        for citation in statement.citations:
            if citation.segment_id is None:
                continue
            segment = segments_by_id.get(citation.segment_id)
            start = (
                citation.quote_start_seconds
                if citation.quote_start_seconds is not None
                else (segment.start_seconds if segment is not None else -1.0)
            )
            if start >= trailing_start:
                trailing_start = start
                trailing_index = index
    if trailing_index is None:
        return statements
    trailing = statements[trailing_index]
    updated_text = _ensure_phrase(trailing.text, INCOMPLETE_ENDING_TEXT)
    if updated_text == trailing.text:
        return statements
    result = list(statements)
    result[trailing_index] = replace(trailing, text=updated_text)
    return result


def build_prepared_statements(
    raw_output: object,
    *,
    summary_items: list[SummaryItemSnapshot],
    transcript: list[TranscriptSegmentSnapshot],
    matched_references: dict[str, MatchedReferenceSnapshot],
    incomplete_ending: bool = False,
) -> list[PreparedStatement]:
    """Validate model output and apply every deterministic FEAT-005 grounding rule."""
    try:
        output = ExplanationOutput.model_validate(raw_output)
    except ValidationError:
        raise ExplanationOutputError("schema_invalid") from None

    if not summary_items:
        return []
    segments_by_id = {segment.id: segment for segment in transcript}
    items_by_id = {item.id: item for item in summary_items}
    pair_map = _build_corrected_pairs(summary_items, segments_by_id)

    working: list[_WorkingStatement] = []
    for index, draft in enumerate(output.statements):
        working_statement = _prepare_statement(
            draft,
            index,
            segments_by_id=segments_by_id,
            items_by_id=items_by_id,
            matched_references=matched_references,
            pair_map=pair_map,
        )
        if working_statement is not None:
            working.append(working_statement)

    covered_earlier = {
        earlier_id
        for statement in working
        for earlier_id in pair_map
        if earlier_id in statement.item_ids and pair_map[earlier_id] in statement.item_ids
    }
    for offset, (earlier_id, later_id) in enumerate(
        sorted(pair_map.items(), key=lambda pair: pair[0])
    ):
        if earlier_id in covered_earlier:
            continue
        synthesized = _synthesize_corrected(
            items_by_id[earlier_id],
            items_by_id[later_id],
            segments_by_id=segments_by_id,
            original_index=len(output.statements) + offset,
        )
        if synthesized is not None:
            working.append(synthesized)

    paired_later_ids = set(pair_map.values())
    corrected_earlier_ids = set(pair_map.keys())
    filtered: list[_WorkingStatement] = []
    for statement in working:
        if any(earlier_id in statement.item_ids for earlier_id in corrected_earlier_ids):
            filtered.append(statement)
            continue
        if any(later_id in statement.item_ids for later_id in paired_later_ids):
            if _is_general_reference_dose(statement.text, statement.citations):
                filtered.append(statement)
            continue
        filtered.append(statement)

    prepared_statements: list[PreparedStatement] = []
    for section in SECTION_ORDER:
        section_items = sorted(
            (statement for statement in filtered if statement.section == section),
            key=lambda statement: statement.original_index,
        )
        for position, statement in enumerate(section_items):
            prepared_statements.append(
                PreparedStatement(
                    section=statement.section,
                    text=statement.text[:4000],
                    position=position,
                    citations=tuple(statement.citations),
                )
            )

    if incomplete_ending:
        prepared_statements = _apply_incomplete_ending(
            prepared_statements, segments_by_id
        )
    return prepared_statements
