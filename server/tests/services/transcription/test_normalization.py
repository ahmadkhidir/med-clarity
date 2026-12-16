"""Transcript segment output validation, bounds, and clarity policy tests (FEAT-003)."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from app.services.transcription import (
    NormalizedSegment,
    SegmentValidationError,
    has_usable_speech,
    normalize_segments,
)


@dataclass(frozen=True)
class RawSegment:
    speaker: str
    start_seconds: float
    end_seconds: float
    text: str
    confidence: float
    overlap: bool = False


def _segment(**overrides: object) -> RawSegment:
    values: dict[str, object] = {
        "speaker": "clinician",
        "start_seconds": 0.0,
        "end_seconds": 1.0,
        "text": "Take one tablet.",
        "confidence": 0.9,
        "overlap": False,
    }
    values.update(overrides)
    return RawSegment(**values)  # type: ignore[arg-type]


def test_unclear_threshold_is_strictly_below_070() -> None:
    below = normalize_segments([_segment(confidence=0.6999)])[0]
    at = normalize_segments([_segment(confidence=0.70)])[0]
    above = normalize_segments([_segment(confidence=0.70 + 1e-9)])[0]

    assert below.unclear is True
    assert at.unclear is False
    assert above.unclear is False
    assert below.text == "Take one tablet."


def test_overlap_labels_speaker_unclear_even_at_high_confidence() -> None:
    overlap = normalize_segments([_segment(confidence=1.0, overlap=True)])[0]
    already_unclear = normalize_segments(
        [_segment(speaker="unclear", confidence=1.0, overlap=False)]
    )[0]

    assert overlap.speaker == "unclear"
    assert overlap.unclear is True
    assert overlap.confidence == 1.0
    assert already_unclear.speaker == "unclear"
    assert already_unclear.unclear is True


def test_raw_text_empty_string_and_ordering_are_preserved() -> None:
    normalized = normalize_segments(
        [
            _segment(start_seconds=4.0, end_seconds=5.0, text="later words"),
            _segment(start_seconds=0.0, end_seconds=0.0, text="", confidence=0.8),
            _segment(
                start_seconds=1.0,
                end_seconds=2.0,
                text="  keep   spacing  ",
                confidence=0.8,
            ),
        ]
    )

    assert [segment.start_seconds for segment in normalized] == [0.0, 1.0, 4.0]
    assert normalized[0].text == ""
    assert normalized[1].text == "  keep   spacing  "
    assert normalized[2].text == "later words"


@pytest.mark.parametrize(
    "overrides",
    [
        {"speaker": "doctor"},
        {"speaker": ""},
        {"start_seconds": -0.01},
        {"start_seconds": 600.01},
        {"end_seconds": -1.0},
        {"end_seconds": 600.01},
        {"start_seconds": 3.0, "end_seconds": 2.0},
        {"confidence": -0.01},
        {"confidence": 1.01},
        {"confidence": float("nan")},
        {"confidence": float("inf")},
        {"text": "a" * 4001},
        {"start_seconds": True},
        {"confidence": "0.5"},
        {"overlap": "no"},
    ],
)
def test_segment_bounds_and_types_are_enforced(overrides: dict[str, object]) -> None:
    with pytest.raises(SegmentValidationError):
        normalize_segments([_segment(**overrides)])


def test_segment_boundary_values_are_accepted() -> None:
    normalized = normalize_segments(
        [
            _segment(
                start_seconds=0.0,
                end_seconds=600.0,
                confidence=0.0,
                text="x" * 4000,
            ),
            _segment(
                start_seconds=600.0,
                end_seconds=600.0,
                confidence=1.0,
                text="",
            ),
        ]
    )
    assert normalized[0].unclear is True
    assert normalized[0].confidence == 0.0
    assert normalized[0].end_seconds == 600.0
    assert normalized[0].text == "x" * 4000
    assert normalized[1].confidence == 1.0


def test_missing_required_fields_and_non_sequence_fail_validation() -> None:
    with pytest.raises(SegmentValidationError):
        normalize_segments("not-a-list")

    broken = RawSegment(
        speaker="clinician",
        start_seconds=0.0,
        end_seconds=1.0,
        text="hi",
        confidence=0.9,
    )
    with pytest.raises(SegmentValidationError):
        normalize_segments([{"speaker": "clinician", "text": "hi"}])
    assert isinstance(normalize_segments([broken])[0], NormalizedSegment)


def test_has_usable_speech_requires_non_whitespace_words() -> None:
    assert has_usable_speech(normalize_segments([_segment(text="Hello")])) is True
    assert has_usable_speech(normalize_segments([_segment(text="   ")])) is False
    assert has_usable_speech(normalize_segments([])) is False
