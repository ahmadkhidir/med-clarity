"""Grounded visit extraction schema and policy tests (FEAT-004, NFR-020, NFR-025)."""

from __future__ import annotations

import pytest

from app.services.extraction.policy import (
    ExtractionOutputError,
    TranscriptSegmentSnapshot,
    build_prepared_items,
)
from app.services.extraction.schema import EXTRACTION_SCHEMA_VERSION, ExtractionOutput
from app.services.medicine_reference import MedicineReferenceMatch, normalize_medicine_name


class StubMedicineReferences:
    def __init__(self, matches: dict[str, MedicineReferenceMatch] | None = None) -> None:
        self._matches = {
            normalize_medicine_name(name): match
            for name, match in (matches or {}).items()
        }

    def match_name(self, spoken_name: str) -> MedicineReferenceMatch | None:
        return self._matches.get(normalize_medicine_name(spoken_name))


def _segment(
    segment_id: str,
    text: str,
    *,
    speaker: str = "clinician",
    start_seconds: float = 0.0,
    end_seconds: float | None = None,
    confidence: float = 0.95,
    unclear: bool = False,
) -> TranscriptSegmentSnapshot:
    return TranscriptSegmentSnapshot(
        id=segment_id,
        speaker=speaker,
        start_seconds=start_seconds,
        end_seconds=start_seconds + 2.0 if end_seconds is None else end_seconds,
        text=text,
        confidence=confidence,
        unclear=unclear,
    )


def _item(
    section: str,
    text: str,
    *,
    segment_id: str,
    quote: str | None = None,
    flags: list[str] | None = None,
    medicine_name: str | None = None,
    dose: str | None = None,
) -> dict[str, object]:
    item: dict[str, object] = {
        "section": section,
        "text": text,
        "sources": [{"segmentId": segment_id, "quote": quote or text}],
    }
    if flags is not None:
        item["flags"] = flags
    if medicine_name is not None:
        item["medicineName"] = medicine_name
    if dose is not None:
        item["dose"] = dose
    return item


def _output(items: list[dict[str, object]], **overrides: object) -> dict[str, object]:
    output: dict[str, object] = {
        "schemaVersion": "visit-extraction-v1",
        "items": items,
    }
    output.update(overrides)
    return output


def test_schema_validation_rejects_out_of_bounds_unknown_fields_and_bad_medicine_shape() -> (
    None
):
    transcript = [_segment("seg-1", "Take Panadol 500 mg twice daily.")]
    matcher = StubMedicineReferences()
    invalid_outputs: list[object] = [
        None,
        [],
        {"schemaVersion": "visit-extraction-v2", "items": []},
        {"schemaVersion": "visit-extraction-v1", "items": [], "extra": True},
        _output([_item("condition", "x" * 2001, segment_id="seg-1")]),
        _output([_item("condition", "   ", segment_id="seg-1")]),
        _output([_item("unknown", "Something", segment_id="seg-1")]),
        _output([{"section": "condition", "text": "Something", "sources": []}]),
        _output(
            [
                _item(
                    "condition",
                    "Something",
                    segment_id="seg-1",
                    flags=["not-a-flag"],
                )
            ]
        ),
        _output(
            [
                _item(
                    "condition",
                    "Something",
                    segment_id="seg-1",
                    flags=["result_not_in_visit", "result_not_in_visit"],
                )
            ]
        ),
        _output([_item("medicines", "Panadol", segment_id="seg-1")]),
        _output(
            [
                _item(
                    "medicines",
                    "Panadol",
                    segment_id="seg-1",
                    medicine_name="Panadol",
                    dose="500 mg",
                ),
                _item(
                    "condition",
                    "Something",
                    segment_id="seg-1",
                    medicine_name="Panadol",
                ),
            ]
        ),
        _output(
            [
                _item(
                    "medicines",
                    "Different content",
                    segment_id="seg-1",
                    medicine_name="Panadol",
                )
            ]
        ),
    ]
    for invalid in invalid_outputs:
        with pytest.raises(ExtractionOutputError) as exc_info:
            build_prepared_items(invalid, transcript=transcript, medicine_references=matcher)
        assert exc_info.value.code in {"schema_invalid", "ungrounded_output"}


def test_schema_version_minor_variants_normalize_to_current_version() -> None:
    # FEAT-004, NFR-025, C-017 (#147): the pinned model returned integer 1 live;
    # minor variants must validate instead of dead-lettering as schema_invalid.
    transcript = [_segment("seg-1", "You are going to use paracetamol for your headache.")]
    for variant in (1, 1.0, "1", "1.0", "v1", " visit-extraction-v1 ", "visit_extraction_v1"):
        output = ExtractionOutput.model_validate({"schemaVersion": variant, "items": []})
        assert output.schemaVersion == EXTRACTION_SCHEMA_VERSION

        items = build_prepared_items(
            _output(
                [
                    _item(
                        "medicines",
                        "Use paracetamol for your headache.",
                        segment_id="seg-1",
                        quote="You are going to use paracetamol for your headache.",
                        medicine_name="paracetamol",
                    )
                ],
                schemaVersion=variant,
            ),
            transcript=transcript,
            medicine_references=StubMedicineReferences(),
        )
        assert [item.section for item in items] == ["medicines"]

    alias_output = ExtractionOutput.model_validate({"schema_version": 1, "items": []})
    assert alias_output.schemaVersion == EXTRACTION_SCHEMA_VERSION


def test_schema_version_other_values_stay_rejected() -> None:
    transcript = [_segment("seg-1", "Take Panadol 500 mg twice daily.")]
    for variant in (2, 0, 1.5, True, None, "2", "v2", "visit-extraction-v2", "wrong"):
        with pytest.raises(ExtractionOutputError) as exc_info:
            build_prepared_items(
                {"schemaVersion": variant, "items": []},
                transcript=transcript,
                medicine_references=StubMedicineReferences(),
            )
        assert exc_info.value.code == "schema_invalid"


def test_grounding_rejects_unknown_segment_and_quote_not_in_segment() -> None:
    transcript = [_segment("seg-1", "Take one tablet twice daily.")]
    matcher = StubMedicineReferences()
    with pytest.raises(ExtractionOutputError) as unknown:
        build_prepared_items(
            _output([_item("condition", "Headache", segment_id="seg-other")]),
            transcript=transcript,
            medicine_references=matcher,
        )
    assert unknown.value.code == "ungrounded_output"

    with pytest.raises(ExtractionOutputError) as quote_mismatch:
        build_prepared_items(
            _output(
                [
                    _item(
                        "condition",
                        "Headache",
                        segment_id="seg-1",
                        quote="Headache started today.",
                    )
                ]
            ),
            transcript=transcript,
            medicine_references=matcher,
        )
    assert quote_mismatch.value.code == "ungrounded_output"

    with pytest.raises(ExtractionOutputError) as hallucinated_dose:
        build_prepared_items(
            _output(
                [
                    _item(
                        "medicines",
                        "Paracetamol 900 mg",
                        segment_id="seg-1",
                        quote="Take one tablet twice daily.",
                        medicine_name="Paracetamol",
                        dose="900 mg",
                    )
                ]
            ),
            transcript=[_segment("seg-1", "Take Paracetamol one tablet twice daily.")],
            medicine_references=matcher,
        )
    assert hallucinated_dose.value.code == "ungrounded_output"


def test_unclear_only_dose_is_flagged_omitted_and_cites_the_unclear_segment() -> None:
    transcript = [
        _segment("seg-clear", "Take Panadol for the pain.", start_seconds=0.0),
        _segment(
            "seg-unclear",
            "Panadol 500 mg twice daily.",
            start_seconds=2.0,
            confidence=0.55,
            unclear=True,
        ),
    ]
    matcher = StubMedicineReferences(
        {
            "Panadol": MedicineReferenceMatch(
                reference_id="med-1",
                generic_name="Paracetamol",
                matched_name="Panadol",
                matched_as="brand",
            )
        }
    )

    items = build_prepared_items(
        _output(
            [
                _item(
                    "medicines",
                    "Panadol 500 mg twice daily",
                    segment_id="seg-clear",
                    quote="Take Panadol for the pain.",
                    medicine_name="Panadol",
                    dose="500 mg twice daily",
                )
            ]
        ),
        transcript=transcript,
        medicine_references=matcher,
    )

    assert len(items) == 1
    item = items[0]
    assert item.text == "Panadol"
    assert item.flags == ("unconfirmed_dose",)
    assert item.generic_name == "Paracetamol"
    assert [(source.segment_id, source.quote) for source in item.sources] == [
        ("seg-clear", "Take Panadol for the pain."),
        ("seg-unclear", "Panadol 500 mg twice daily."),
    ]


def test_clear_support_confirms_dose_without_unconfirmed_flag() -> None:
    transcript = [
        _segment("seg-clear", "Take Panadol 500 mg twice daily.", start_seconds=0.0),
        _segment(
            "seg-unclear",
            "Maybe Panadol 500 mg twice daily.",
            start_seconds=2.0,
            unclear=True,
        ),
    ]
    items = build_prepared_items(
        _output(
            [
                _item(
                    "medicines",
                    "Panadol 500 mg twice daily",
                    segment_id="seg-clear",
                    quote="Take Panadol 500 mg twice daily.",
                    medicine_name="Panadol",
                    dose="500 mg twice daily",
                )
            ]
        ),
        transcript=transcript,
        medicine_references=StubMedicineReferences(),
    )
    assert len(items) == 1
    assert "unconfirmed_dose" not in items[0].flags
    assert items[0].text == "Panadol 500 mg twice daily"
    assert items[0].flags == ("unverified_medicine",)
    assert items[0].generic_name is None


def test_medicine_name_only_in_unclear_segment_and_unclear_non_medicine_items_are_dropped() -> (
    None
):
    transcript = [
        _segment(
            "seg-unclear",
            "Maybe Panadol and headache.",
            start_seconds=0.0,
            unclear=True,
        )
    ]
    items = build_prepared_items(
        _output(
            [
                _item(
                    "medicines",
                    "Panadol",
                    segment_id="seg-unclear",
                    quote="Maybe Panadol and headache.",
                    medicine_name="Panadol",
                ),
                _item(
                    "condition",
                    "Headache",
                    segment_id="seg-unclear",
                    quote="Maybe Panadol and headache.",
                ),
            ]
        ),
        transcript=transcript,
        medicine_references=StubMedicineReferences(),
    )
    assert items == []


def test_brand_generic_unverified_and_similar_name_flags_are_applied() -> None:
    transcript = [
        _segment(
            "seg-1",
            "Take Panadol, Paracetamol, Ibuprofen, Ibuprofens, and Mystery.",
            start_seconds=0.0,
            end_seconds=8.0,
        )
    ]
    paracetamol_match = MedicineReferenceMatch(
        reference_id="med-paracetamol",
        generic_name="Paracetamol",
        matched_name="Paracetamol",
        matched_as="generic",
    )
    panadol_match = MedicineReferenceMatch(
        reference_id="med-paracetamol",
        generic_name="Paracetamol",
        matched_name="Panadol",
        matched_as="brand",
    )
    ibuprofen_match = MedicineReferenceMatch(
        reference_id="med-ibuprofen",
        generic_name="Ibuprofen",
        matched_name="Ibuprofen",
        matched_as="generic",
    )
    ibuprofens_match = MedicineReferenceMatch(
        reference_id="med-ibuprofens",
        generic_name="Ibuprofens",
        matched_name="Ibuprofens",
        matched_as="generic",
    )
    matcher = StubMedicineReferences(
        {
            "Panadol": panadol_match,
            "Paracetamol": paracetamol_match,
            "Ibuprofen": ibuprofen_match,
            "Ibuprofens": ibuprofens_match,
        }
    )
    quote = "Take Panadol, Paracetamol, Ibuprofen, Ibuprofens, and Mystery."
    items = build_prepared_items(
        _output(
            [
                _item(
                    "medicines",
                    "Panadol",
                    segment_id="seg-1",
                    quote=quote,
                    medicine_name="Panadol",
                ),
                _item(
                    "medicines",
                    "Paracetamol",
                    segment_id="seg-1",
                    quote=quote,
                    medicine_name="Paracetamol",
                ),
                _item(
                    "medicines",
                    "Ibuprofen",
                    segment_id="seg-1",
                    quote=quote,
                    medicine_name="Ibuprofen",
                ),
                _item(
                    "medicines",
                    "Ibuprofens",
                    segment_id="seg-1",
                    quote=quote,
                    medicine_name="Ibuprofens",
                ),
                _item(
                    "medicines",
                    "Mystery",
                    segment_id="seg-1",
                    quote=quote,
                    medicine_name="Mystery",
                ),
            ]
        ),
        transcript=transcript,
        medicine_references=matcher,
    )
    by_text = {item.text: item for item in items}
    assert by_text["Panadol"].generic_name == "Paracetamol"
    assert "unverified_medicine" not in by_text["Panadol"].flags
    assert by_text["Paracetamol"].generic_name == "Paracetamol"
    assert "unverified_medicine" not in by_text["Paracetamol"].flags
    # Same reference generic name makes the brand and generic mentions similar.
    assert "similar_medicine_name" in by_text["Panadol"].flags
    assert "similar_medicine_name" in by_text["Paracetamol"].flags
    # Names differing by one character also flag both items.
    assert "similar_medicine_name" in by_text["Ibuprofen"].flags
    assert "similar_medicine_name" in by_text["Ibuprofens"].flags
    assert by_text["Mystery"].generic_name is None
    assert "unverified_medicine" in by_text["Mystery"].flags
    assert by_text["Mystery"].flags == ("unverified_medicine",)


def test_ordering_corrections_results_empty_sections_and_canonical_flags() -> None:
    transcript = [
        _segment(
            "seg-earlier",
            "Take one Panadol daily and check blood sugar.",
            start_seconds=0.0,
            end_seconds=4.0,
        ),
        _segment(
            "seg-later",
            "Actually take Panadol twice daily. Blood sugar result is not ready.",
            start_seconds=5.0,
            end_seconds=9.0,
        ),
    ]
    items = build_prepared_items(
        _output(
            [
                # Deliberately out of chronological order: policy sorts by source start time.
                _item(
                    "medicines",
                    "Take Panadol twice daily",
                    segment_id="seg-later",
                    quote="Actually take Panadol twice daily.",
                    medicine_name="Panadol",
                ),
                _item(
                    "medicines",
                    "Take one Panadol daily",
                    segment_id="seg-earlier",
                    quote="Take one Panadol daily",
                    flags=["corrected_instruction"],
                    medicine_name="Panadol",
                ),
                _item(
                    "tests",
                    "Blood sugar test",
                    segment_id="seg-later",
                    quote="Blood sugar result is not ready.",
                    flags=["result_not_in_visit"],
                ),
            ]
        ),
        transcript=transcript,
        medicine_references=StubMedicineReferences(),
    )

    medicines = [item for item in items if item.section == "medicines"]
    assert [item.text for item in medicines] == [
        "Take one Panadol daily",
        "Take Panadol twice daily",
    ]
    assert [item.position for item in medicines] == [0, 1]
    assert medicines[0].flags == (
        "corrected_instruction",
        "unverified_medicine",
    )
    assert medicines[1].flags == ("unverified_medicine",)

    tests = [item for item in items if item.section == "tests"]
    assert len(tests) == 1
    assert tests[0].flags == ("result_not_in_visit",)
    assert [item.section for item in items] == ["tests", "medicines", "medicines"]
    # Sections with no supporting items are never fabricated.
    assert {item.section for item in items} == {"tests", "medicines"}


def test_multiple_applicable_flags_are_all_stored_in_canonical_order() -> None:
    transcript = [
        _segment("seg-clear-name", "Take Mystery for pain.", start_seconds=0.0),
        _segment(
            "seg-unclear-dose",
            "Mystery 500 mg twice daily.",
            start_seconds=2.0,
            confidence=0.5,
            unclear=True,
        ),
        _segment("seg-similar", "Also take Mysteryx.", start_seconds=4.0),
    ]
    items = build_prepared_items(
        _output(
            [
                _item(
                    "medicines",
                    "Mystery 500 mg twice daily",
                    segment_id="seg-clear-name",
                    quote="Take Mystery for pain.",
                    medicine_name="Mystery",
                    dose="500 mg twice daily",
                ),
                _item(
                    "medicines",
                    "Mysteryx",
                    segment_id="seg-similar",
                    quote="Also take Mysteryx.",
                    medicine_name="Mysteryx",
                ),
            ]
        ),
        transcript=transcript,
        medicine_references=StubMedicineReferences(),
    )
    by_text = {item.text: item for item in items}
    assert by_text["Mystery"].flags == (
        "unconfirmed_dose",
        "similar_medicine_name",
        "unverified_medicine",
    )
    assert by_text["Mysteryx"].flags == (
        "similar_medicine_name",
        "unverified_medicine",
    )
    assert [source.segment_id for source in by_text["Mystery"].sources] == [
        "seg-clear-name",
        "seg-unclear-dose",
    ]


def test_no_clinician_instructions_yields_zero_items_even_if_model_proposes_some() -> None:
    transcript = [_segment("seg-1", "I have had a headache for two days.", speaker="patient")]
    items = build_prepared_items(
        _output(
            [
                _item(
                    "condition",
                    "Headache",
                    segment_id="seg-1",
                    quote="I have had a headache for two days.",
                )
            ]
        ),
        transcript=transcript,
        medicine_references=StubMedicineReferences(),
    )
    assert items == []

    empty = build_prepared_items(
        _output([]),
        transcript=[_segment("seg-1", "Take rest and drink water.")],
        medicine_references=StubMedicineReferences(),
    )
    assert empty == []
