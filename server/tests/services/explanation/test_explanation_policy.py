"""Explanation schema, grounding, citation, flag, and rendering policy tests (FEAT-005, NFR-026)."""

from __future__ import annotations

import pytest

from app.services.explanation.policy import (
    AMBIGUITY_TEXT,
    INCOMPLETE_ENDING_TEXT,
    RESULT_NOT_IN_VISIT_TEXT,
    SIMILAR_MEDICINE_TEXT,
    UNCONFIRMED_DOSE_TEXT,
    UNVERIFIED_MEDICINE_TEXT,
    ExplanationOutputError,
    MatchedReferenceSnapshot,
    MedicineReferenceSnapshot,
    SummaryItemSnapshot,
    SummarySourceSnapshot,
    TranscriptSegmentSnapshot,
    build_prepared_statements,
)
from app.services.explanation.schema import EXPLANATION_SCHEMA_VERSION, ExplanationOutput


def _seg(
    segment_id: str,
    text: str,
    *,
    start: float = 0.0,
    end: float | None = None,
    speaker: str = "clinician",
    confidence: float = 0.95,
    unclear: bool = False,
) -> TranscriptSegmentSnapshot:
    return TranscriptSegmentSnapshot(
        id=segment_id,
        speaker=speaker,
        start_seconds=start,
        end_seconds=start + 2.0 if end is None else end,
        text=text,
        confidence=confidence,
        unclear=unclear,
    )


def _item(
    item_id: str,
    section: str,
    text: str,
    *,
    segment_id: str,
    flags: tuple[str, ...] = (),
    generic_name: str | None = None,
    position: int = 0,
    quote: str | None = None,
) -> SummaryItemSnapshot:
    return SummaryItemSnapshot(
        id=item_id,
        section=section,
        text=text,
        position=position,
        flags=flags,
        generic_name=generic_name,
        sources=(SummarySourceSnapshot(segment_id=segment_id, quote=quote or text),),
    )


def _reference(
    reference_id: str = "med-paracetamol",
    *,
    generic_name: str = "Paracetamol",
    brand_names: tuple[str, ...] = ("Panadol",),
    uses: str = "Pain and fever",
    warnings: tuple[str, ...] = ("Follow the label", "Keep away from children"),
    dose: str = "As directed",
) -> MedicineReferenceSnapshot:
    return MedicineReferenceSnapshot(
        id=reference_id,
        generic_name=generic_name,
        brand_names=brand_names,
        uses=uses,
        warnings=warnings,
        dose=dose,
    )


def _matched(
    reference: MedicineReferenceSnapshot,
    *,
    matched_name: str = "Panadol",
    matched_as: str = "brand",
) -> MatchedReferenceSnapshot:
    return MatchedReferenceSnapshot(
        reference=reference,
        matched_name=matched_name,
        matched_as=matched_as,  # type: ignore[arg-type]
    )


def _statement(
    section: str,
    text: str,
    item_ids: list[str],
    citations: list[dict[str, object]],
) -> dict[str, object]:
    return {
        "section": section,
        "text": text,
        "summaryItemIds": item_ids,
        "citations": citations,
    }


def _output(statements: list[dict[str, object]]) -> dict[str, object]:
    return {"schemaVersion": "visit-explanation-v1", "statements": statements}


def test_schema_validation_rejects_bad_shapes_version_and_unknown_fields() -> None:
    segments = [_seg("seg-1", "Take Panadol.")]
    items = [_item("item-1", "medicines", "Panadol", segment_id="seg-1")]
    invalid: list[object] = [
        None,
        [],
        {"schemaVersion": "visit-explanation-v2", "statements": []},
        {"schemaVersion": "visit-explanation-v1", "statements": [], "extra": True},
        {"schemaVersion": "visit-explanation-v1", "statements": "wrong"},
        _output(
            [
                _statement(
                    "unknown",
                    "x",
                    ["item-1"],
                    [{"segmentId": "seg-1", "quote": "Take Panadol."}],
                )
            ]
        ),
        _output(
            [
                _statement(
                    "medicines",
                    "x",
                    [],
                    [{"segmentId": "seg-1", "quote": "Take Panadol."}],
                )
            ]
        ),
        _output([_statement("medicines", "x", ["item-1"], [])]),
        _output(
            [
                _statement(
                    "medicines",
                    "x",
                    ["item-1"],
                    [
                        {
                            "segmentId": "seg-1",
                            "quote": "Take Panadol.",
                            "medicineReferenceId": "med-paracetamol",
                            "referenceField": "uses",
                        }
                    ],
                )
            ]
        ),
        _output(
            [
                _statement(
                    "medicines",
                    "x",
                    ["item-1"],
                    [
                        {
                            "segmentId": "seg-1",
                            "quote": "Take Panadol.",
                            "referenceField": "uses",
                        }
                    ],
                )
            ]
        ),
        _output(
            [
                _statement(
                    "medicines",
                    "x",
                    ["item-1"],
                    [{"segmentId": "seg-1"}],
                )
            ]
        ),
    ]
    for raw in invalid:
        with pytest.raises(ExplanationOutputError) as raised:
            build_prepared_statements(
                raw,
                summary_items=items,
                transcript=segments,
                matched_references={},
            )
        assert raised.value.code == "schema_invalid"


def test_schema_version_minor_variants_normalize_to_current_version() -> None:
    # FEAT-005, NFR-026 (#147): sibling of the extraction fix; the pinned model
    # returned integer 1 / "1.0" variants live instead of the canonical string.
    for variant in (1, 1.0, "1", "1.0", "v1", " visit-explanation-v1 ", "visit_explanation_v1"):
        output = ExplanationOutput.model_validate({"schemaVersion": variant, "statements": []})
        assert output.schemaVersion == EXPLANATION_SCHEMA_VERSION

    alias_output = ExplanationOutput.model_validate({"schema_version": 1, "statements": []})
    assert alias_output.schemaVersion == EXPLANATION_SCHEMA_VERSION

    segments = [_seg("seg-1", "Take Panadol.")]
    items = [_item("item-1", "medicines", "Panadol", segment_id="seg-1")]
    raw = _output(
        [
            _statement(
                "medicines",
                "Take Panadol.",
                ["item-1"],
                [{"segmentId": "seg-1", "quote": "Take Panadol."}],
            )
        ]
    )
    raw["schemaVersion"] = 1
    prepared = build_prepared_statements(
        raw, summary_items=items, transcript=segments, matched_references={}
    )
    assert [statement.text for statement in prepared] == ["Take Panadol."]


def test_schema_version_other_values_stay_rejected() -> None:
    segments = [_seg("seg-1", "Take Panadol.")]
    items = [_item("item-1", "medicines", "Panadol", segment_id="seg-1")]
    for variant in (2, 0, 1.5, True, None, "2", "v2", "visit-explanation-v2", "wrong"):
        with pytest.raises(ExplanationOutputError) as exc_info:
            build_prepared_statements(
                {"schemaVersion": variant, "statements": []},
                summary_items=items,
                transcript=segments,
                matched_references={},
            )
        assert exc_info.value.code == "schema_invalid"


def test_transcript_citation_requires_exact_verbatim_quote_and_exact_start_time() -> None:
    segments = [
        _seg("seg-1", "Take Panadol twice daily.", start=42.0),
        _seg("seg-2", "Drink water.", start=50.0),
    ]
    items = [_item("item-1", "medicines", "Panadol twice daily", segment_id="seg-1")]
    output = _output(
        [
            _statement(
                "medicines",
                "Take Panadol twice daily.",
                ["item-1"],
                [{"segmentId": "seg-1", "quote": "Take Panadol twice daily."}],
            ),
            _statement(
                "medicines",
                "Take Panadol as needed.",
                ["item-1"],
                [{"segmentId": "seg-1", "quote": "Take Panadol"}],
            ),
            _statement(
                "medicines",
                "Missing segment statement.",
                ["item-1"],
                [{"segmentId": "seg-other", "quote": "Take Panadol twice daily."}],
            ),
            _statement(
                "medicines",
                "Unknown summary item statement.",
                ["item-unknown"],
                [{"segmentId": "seg-1", "quote": "Take Panadol twice daily."}],
            ),
        ]
    )
    prepared = build_prepared_statements(
        output,
        summary_items=items,
        transcript=segments,
        matched_references={},
    )
    assert len(prepared) == 1
    statement = prepared[0]
    assert statement.text == "Take Panadol twice daily."
    assert len(statement.citations) == 1
    citation = statement.citations[0]
    assert citation.segment_id == "seg-1"
    assert citation.quote == "Take Panadol twice daily."
    assert citation.quote_start_seconds == 42.0
    assert citation.quote_language == "en-NG"
    assert citation.medicine_reference_id is None
    assert citation.reference_field is None


def test_medicine_reference_citation_requires_matched_reference_and_exact_field_text() -> None:
    reference = _reference()
    segments = [_seg("seg-1", "Take Panadol twice daily.")]
    items = [
        _item(
            "item-1",
            "medicines",
            "Panadol twice daily",
            segment_id="seg-1",
            generic_name="Paracetamol",
        )
    ]
    matched = {"item-1": _matched(reference)}
    output = _output(
        [
            _statement(
                "medicines",
                "Panadol (generic: Paracetamol) is for pain and fever.",
                ["item-1"],
                [
                    {
                        "medicineReferenceId": "med-paracetamol",
                        "referenceField": "uses",
                        "quote": "Pain and fever",
                    }
                ],
            ),
            _statement(
                "medicines",
                "Keep away from children.",
                ["item-1"],
                [
                    {
                        "medicineReferenceId": "med-paracetamol",
                        "referenceField": "warnings",
                        "quote": "Keep away from children",
                    }
                ],
            ),
            _statement(
                "medicines",
                "Bad field text.",
                ["item-1"],
                [
                    {
                        "medicineReferenceId": "med-paracetamol",
                        "referenceField": "uses",
                        "quote": "Pain",
                    }
                ],
            ),
            _statement(
                "medicines",
                "Wrong reference.",
                ["item-1"],
                [
                    {
                        "medicineReferenceId": "med-other",
                        "referenceField": "uses",
                        "quote": "Pain and fever",
                    }
                ],
            ),
        ]
    )
    prepared = build_prepared_statements(
        output,
        summary_items=items,
        transcript=segments,
        matched_references=matched,
    )
    assert [statement.text for statement in prepared] == [
        "Panadol (generic: Paracetamol) is for pain and fever.",
        "Keep away from children.",
    ]
    for statement in prepared:
        citation = statement.citations[0]
        assert citation.segment_id is None
        assert citation.quote_start_seconds is None
        assert citation.quote_language is None
        assert citation.reference_field in ("uses", "warnings")


def test_reference_dose_is_only_a_separate_general_information_statement() -> None:
    reference = _reference(dose="Usual adult dose is 1 tablet")
    segments = [_seg("seg-1", "Take Panadol, dose unclear.")]
    items = [
        _item(
            "item-1",
            "medicines",
            "Panadol",
            segment_id="seg-1",
            flags=("unconfirmed_dose",),
            generic_name="Paracetamol",
        )
    ]
    output = _output(
        [
            _statement(
                "medicines",
                "Take Panadol.",
                ["item-1"],
                [
                    {"segmentId": "seg-1", "quote": "Take Panadol, dose unclear."},
                    {
                        "medicineReferenceId": "med-paracetamol",
                        "referenceField": "dose",
                        "quote": "Usual adult dose is 1 tablet",
                    },
                ],
            ),
            _statement(
                "medicines",
                "General medicine information: " + "Usual adult dose is 1 tablet",
                ["item-1"],
                [
                    {
                        "medicineReferenceId": "med-paracetamol",
                        "referenceField": "dose",
                        "quote": "Usual adult dose is 1 tablet",
                    }
                ],
            ),
        ]
    )
    prepared = build_prepared_statements(
        output,
        summary_items=items,
        transcript=segments,
        matched_references={"item-1": _matched(reference)},
    )
    assert len(prepared) == 2
    assert "Usual adult dose" not in prepared[0].text
    assert UNCONFIRMED_DOSE_TEXT in prepared[0].text
    assert all(
        citation.reference_field != "dose" for citation in prepared[0].citations
    )
    assert prepared[1].text.startswith("General medicine information")
    assert [citation.reference_field for citation in prepared[1].citations] == ["dose"]


def test_unconfirmed_dose_omits_dose_and_includes_fixed_wording() -> None:
    reference = _reference()
    segments = [_seg("seg-1", "Take Panadol maybe 2 tablets.")]
    items = [
        _item(
            "item-1",
            "medicines",
            "Panadol",
            segment_id="seg-1",
            flags=("unconfirmed_dose",),
            generic_name="Paracetamol",
        )
    ]
    output = _output(
        [
            _statement(
                "medicines",
                "Take Panadol 2 tablets.",
                ["item-1"],
                [{"segmentId": "seg-1", "quote": "Take Panadol maybe 2 tablets."}],
            )
        ]
    )
    prepared = build_prepared_statements(
        output,
        summary_items=items,
        transcript=segments,
        matched_references={"item-1": _matched(reference)},
    )
    assert len(prepared) == 1
    assert UNCONFIRMED_DOSE_TEXT in prepared[0].text
    assert "Panadol (generic: Paracetamol)" in prepared[0].text
    assert "2 tablets" not in prepared[0].text


def test_flag_copy_is_enforced_for_result_similar_unverified_and_generic() -> None:
    segments = [
        _seg("seg-1", "Blood test done.", start=0.0),
        _seg("seg-2", "Ibuprofen twice daily.", start=2.0),
        _seg("seg-3", "Paracetamol twice daily.", start=4.0),
    ]
    items = [
        _item(
            "item-test",
            "tests",
            "Blood test",
            segment_id="seg-1",
            flags=("result_not_in_visit",),
        ),
        _item(
            "item-ibu",
            "medicines",
            "Ibuprofen",
            segment_id="seg-2",
            flags=("unverified_medicine",),
        ),
        _item(
            "item-generic",
            "medicines",
            "Paracetamol",
            segment_id="seg-3",
            generic_name="Paracetamol",
        ),
    ]
    reference = _reference()
    matched = {
        "item-generic": _matched(
            reference,
            matched_name="Paracetamol",
            matched_as="generic",
        )
    }
    output = _output(
        [
            _statement(
                "tests",
                "A blood test was done.",
                ["item-test"],
                [{"segmentId": "seg-1", "quote": "Blood test done."}],
            ),
            _statement(
                "medicines",
                "Take Ibuprofen twice daily.",
                ["item-ibu"],
                [{"segmentId": "seg-2", "quote": "Ibuprofen twice daily."}],
            ),
            _statement(
                "medicines",
                "Take Paracetamol (generic: Paracetamol) twice daily.",
                ["item-generic"],
                [{"segmentId": "seg-3", "quote": "Paracetamol twice daily."}],
            ),
        ]
    )
    prepared = build_prepared_statements(
        output,
        summary_items=items,
        transcript=segments,
        matched_references=matched,
        incomplete_ending=False,
    )
    tests_statement = next(s for s in prepared if s.section == "tests")
    medicines = [s for s in prepared if s.section == "medicines"]
    assert RESULT_NOT_IN_VISIT_TEXT in tests_statement.text
    assert UNVERIFIED_MEDICINE_TEXT in medicines[0].text
    assert "Paracetamol (generic: Paracetamol)" not in medicines[1].text


def test_similar_medicine_name_copy_and_unverified_reference_citation_removed() -> None:
    segments = [
        _seg("seg-1", "Take Paracetamol.", start=0.0),
        _seg("seg-2", "Take Paracetamol XR.", start=2.0),
    ]
    items = [
        _item(
            "item-1",
            "medicines",
            "Paracetamol",
            segment_id="seg-1",
            flags=("similar_medicine_name", "unverified_medicine"),
            position=0,
        ),
        _item(
            "item-2",
            "medicines",
            "Paracetamol XR",
            segment_id="seg-2",
            flags=("similar_medicine_name", "unverified_medicine"),
            position=1,
        ),
    ]
    output = _output(
        [
            _statement(
                "medicines",
                "Take Paracetamol.",
                ["item-1"],
                [
                    {"segmentId": "seg-1", "quote": "Take Paracetamol."},
                    {
                        "medicineReferenceId": "med-paracetamol",
                        "referenceField": "uses",
                        "quote": "Pain and fever",
                    },
                ],
            )
        ]
    )
    prepared = build_prepared_statements(
        output,
        summary_items=items,
        transcript=segments,
        matched_references={},
    )
    assert len(prepared) == 1
    assert SIMILAR_MEDICINE_TEXT in prepared[0].text
    assert UNVERIFIED_MEDICINE_TEXT in prepared[0].text
    assert all(citation.segment_id == "seg-1" for citation in prepared[0].citations)


def test_unclear_segments_only_support_ambiguity_or_unconfirmed_wording() -> None:
    segments = [
        _seg("seg-unclear", "Take two maybe?", start=1.0, unclear=True, confidence=0.4),
        _seg("seg-clear", "Take one tablet daily.", start=5.0),
    ]
    items = [_item("item-1", "medicines", "Take one tablet daily", segment_id="seg-clear")]
    confirmed_using_unclear = _output(
        [
            _statement(
                "medicines",
                "Take two tablets.",
                ["item-1"],
                [{"segmentId": "seg-unclear", "quote": "Take two maybe?"}],
            )
        ]
    )
    converted = build_prepared_statements(
        confirmed_using_unclear,
        summary_items=items,
        transcript=segments,
        matched_references={},
    )
    assert len(converted) == 1
    assert converted[0].text == AMBIGUITY_TEXT
    assert converted[0].citations[0].segment_id == "seg-unclear"

    mixed = _output(
        [
            _statement(
                "medicines",
                "Take one tablet daily.",
                ["item-1"],
                [
                    {"segmentId": "seg-unclear", "quote": "Take two maybe?"},
                    {"segmentId": "seg-clear", "quote": "Take one tablet daily."},
                ],
            )
        ]
    )
    mixed_prepared = build_prepared_statements(
        mixed,
        summary_items=items,
        transcript=segments,
        matched_references={},
    )
    assert len(mixed_prepared) == 1
    assert [c.segment_id for c in mixed_prepared[0].citations] == ["seg-clear"]

    ambiguous = _output(
        [
            _statement(
                "medicines",
                AMBIGUITY_TEXT,
                ["item-1"],
                [{"segmentId": "seg-unclear", "quote": "Take two maybe?"}],
            )
        ]
    )
    prepared = build_prepared_statements(
        ambiguous,
        summary_items=items,
        transcript=segments,
        matched_references={},
    )
    assert len(prepared) == 1
    assert prepared[0].text == AMBIGUITY_TEXT
    assert prepared[0].citations[0].segment_id == "seg-unclear"


def test_corrected_instruction_pairs_earlier_and_later_and_never_keeps_standalone() -> None:
    segments = [
        _seg("seg-early", "Return in one week.", start=0.0),
        _seg("seg-late", "Actually return in two weeks.", start=4.0),
    ]
    items = [
        _item(
            "item-early",
            "follow_up",
            "Return in one week",
            segment_id="seg-early",
            flags=("corrected_instruction",),
            position=0,
        ),
        _item(
            "item-late",
            "follow_up",
            "Return in two weeks",
            segment_id="seg-late",
            position=1,
        ),
    ]
    split_output = _output(
        [
            _statement(
                "follow_up",
                "Return in one week.",
                ["item-early"],
                [{"segmentId": "seg-early", "quote": "Return in one week."}],
            ),
            _statement(
                "follow_up",
                "Return in two weeks.",
                ["item-late"],
                [{"segmentId": "seg-late", "quote": "Actually return in two weeks."}],
            ),
        ]
    )
    prepared = build_prepared_statements(
        split_output,
        summary_items=items,
        transcript=segments,
        matched_references={},
    )
    assert len(prepared) == 1
    statement = prepared[0]
    assert statement.section == "follow_up"
    assert statement.text == (
        "The clinician first said Return in one week, "
        "then corrected it later to Return in two weeks."
    )
    assert {citation.segment_id for citation in statement.citations} == {
        "seg-early",
        "seg-late",
    }

    combined_output = _output(
        [
            _statement(
                "condition",
                "The clinician first said rest, then corrected it later to walk.",
                ["item-early", "item-late"],
                [
                    {"segmentId": "seg-early", "quote": "Return in one week."},
                    {"segmentId": "seg-late", "quote": "Actually return in two weeks."},
                ],
            )
        ]
    )
    combined = build_prepared_statements(
        combined_output,
        summary_items=items,
        transcript=segments,
        matched_references={},
    )
    assert len(combined) == 1
    assert combined[0].section == "follow_up"
    assert combined[0].text.startswith("The clinician first said")
    assert len(combined[0].citations) == 2


def test_incomplete_ending_appends_warning_to_trailing_spoken_statement() -> None:
    segments = [
        _seg("seg-1", "Take one tablet daily.", start=0.0, end=4.0),
        _seg("seg-2", "And come back if", start=596.0, end=600.0),
    ]
    items = [
        _item("item-1", "medicines", "Take one tablet daily", segment_id="seg-1", position=0),
        _item("item-2", "warning_signs", "Come back if", segment_id="seg-2", position=0),
    ]
    output = _output(
        [
            _statement(
                "warning_signs",
                "Come back if fever develops.",
                ["item-2"],
                [{"segmentId": "seg-2", "quote": "And come back if"}],
            ),
            _statement(
                "medicines",
                "Take one tablet daily.",
                ["item-1"],
                [{"segmentId": "seg-1", "quote": "Take one tablet daily."}],
            ),
        ]
    )
    prepared = build_prepared_statements(
        output,
        summary_items=items,
        transcript=segments,
        matched_references={},
        incomplete_ending=True,
    )
    by_section = {statement.section: statement for statement in prepared}
    assert INCOMPLETE_ENDING_TEXT in by_section["warning_signs"].text
    assert INCOMPLETE_ENDING_TEXT not in by_section["medicines"].text
    assert by_section["medicines"].position == 0
    assert by_section["warning_signs"].position == 0


def test_statements_are_grouped_in_section_order_with_positions() -> None:
    segments = [_seg(f"seg-{index}", f"Line {index}.", start=float(index)) for index in range(5)]
    items = [
        _item("i-warn", "warning_signs", "Warning", segment_id="seg-4", position=0),
        _item("i-cond", "condition", "Condition", segment_id="seg-0", position=0),
        _item("i-med", "medicines", "Medicine", segment_id="seg-3", position=0),
        _item("i-test", "tests", "Test", segment_id="seg-1", position=0),
        _item("i-follow", "follow_up", "Follow up", segment_id="seg-2", position=0),
    ]
    output = _output(
        [
            _statement(
                "warning_signs",
                "Warn",
                ["i-warn"],
                [{"segmentId": "seg-4", "quote": "Line 4."}],
            ),
            _statement(
                "follow_up",
                "Follow",
                ["i-follow"],
                [{"segmentId": "seg-2", "quote": "Line 2."}],
            ),
            _statement(
                "tests",
                "Test",
                ["i-test"],
                [{"segmentId": "seg-1", "quote": "Line 1."}],
            ),
            _statement(
                "medicines",
                "Med",
                ["i-med"],
                [{"segmentId": "seg-3", "quote": "Line 3."}],
            ),
            _statement(
                "condition",
                "Cond",
                ["i-cond"],
                [{"segmentId": "seg-0", "quote": "Line 0."}],
            ),
        ]
    )
    prepared = build_prepared_statements(
        output,
        summary_items=items,
        transcript=segments,
        matched_references={},
    )
    assert [statement.section for statement in prepared] == [
        "condition",
        "tests",
        "medicines",
        "follow_up",
        "warning_signs",
    ]
    assert all(statement.position == 0 for statement in prepared)
