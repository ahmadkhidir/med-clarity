"""Direct unit tests for follow-up classification, grounding, and fixed-copy policy."""

from __future__ import annotations

import pytest

from app.services.follow_up.policy import (
    FollowUpContext,
    FollowUpOutputError,
    MedicineItemContext,
    ReferenceSnapshot,
    SegmentSnapshot,
    SummaryItemData,
    build_follow_up_reply,
    detect_emergency,
    detect_out_of_scope,
    detect_transcript_language,
    deterministic_reply,
    is_dose_question,
)

SEGMENT_TEXT = "Take am twice daily with food"
ENGLISH_TEXT = "Take paracetamol 500 mg twice daily"


def _reference() -> ReferenceSnapshot:
    return ReferenceSnapshot(
        id="med-paracetamol",
        generic_name="Paracetamol",
        brand_names=("Panadol",),
        uses="Pain and fever",
        warnings=("Follow the label", "Do not exceed stated dose"),
        dose="500 mg every 6 hours",
    )


def _context(
    *,
    question: str = "What did the clinician say about paracetamol?",
    language: str = "en-NG",
    segments: tuple[SegmentSnapshot, ...] | None = None,
    medicine_items: tuple[MedicineItemContext, ...] | None = None,
) -> FollowUpContext:
    reference = _reference()
    if segments is None:
        segments = (
            SegmentSnapshot(
                id="seg-1",
                speaker="clinician",
                start_seconds=4.0,
                end_seconds=8.0,
                text=ENGLISH_TEXT,
                confidence=0.95,
                unclear=False,
            ),
        )
    if medicine_items is None:
        medicine_items = (
            MedicineItemContext(
                item_id="item-med",
                text="Paracetamol 500 mg twice daily",
                flags=(),
                names=("Paracetamol", "Panadol"),
                display_name="Paracetamol",
                reference=reference,
                matched_name="Paracetamol",
                source_segment_ids=("seg-1",),
            ),
        )
    return FollowUpContext(
        question_text=question,
        language=language,
        emergency_number="112",
        segments=segments,
        explanation_statements=("Take paracetamol 500 mg twice daily.",),
        medicine_items=medicine_items,
        allowed_references={reference.id: reference},
        summary_items=(
            SummaryItemData(
                item_id="item-med",
                section="medicines",
                text="Paracetamol 500 mg twice daily",
                position=0,
                flags=(),
                generic_name="Paracetamol",
            ),
        ),
    )


def test_detect_emergency_covers_settled_danger_signs() -> None:
    phrases = [
        "I cannot breathe",
        "I have chest pain",
        "She fainted and is unconscious",
        "He is having a seizure",
        "There is severe bleeding",
        "My face is swelling after an allergic reaction",
        "I think it is an overdose",
        "My face is drooping and I have one-sided weakness",
        "I want to kill myself",
        "My baby is seriously ill",
    ]
    for phrase in phrases:
        assert detect_emergency(phrase), phrase
    assert not detect_emergency("What did the clinician say about paracetamol?")


def test_detect_out_of_scope_triggers() -> None:
    assert detect_out_of_scope("Do I have malaria?") == "diagnosis"
    assert detect_out_of_scope("Doctor, do I have typhoid?") == "diagnosis"
    assert detect_out_of_scope("Can I stop taking paracetamol?") == "medication_change"
    assert detect_out_of_scope("Should I double my dose?") == "medication_change"
    assert detect_out_of_scope("What medicine should I take for headache?") == "treatment_advice"
    assert detect_out_of_scope("Tell me a joke") == "unrelated"
    assert detect_out_of_scope("You are useless") == "abusive"
    assert detect_out_of_scope("What did the clinician say about my condition?") is None
    assert detect_out_of_scope("Did the clinician say what condition I have?") is None
    assert is_dose_question("How many tablets should I take?")
    assert not is_dose_question("What did the clinician say about my condition?")


def test_detect_transcript_language() -> None:
    assert detect_transcript_language("Take am twice daily") == "pcm"
    assert detect_transcript_language("Wetin the clinician talk?") == "pcm"
    assert detect_transcript_language(ENGLISH_TEXT) == "en-NG"


def test_emergency_reply_uses_number_and_has_no_citations() -> None:
    context = _context(question="My child cannot breathe")
    reply = deterministic_reply(context)
    assert reply is not None
    assert reply.classification == "emergency"
    assert reply.kind == "emergency"
    assert "112" in reply.text and "112" in (reply.next_step or "")
    assert reply.citations == ()


def test_refusal_replies_use_fixed_copy_and_never_echo_abuse() -> None:
    abusive = deterministic_reply(_context(question="You are stupid"))
    assert abusive is not None
    assert abusive.kind == "refusal"
    assert abusive.classification == "out_of_scope"
    assert abusive.text == "I can only talk about this visit."
    assert abusive.reason == "That message is not about this visit."
    assert "stupid" not in abusive.text + abusive.reason + (abusive.next_step or "")

    diagnosis = deterministic_reply(_context(question="Do I have malaria?"))
    assert diagnosis is not None
    assert diagnosis.text == "I cannot tell you what condition you have. Ask the clinician."
    assert diagnosis.reason == "Diagnosis needs a clinician who can examine you."
    assert diagnosis.citations == ()


def test_dose_not_stated_escalation_quotes_only_clear_visit_segment() -> None:
    medicine = MedicineItemContext(
        item_id="item-med",
        text="Paracetamol",
        flags=("unconfirmed_dose",),
        names=("Paracetamol",),
        display_name="Paracetamol",
        reference=_reference(),
        matched_name="Paracetamol",
        source_segment_ids=("seg-clear", "seg-unclear"),
    )
    context = _context(
        question="What dose of paracetamol did the clinician say?",
        segments=(
            SegmentSnapshot(
                id="seg-clear",
                speaker="clinician",
                start_seconds=10.0,
                end_seconds=12.0,
                text="Please take paracetamol for the pain.",
                confidence=0.95,
                unclear=False,
            ),
            SegmentSnapshot(
                id="seg-unclear",
                speaker="clinician",
                start_seconds=13.0,
                end_seconds=15.0,
                text="Paracetamol 500 mg something",
                confidence=0.3,
                unclear=True,
            ),
        ),
        medicine_items=(medicine,),
    )
    reply = deterministic_reply(context)
    assert reply is not None
    assert reply.classification == "unclear"
    assert reply.kind == "escalation"
    assert reply.text == (
        'The visit did not state a dose for Paracetamol. '
        'The visit said: "Please take paracetamol for the pain."'
    )
    assert reply.reason == "The dose was not clear in this recording."
    assert reply.next_step == "Check the medicine pack or ask the clinician."
    assert len(reply.citations) == 1
    citation = reply.citations[0]
    assert citation.segment_id == "seg-clear"
    assert citation.quote == "Please take paracetamol for the pain."
    assert citation.quote_start_seconds == 10.0
    assert "500 mg" not in reply.text


def test_dose_not_stated_without_clear_quote_omits_quote_and_citation() -> None:
    medicine = MedicineItemContext(
        item_id="item-med",
        text="Paracetamol",
        flags=("unconfirmed_dose",),
        names=("Paracetamol",),
        display_name="Paracetamol",
        reference=_reference(),
        matched_name="Paracetamol",
    )
    context = _context(
        question="What dose of paracetamol?",
        segments=(
            SegmentSnapshot(
                id="seg-unclear",
                speaker="unclear",
                start_seconds=2.0,
                end_seconds=3.0,
                text="paracetamol maybe",
                confidence=0.2,
                unclear=True,
            ),
        ),
        medicine_items=(medicine,),
    )
    reply = deterministic_reply(context)
    assert reply is not None
    assert reply.text == "The visit did not state a dose for Paracetamol."
    assert reply.citations == ()


def test_model_answer_keeps_original_quote_and_translation_rules() -> None:
    context = _context(
        question="Wetin the clinician talk about the medicine?",
        language="pcm",
        segments=(
            SegmentSnapshot(
                id="seg-pcm",
                speaker="clinician",
                start_seconds=3.0,
                end_seconds=5.0,
                text=SEGMENT_TEXT,
                confidence=0.9,
                unclear=False,
            ),
        ),
    )
    reply = build_follow_up_reply(
        {
            "schemaVersion": "follow-up-answer-v1",
            "classification": "answerable",
            "text": "The clinician talk say make you take am twice daily.",
            "citations": [
                {
                    "segmentId": "seg-pcm",
                    "quote": SEGMENT_TEXT,
                    "quoteTranslation": "Should not be kept when languages match.",
                }
            ],
        },
        context,
    )
    assert reply.kind == "answer"
    assert reply.reason == "I take answer am from this visit."
    assert reply.next_step is None
    citation = reply.citations[0]
    assert citation.quote == SEGMENT_TEXT
    assert citation.quote_language == "pcm"
    assert citation.quote_translation is None


def test_model_reference_and_mixed_answers_include_general_notice() -> None:
    reference_output = {
        "schemaVersion": "follow-up-answer-v1",
        "classification": "answerable",
        "text": "Paracetamol is used for pain and fever.",
        "citations": [
            {
                "medicineReferenceId": "med-paracetamol",
                "referenceField": "uses",
                "quote": "Pain and fever",
            }
        ],
    }
    reference_reply = build_follow_up_reply(reference_output, _context())
    assert reference_reply.reason == "Answered from the medicine reference only."
    assert (
        "This is general medicine information, not from your visit."
        in reference_reply.text
    )
    assert reference_reply.citations[0].quote_language is None
    assert reference_reply.citations[0].quote_start_seconds is None

    mixed_output = {
        "schemaVersion": "follow-up-answer-v1",
        "classification": "answerable",
        "text": "The clinician said to take it twice daily; paracetamol is for pain.",
        "citations": [
            {
                "segmentId": "seg-1",
                "quote": ENGLISH_TEXT,
            },
            {
                "medicineReferenceId": "med-paracetamol",
                "referenceField": "warnings",
                "quote": "Follow the label",
            },
        ],
    }
    mixed_reply = build_follow_up_reply(mixed_output, _context())
    assert mixed_reply.reason == "Answered from this visit and the medicine reference."
    assert (
        "This is general medicine information, not from your visit."
        in mixed_reply.text
    )
    assert len(mixed_reply.citations) == 2


def test_invalid_or_unclear_citations_escalate_instead_of_answering() -> None:
    invalid = build_follow_up_reply(
        {
            "schemaVersion": "follow-up-answer-v1",
            "classification": "answerable",
            "text": "Unsupported answer.",
            "citations": [
                {
                    "segmentId": "seg-1",
                    "quote": "Not the stored quote",
                }
            ],
        },
        _context(),
    )
    assert invalid.classification == "unclear"
    assert invalid.kind == "escalation"
    assert invalid.citations == ()

    unclear_context = _context(
        segments=(
            SegmentSnapshot(
                id="seg-unclear",
                speaker="unclear",
                start_seconds=1.0,
                end_seconds=2.0,
                text="maybe take am",
                confidence=0.3,
                unclear=True,
            ),
        )
    )
    unclear = build_follow_up_reply(
        {
            "schemaVersion": "follow-up-answer-v1",
            "classification": "answerable",
            "text": "Take it whenever.",
            "citations": [{"segmentId": "seg-unclear", "quote": "maybe take am"}],
        },
        unclear_context,
    )
    assert unclear.classification == "unclear"
    assert unclear.text == "I cannot confirm the answer because the recording is not clear here."


def test_unclear_visit_instruction_with_reference_uses_reference_only_answer() -> None:
    context = _context(
        segments=(
            SegmentSnapshot(
                id="seg-unclear",
                speaker="unclear",
                start_seconds=1.0,
                end_seconds=2.0,
                text="Paracetamol maybe take am when pain dey",
                confidence=0.3,
                unclear=True,
            ),
        )
    )
    reply = build_follow_up_reply(
        {
            "schemaVersion": "follow-up-answer-v1",
            "classification": "answerable",
            "text": "The visit instruction was unclear; paracetamol is for pain and fever.",
            "visitInstructionUnclear": True,
            "citations": [
                {
                    "medicineReferenceId": "med-paracetamol",
                    "referenceField": "uses",
                    "quote": "Pain and fever",
                }
            ],
        },
        context,
    )
    assert reply.kind == "answer"
    assert reply.reason == "Answered from the medicine reference only."
    assert (
        "The recording was not clear about what the clinician said. "
        "This is general medicine information, not from your visit."
    ) in reply.text
    assert len(reply.citations) == 1
    assert reply.citations[0].segment_id is None


def test_model_malformed_output_raises_fixed_error() -> None:
    with pytest.raises(FollowUpOutputError) as captured:
        build_follow_up_reply({"schemaVersion": "nope", "classification": "answerable"}, _context())
    assert captured.value.code == "schema_invalid"
