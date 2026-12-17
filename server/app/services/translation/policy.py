"""Server-side preservation policy for translated explanations (FEAT-007, NFR-020, NFR-028).

Model output is untrusted structured data. Citation identifiers, quotes, quote languages, and
start offsets are copied from the stored en-NG Explanation, never trusted from the model: a
translated statement is accepted only when it covers exactly one source statement, preserves its
section and position, keeps every number and dose unit, and returns every source citation with its
quote verbatim plus a translation for clinician quotes in another language.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from pydantic import ValidationError

from app.services.translation.schema import DraftTranslatedCitation, TranslationOutput

_NUMBER_PATTERN = re.compile(r"\d+(?:\.\d+)?")
# A unit flanked by a letter is inside an unrelated word (html, mgmt), not a dose.
# A digit directly before the unit is an attached dose (500mg); whitespace or
# punctuation before it is a spaced dose (500 mg) (FEAT-007, NFR-020, NFR-028).
_UNIT_PATTERN = re.compile(r"(?<![^\W\d_])(?:mcg|mg|ml)(?![^\W\d_])", re.IGNORECASE)


class TranslationOutputError(ValueError):
    """Fixed-code validation failure for malformed or non-preserving model output."""

    def __init__(self, code: str) -> None:
        super().__init__(f"translation output rejected: {code}")
        self.code = code


@dataclass(frozen=True)
class SourceCitationSnapshot:
    """Immutable source citation data loaded before a provider call."""

    segment_id: str | None
    medicine_reference_id: str | None
    reference_field: str | None
    quote: str
    quote_language: str | None
    quote_start_seconds: float | None


@dataclass(frozen=True)
class SourceStatementSnapshot:
    """Immutable en-NG source statement loaded before a provider call."""

    id: str
    section: str
    text: str
    position: int
    citations: tuple[SourceCitationSnapshot, ...]


@dataclass(frozen=True)
class PreparedCitation:
    """Validated translated citation ready for persistence with source identifiers."""

    segment_id: str | None
    medicine_reference_id: str | None
    reference_field: str | None
    quote: str
    quote_translation: str | None
    quote_language: str | None
    quote_start_seconds: float | None


@dataclass(frozen=True)
class PreparedStatement:
    """Validated translated statement ready for persistence (FEAT-007)."""

    section: str
    position: int
    text: str
    citations: tuple[PreparedCitation, ...]


def _numbers(text: str) -> Counter[str]:
    return Counter(_NUMBER_PATTERN.findall(text))


def _units(text: str) -> Counter[str]:
    return Counter(unit.casefold() for unit in _UNIT_PATTERN.findall(text))


def _prepare_citations(
    draft_citations: list[DraftTranslatedCitation],
    source_citations: tuple[SourceCitationSnapshot, ...],
    *,
    target_language: str,
) -> tuple[PreparedCitation, ...]:
    """Match drafted citations to source citations and copy identifiers verbatim."""
    if len(draft_citations) != len(source_citations):
        raise TranslationOutputError("citation_count_mismatch")
    unused: list[tuple[int, SourceCitationSnapshot]] = list(enumerate(source_citations))
    prepared_by_index: dict[int, PreparedCitation] = {}
    for draft in draft_citations:
        candidates = [
            (index, source)
            for index, source in unused
            if source.quote == draft.quote
        ]
        if draft.segmentId is not None:
            candidates = [
                (index, source)
                for index, source in candidates
                if source.segment_id == draft.segmentId
            ]
        if draft.medicineReferenceId is not None:
            candidates = [
                (index, source)
                for index, source in candidates
                if source.medicine_reference_id == draft.medicineReferenceId
            ]
        if draft.referenceField is not None:
            candidates = [
                (index, source)
                for index, source in candidates
                if source.reference_field == draft.referenceField
            ]
        if not candidates:
            raise TranslationOutputError("citation_mismatch")
        source_index, source = candidates[0]
        unused = [(index, item) for index, item in unused if index != source_index]

        raw_translation = draft.quoteTranslation
        quote_translation = (
            raw_translation.strip()
            if isinstance(raw_translation, str) and raw_translation.strip()
            else None
        )
        if quote_translation is None:
            if source.quote_language == target_language:
                # A quote already in the target language is its own translation.
                quote_translation = source.quote
            elif source.segment_id is not None:
                # Clinician quotes must always appear with their translation (FEAT-007).
                raise TranslationOutputError("quote_translation_missing")
        prepared_by_index[source_index] = PreparedCitation(
            segment_id=source.segment_id,
            medicine_reference_id=source.medicine_reference_id,
            reference_field=source.reference_field,
            quote=source.quote,
            quote_translation=quote_translation,
            quote_language=source.quote_language,
            quote_start_seconds=source.quote_start_seconds,
        )
    if unused:
        raise TranslationOutputError("citation_coverage_mismatch")
    return tuple(
        prepared_by_index[index] for index in range(len(source_citations))
    )


def build_translated_statements(
    raw_output: dict[str, object],
    source_statements: tuple[SourceStatementSnapshot, ...],
    *,
    target_language: str,
) -> tuple[PreparedStatement, ...]:
    """Validate model output against the source explanation and prepare persistence rows."""
    try:
        output = TranslationOutput.model_validate(raw_output)
    except ValidationError:
        raise TranslationOutputError("malformed_output") from None
    if output.language is not None and output.language != target_language:
        raise TranslationOutputError("language_mismatch")
    if len(output.statements) != len(source_statements):
        raise TranslationOutputError("statement_count_mismatch")

    by_id = {statement.id: index for index, statement in enumerate(source_statements)}
    by_section_position = {
        (statement.section, statement.position): index
        for index, statement in enumerate(source_statements)
    }
    prepared_by_index: dict[int, PreparedStatement] = {}
    for draft_index, draft in enumerate(output.statements):
        source_index: int | None = None
        if draft.sourceStatementId is not None:
            source_index = by_id.get(draft.sourceStatementId)
        elif draft.section is not None and draft.position is not None:
            source_index = by_section_position.get((draft.section, draft.position))
        elif draft_index < len(source_statements):
            # Minimal outputs may rely on the supplied statement order.
            source_index = draft_index
        if source_index is None or source_index in prepared_by_index:
            raise TranslationOutputError("statement_mismatch")
        source = source_statements[source_index]
        if draft.section is not None and draft.section != source.section:
            raise TranslationOutputError("section_mismatch")
        if draft.position is not None and draft.position != source.position:
            raise TranslationOutputError("position_mismatch")
        text = draft.text.strip()
        if not text:
            raise TranslationOutputError("empty_statement_text")
        if _numbers(text) != _numbers(source.text) or _units(text) != _units(source.text):
            raise TranslationOutputError("dose_not_preserved")
        citations = _prepare_citations(
            list(draft.citations),
            source.citations,
            target_language=target_language,
        )
        prepared_by_index[source_index] = PreparedStatement(
            section=source.section,
            position=source.position,
            text=text,
            citations=citations,
        )
    if len(prepared_by_index) != len(source_statements):
        raise TranslationOutputError("statement_coverage_mismatch")
    return tuple(
        prepared_by_index[index] for index in range(len(source_statements))
    )
