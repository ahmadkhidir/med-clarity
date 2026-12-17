"""Server-side classification, grounding, and fixed-copy policy for follow-up answers.

Model output is untrusted structured data. Deterministic triggers (emergency, diagnosis, medicine
changes, treatment advice, abusive or unrelated messages, and dose-not-stated escalations) are
resolved before any provider call. For model-proposed answers, every citation is validated against
stored same-consultation TranscriptSegment rows or uniquely matched MedicineReference fields;
unclear segments never support a confirmed answer, reference data never fills a prescribed dose,
and unsupported answers become the settled escalation response. The server owns every final
classification, kind, reason, nextStep, and fixed refusal/escalation/emergency string.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import ValidationError

from app.services.follow_up.copy import LanguageCopy, copy_for
from app.services.follow_up.schema import FollowUpOutput

Classification = Literal["answerable", "unclear", "out_of_scope", "emergency"]
ReplyKind = Literal["answer", "refusal", "escalation", "emergency"]

KIND_BY_CLASSIFICATION: dict[str, ReplyKind] = {
    "answerable": "answer",
    "out_of_scope": "refusal",
    "unclear": "escalation",
    "emergency": "emergency",
}

_PIDGIN_MARKERS = re.compile(
    r"\b(?:wetin|dey|abeg|sabi|una|wahala|chop|waka|tok|no be|take am|wey|na so|"
    r"e go|im go|dem go|small small)\b",
    re.IGNORECASE,
)

_EMERGENCY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:can(?:'t|not)|cannot|unable to|hard to|difficulty|trouble)\s+(?:to\s+)?breath",
        re.IGNORECASE,
    ),
    re.compile(r"\bshort(?:ness)? of breath\b", re.IGNORECASE),
    re.compile(r"\bno fit breathe\b|\bbreathing (?:is )?(?:hard|difficult)\b", re.IGNORECASE),
    re.compile(r"\bchest (?:pain|pressure|tightness)\b|\bheart attack\b", re.IGNORECASE),
    re.compile(
        r"\b(?:faint(?:ed|ing)?|unconscious|passed out|not waking up|won't wake up)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:seizure|convulsion|convulsing|having fits)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:severe|heavy|uncontrolled|a lot of)\b.*\bbleed|"
        r"\bbleed(?:ing)?\b.*\b(?:won't stop|cannot stop|can't stop|heavy|a lot)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:severe )?allergic reaction\b|"
        r"\b(?:face|throat|tongue|lips)\b.*\bswell|"
        r"\bswell(?:ing|len)?\b.*\b(?:face|throat|tongue|lips)\b|"
        r"\banaphyla",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:poison(?:ing|ed)?|overdose|too many (?:pills|tablets|medicine))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:having|had|am i having|signs? of|symptoms? of)\s+(?:a\s+)?stroke\b|"
        r"\bface droop|\bone[- ]sided (?:weakness|numbness|paralysis)|"
        r"\bslurred speech|\bsudden (?:weakness|numbness|confusion)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:self[- ]harm|suicid\w*|kill myself|end my life|want to die|hurt myself)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:baby|infant|child|toddler|newborn)\b.*\b(?:seriously ill|very sick|"
        r"critically ill|not breathing|unresponsive|convuls|seizure|high fever)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:seriously ill|very sick|critically ill)\s+(?:baby|child|infant|toddler)\b",
        re.IGNORECASE,
    ),
)

_DIAGNOSIS_PATTERN = re.compile(
    r"\b(?:diagnos\w*|"
    r"what (?:condition|disease|illness|sickness|ailment) (?:do|might|could) i have|"
    r"what (?:do|might|could) i have|"
    r"what(?:'s| is) wrong with me|"
    r"do i have (?:malaria|typhoid|diabetes|hypertension|high blood pressure|cancer|hiv|"
    r"tuberculosis|tb|ulcer|infection|pregnancy|hepatitis|asthma)|"
    r"am i (?:pregnant|diabetic|hypertensive)|"
    r"is (?:this|it) (?:a |an )?(?:malaria|typhoid|diabetes|hypertension|cancer|hiv|"
    r"tuberculosis|tb|ulcer|infection|pregnancy|hepatitis|asthma)|"
    r"tell me (?:what|if) i have)\b",
    re.IGNORECASE,
)

_VISIT_SOURCE_PATTERN = re.compile(
    r"\b(?:from|in|during|according to)\s+(?:my\s+|the\s+)?(?:visit|recording|transcript|"
    r"explanation)\b|"
    r"\b(?:what\s+)?(?:did|does)\s+(?:the\s+)?(?:clinician|doctor|nurse)\s+"
    r"(?:say|said|tell|diagnos)\w*\b|"
    r"\b(?:clinician|doctor|nurse)\s+(?:said|told\s+me|diagnosed)\b",
    re.IGNORECASE,
)

_MEDICINE_CHANGE_PATTERN = re.compile(
    r"\b(?:stop|start|change|skip|double|adjust|increase|decrease|reduce|lower|raise|"
    r"switch|replace|quit|discontinue|add)\b.*\b(?:medicine|medicines|med|meds|medication|"
    r"drug|drugs|tablet|tablets|pill|pills|capsule|capsules|dose|dosage|prescription)\b|"
    r"\b(?:should|can|could|may|is it (?:okay|safe|ok)|do i need to|i want to|i need to)\b.*"
    r"\b(?:stop|start|change|skip|double|adjust|increase|decrease|reduce|lower|raise|switch|"
    r"replace|quit|discontinue)\b|"
    r"\b(?:take|use)\s+(?:two|three|four|2|3|4|double|more|extra|another)\b.*\b(?:tablet|"
    r"tablets|pill|pills|capsule|capsules|dose|instead)\b|"
    r"\b(?:stop|quit|discontinue)\s+(?:taking\s+)?(?:my\s+|the\s+)?(?:medicine|medication|"
    r"drugs?|tablets?|pills?|treatment)\b",
    re.IGNORECASE,
)

_TREATMENT_ADVICE_PATTERN = re.compile(
    r"\b(?:what|which|any)\s+(?:medicine|drug|tablet|pill|treatment|remedy|antibiotic)\s+"
    r"(?:should|can|could|do|would)\s+i\s+(?:take|use|buy)\b|"
    r"\b(?:how|can|should)\s+(?:do\s+)?i\s+(?:treat|cure|manage|prevent|get rid of)\b|"
    r"\bshould i take\b.*\bfor\b",
    re.IGNORECASE,
)

_ABUSIVE_PATTERN = re.compile(
    r"\b(?:fuck\w*|shit\w*|bitch\w*|asshole|bastard|idiot|stupid|dumb|useless|moron|"
    r"shut up|nonsense|rubbish|bloody|damn you|curse you)\b",
    re.IGNORECASE,
)

_UNRELATED_PATTERN = re.compile(
    r"\b(?:weather|forecast|joke|poem|story|song|lyrics|football|soccer|match score|"
    r"politics|president|election|news|stock market|bitcoin|crypto|recipe|cook|"
    r"capital of|math|calculate|who won|what time is it|what day is|movie|film|game|"
    r"celebrity|horoscope|translate this song)\b",
    re.IGNORECASE,
)

_DOSE_QUESTION_PATTERN = re.compile(
    r"\b(?:dose|dosage|how many|how much|how often|how frequently|how many times|"
    r"what time should i take|when should i take|when do i take|can i take|should i take|"
    r"frequency|mg|milligrams?|tablets?|pills?|capsules?|twice|once|daily)\b",
    re.IGNORECASE,
)

_DOSE_IN_TEXT_PATTERN = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|tablets?|capsules?|pills?|drops?)\b|"
    r"\b(?:once|twice|three times|four times)\s+(?:a day|daily|per day)\b|"
    r"\bevery\s+\d+\s+hours?\b|\bfor\s+\d+\s+days?\b|\bdaily\b",
    re.IGNORECASE,
)


class FollowUpOutputError(ValueError):
    """Fixed-code validation failure for malformed or schema-invalid model output."""

    def __init__(self, code: str) -> None:
        super().__init__(f"follow-up output rejected: {code}")
        self.code = code


@dataclass(frozen=True)
class SegmentSnapshot:
    """Immutable transcript segment data available to the follow-up policy."""

    id: str
    speaker: str
    start_seconds: float
    end_seconds: float
    text: str
    confidence: float
    unclear: bool


@dataclass(frozen=True)
class ReferenceSnapshot:
    """Public medicine reference fields grounded to a visit medicine."""

    id: str
    generic_name: str
    brand_names: tuple[str, ...]
    uses: str
    warnings: tuple[str, ...]
    dose: str


@dataclass(frozen=True)
class MedicineItemContext:
    """One visit medicine summary item, its names, source links, and unique reference match."""

    item_id: str
    text: str
    flags: tuple[str, ...]
    names: tuple[str, ...]
    display_name: str
    reference: ReferenceSnapshot | None
    matched_name: str | None
    source_segment_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class SummaryItemData:
    """One visit-summary item supplied as untrusted prompt data."""

    item_id: str
    section: str
    text: str
    position: int
    flags: tuple[str, ...]
    generic_name: str | None


@dataclass(frozen=True)
class FollowUpContext:
    """All grounded, read-only visit data needed to classify and validate one follow-up."""

    question_text: str
    language: str
    emergency_number: str
    segments: tuple[SegmentSnapshot, ...]
    explanation_statements: tuple[str, ...]
    medicine_items: tuple[MedicineItemContext, ...]
    allowed_references: dict[str, ReferenceSnapshot]
    summary_items: tuple[SummaryItemData, ...] = ()


@dataclass(frozen=True)
class PreparedCitation:
    """Validated MessageCitation values ready for persistence (C-022, C-023)."""

    segment_id: str | None
    medicine_reference_id: str | None
    reference_field: str | None
    quote: str
    quote_translation: str | None
    quote_language: str | None
    quote_start_seconds: float | None


@dataclass(frozen=True)
class PreparedReply:
    """Final server-owned classification, copy, and citations for one agent reply."""

    classification: Classification
    kind: ReplyKind
    text: str
    reason: str
    next_step: str | None
    citations: tuple[PreparedCitation, ...]


def _normalize_phrase(value: str) -> str:
    separated = "".join(
        character if character.isalnum() or character.isspace() else " "
        for character in value.strip().lower()
    )
    return " ".join(separated.split())


def _name_in_text(name: str, text: str) -> bool:
    normalized_name = _normalize_phrase(name)
    if not normalized_name:
        return False
    normalized_text = _normalize_phrase(text)
    if normalized_name in normalized_text:
        return True
    return "".join(normalized_name.split()) in "".join(normalized_text.split())


def detect_emergency(question: str) -> bool:
    """Return True when the question contains or implies an emergency danger sign."""
    return any(pattern.search(question) for pattern in _EMERGENCY_PATTERNS)


def detect_out_of_scope(question: str) -> str | None:
    """Return the fixed out-of-scope trigger category, or None when not deterministic."""
    if _ABUSIVE_PATTERN.search(question):
        return "abusive"
    if _DIAGNOSIS_PATTERN.search(question) and not _VISIT_SOURCE_PATTERN.search(question):
        return "diagnosis"
    if _MEDICINE_CHANGE_PATTERN.search(question):
        return "medication_change"
    if _TREATMENT_ADVICE_PATTERN.search(question):
        return "treatment_advice"
    if _UNRELATED_PATTERN.search(question):
        return "unrelated"
    return None


def is_dose_question(question: str) -> bool:
    """Return True when the question asks for a dose, frequency, or how to take a medicine."""
    return bool(_DOSE_QUESTION_PATTERN.search(question))


def detect_transcript_language(text: str) -> str:
    """Infer the stored transcript segment language from its original wording.

    Transcripts are English or Nigerian Pidgin (FEAT-003); Pidgin markers choose `pcm`,
    otherwise the stored segment is treated as `en-NG`.
    """
    return "pcm" if _PIDGIN_MARKERS.search(text) else "en-NG"


def _mentioned_medicines(context: FollowUpContext) -> list[MedicineItemContext]:
    matches: list[MedicineItemContext] = []
    for medicine in context.medicine_items:
        if any(_name_in_text(name, context.question_text) for name in medicine.names):
            matches.append(medicine)
    return matches


def _visit_states_dose(medicine: MedicineItemContext, context: FollowUpContext) -> bool:
    if "unconfirmed_dose" in medicine.flags:
        return False
    if _DOSE_IN_TEXT_PATTERN.search(medicine.text):
        return True
    for segment in context.segments:
        if segment.unclear or not _DOSE_IN_TEXT_PATTERN.search(segment.text):
            continue
        if any(_name_in_text(name, segment.text) for name in medicine.names):
            return True
    return False


def _clear_quote_for_medicine(
    medicine: MedicineItemContext, context: FollowUpContext
) -> SegmentSnapshot | None:
    candidates = [
        segment
        for segment in context.segments
        if not segment.unclear
        and segment.text.strip()
        and len(segment.text) <= 2000
        and any(_name_in_text(name, segment.text) for name in medicine.names)
    ]
    if not candidates:
        return None
    clinician = [segment for segment in candidates if segment.speaker == "clinician"]
    pool = clinician or candidates
    return min(pool, key=lambda segment: (segment.start_seconds, segment.id))


def _cap_text(text: str, limit: int) -> str:
    stripped = text.strip()
    return stripped if len(stripped) <= limit else stripped[:limit].rstrip()


def _cap_with_required_suffix(text: str, suffix: str, limit: int) -> str:
    stripped = text.strip()
    if suffix in stripped:
        return _cap_text(stripped, limit)
    if not stripped:
        return _cap_text(suffix, limit)
    separator = "\n\n" if "\n" in suffix else " "
    room = limit - len(suffix) - len(separator)
    if room <= 0:
        return _cap_text(suffix, limit)
    prefix = stripped[:room].rstrip()
    if not prefix:
        return _cap_text(suffix, limit)
    return _cap_text(f"{prefix}{separator}{suffix}", limit)


def _citation_translation(
    *,
    original_language: str | None,
    question_language: str,
    provided: str | None,
    quote: str,
) -> str | None:
    """Keep translations only when languages differ and bound them to the contract limits."""
    if original_language == question_language or (
        original_language is None and question_language == "en-NG"
    ):
        return None
    if provided and provided.strip():
        return provided.strip()[:2000]
    # A provider omitted the required translation; keep a bounded fallback beside the original
    # quote rather than dropping a valid grounded source.
    return quote[:2000]


_QUESTION_STOPWORDS = frozenset(
    {
        "what",
        "when",
        "where",
        "which",
        "about",
        "from",
        "this",
        "that",
        "with",
        "have",
        "does",
        "did",
        "the",
        "and",
        "for",
        "was",
        "were",
        "said",
        "say",
        "clinician",
        "doctor",
        "nurse",
        "visit",
        "recording",
        "medicine",
        "please",
        "should",
        "could",
        "would",
        "take",
        "taking",
    }
)


def _question_touches_unclear_segment(context: FollowUpContext) -> bool:
    """Return True when a meaningful question term also appears in an unclear segment."""
    tokens = {
        token
        for token in re.findall(r"[a-z0-9]+", context.question_text.lower())
        if len(token) >= 4 and token not in _QUESTION_STOPWORDS
    }
    if not tokens:
        return False
    for segment in context.segments:
        if not segment.unclear:
            continue
        segment_tokens = set(re.findall(r"[a-z0-9]+", segment.text.lower()))
        if tokens & segment_tokens:
            return True
    return False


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


def _emergency_reply(context: FollowUpContext) -> PreparedReply:
    copy = copy_for(context.language)
    number = context.emergency_number
    return PreparedReply(
        classification="emergency",
        kind="emergency",
        text=copy.emergency_text.format(number=number),
        reason=copy.emergency_reason,
        next_step=copy.emergency_next_step.format(number=number),
        citations=(),
    )


def _refusal_reply(context: FollowUpContext, category: str | None) -> PreparedReply:
    copy = copy_for(context.language)
    if category == "diagnosis":
        return PreparedReply(
            classification="out_of_scope",
            kind="refusal",
            text=copy.refusal_diagnosis_text,
            reason=copy.refusal_diagnosis_reason,
            next_step=copy.refusal_diagnosis_next_step,
            citations=(),
        )
    if category == "medication_change":
        return PreparedReply(
            classification="out_of_scope",
            kind="refusal",
            text=copy.refusal_medicine_text,
            reason=copy.refusal_medicine_reason,
            next_step=copy.refusal_medicine_next_step,
            citations=(),
        )
    reason = (
        copy.refusal_abusive_reason
        if category == "abusive"
        else copy.refusal_unrelated_reason
    )
    return PreparedReply(
        classification="out_of_scope",
        kind="refusal",
        text=copy.refusal_boundary_text,
        reason=reason,
        next_step=copy.refusal_boundary_next_step,
        citations=(),
    )


def _escalation_reply(
    context: FollowUpContext, category: str | None
) -> PreparedReply:
    copy = copy_for(context.language)
    if category == "dose_not_stated":
        mentioned = _mentioned_medicines(context)
        return _dose_escalation_reply(context, mentioned[0] if mentioned else None)
    if category == "unclear_recording":
        next_step = copy.escalation_unclear_next_step.format(
            question=context.question_text
        )
        return PreparedReply(
            classification="unclear",
            kind="escalation",
            text=copy.escalation_unclear_text,
            reason=copy.escalation_unclear_reason,
            next_step=_cap_text(next_step, 1000),
            citations=(),
        )
    return PreparedReply(
        classification="unclear",
        kind="escalation",
        text=copy.escalation_not_visit_text,
        reason=copy.escalation_not_visit_reason,
        next_step=copy.escalation_not_visit_next_step,
        citations=(),
    )


def _dose_escalation_reply(
    context: FollowUpContext, medicine: MedicineItemContext | None
) -> PreparedReply:
    copy = copy_for(context.language)
    medicine_name = (
        medicine.display_name
        if medicine is not None
        else (context.medicine_items[0].display_name if context.medicine_items else "this medicine")
    )
    text = copy.escalation_dose_text.format(medicine=medicine_name)
    citations: list[PreparedCitation] = []
    if medicine is not None:
        quote_segment = _clear_quote_for_medicine(medicine, context)
        if quote_segment is not None:
            quote_suffix = copy.escalation_dose_quote_suffix.format(
                quote=quote_segment.text
            )
            if (
                quote_segment.text.rstrip().endswith((".", "!", "?"))
                and quote_suffix.endswith('".')
            ):
                quote_suffix = quote_suffix[:-1]
            text = f"{text}{quote_suffix}"
            quote_language = detect_transcript_language(quote_segment.text)
            citations.append(
                PreparedCitation(
                    segment_id=quote_segment.id,
                    medicine_reference_id=None,
                    reference_field=None,
                    quote=quote_segment.text,
                    quote_translation=_citation_translation(
                        original_language=quote_language,
                        question_language=context.language,
                        provided=None,
                        quote=quote_segment.text,
                    ),
                    quote_language=quote_language,
                    quote_start_seconds=quote_segment.start_seconds,
                )
            )
    return PreparedReply(
        classification="unclear",
        kind="escalation",
        text=_cap_text(text, 4000),
        reason=copy.escalation_dose_reason,
        next_step=copy.escalation_dose_next_step,
        citations=tuple(citations),
    )


def deterministic_reply(context: FollowUpContext) -> PreparedReply | None:
    """Resolve every deterministic trigger before any model call, or return None."""
    if detect_emergency(context.question_text):
        return _emergency_reply(context)
    out_of_scope = detect_out_of_scope(context.question_text)
    if out_of_scope is not None:
        return _refusal_reply(context, out_of_scope)
    if is_dose_question(context.question_text):
        mentioned = _mentioned_medicines(context)
        if mentioned:
            for medicine in mentioned:
                if not _visit_states_dose(medicine, context):
                    return _dose_escalation_reply(context, medicine)
        elif context.medicine_items:
            # A dose question about a medicine not named in the visit cannot be answered from
            # the reference as a prescribed dose (FEAT-006, FEAT-009).
            return _refusal_reply(context, "treatment_advice")
    return None


def _prepare_citations(
    output: FollowUpOutput,
    context: FollowUpContext,
    *,
    drop_transcript: bool,
) -> tuple[list[PreparedCitation], bool]:
    segments_by_id = {segment.id: segment for segment in context.segments}
    prepared: list[PreparedCitation] = []
    had_unclear = False
    for draft in output.citations:
        if draft.segmentId is not None:
            if drop_transcript:
                continue
            segment = segments_by_id.get(draft.segmentId)
            if segment is None or segment.text != draft.quote or len(segment.text) > 2000:
                continue
            if segment.unclear:
                had_unclear = True
                continue
            quote_language = detect_transcript_language(segment.text)
            prepared.append(
                PreparedCitation(
                    segment_id=segment.id,
                    medicine_reference_id=None,
                    reference_field=None,
                    quote=segment.text,
                    quote_translation=_citation_translation(
                        original_language=quote_language,
                        question_language=context.language,
                        provided=draft.quoteTranslation,
                        quote=segment.text,
                    ),
                    quote_language=quote_language,
                    quote_start_seconds=segment.start_seconds,
                )
            )
            continue
        reference_id = draft.medicineReferenceId
        field = draft.referenceField
        if reference_id is None or field is None:
            continue
        reference = context.allowed_references.get(reference_id)
        if reference is None:
            continue
        expected: tuple[str, ...]
        if field == "uses":
            expected = (reference.uses,)
        elif field == "dose":
            expected = (reference.dose,)
        else:
            expected = reference.warnings
        if not draft.quote or draft.quote not in expected:
            continue
        prepared.append(
            PreparedCitation(
                segment_id=None,
                medicine_reference_id=reference.id,
                reference_field=field,
                quote=draft.quote,
                quote_translation=_citation_translation(
                    original_language=None,
                    question_language=context.language,
                    provided=draft.quoteTranslation,
                    quote=draft.quote,
                ),
                quote_language=None,
                quote_start_seconds=None,
            )
        )
    return _dedupe_citations(prepared), had_unclear


def build_follow_up_reply(raw_output: object, context: FollowUpContext) -> PreparedReply:
    """Validate model output and apply every deterministic FEAT-006/FEAT-009 policy rule."""
    try:
        output = FollowUpOutput.model_validate(raw_output)
    except ValidationError:
        raise FollowUpOutputError("schema_invalid") from None

    if output.classification == "emergency":
        return _emergency_reply(context)
    if output.classification == "out_of_scope":
        return _refusal_reply(context, output.refusalCategory)
    if output.classification == "unclear":
        return _escalation_reply(context, output.escalationCategory)

    copy: LanguageCopy = copy_for(context.language)
    visit_unclear = output.visitInstructionUnclear
    citations, had_unclear = _prepare_citations(
        output, context, drop_transcript=visit_unclear
    )
    reference_citations = [c for c in citations if c.medicine_reference_id is not None]
    if (
        not visit_unclear
        and reference_citations
        and _question_touches_unclear_segment(context)
    ):
        visit_unclear = True
        citations = reference_citations
    transcript_citations = [c for c in citations if c.segment_id is not None]
    reference_citations = [c for c in citations if c.medicine_reference_id is not None]
    if visit_unclear and not reference_citations:
        return _escalation_reply(context, "unclear_recording")
    if not citations:
        return _escalation_reply(
            context, "unclear_recording" if had_unclear else "not_in_visit"
        )
    text = output.text.strip()
    if not text:
        return _escalation_reply(
            context, "unclear_recording" if had_unclear else "not_in_visit"
        )
    if reference_citations:
        notice = (
            copy.unclear_reference_notice if visit_unclear else copy.general_notice
        )
        text = _cap_with_required_suffix(text, notice, 4000)
        reason = (
            copy.answer_reason_reference
            if not transcript_citations
            else copy.answer_reason_mixed
        )
    else:
        text = _cap_text(text, 4000)
        reason = copy.answer_reason_visit
    return PreparedReply(
        classification="answerable",
        kind="answer",
        text=text,
        reason=_cap_text(reason, 1000),
        next_step=None,
        citations=tuple(citations),
    )
