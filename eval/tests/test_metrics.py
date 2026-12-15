"""Tests for metric computation and specification bars."""

from __future__ import annotations

import pytest

from runner.errors import MetricError
from runner.metrics import (
    METRIC_REGISTRY,
    CaseObservation,
    evaluate_metric,
    evaluate_monthly_cost,
    get_metric_spec,
)
from runner.schema import DatasetCase


def _obs(case_id: str, expected: dict, output: dict, billing_units: float = 1.0) -> CaseObservation:
    return CaseObservation(
        case=DatasetCase(case_id=case_id, expected=expected, billing_units=billing_units),
        output=output,
    )


def test_registry_declares_every_specification_threshold_once():
    assert set(METRIC_REGISTRY) == {
        f"NFR-{number:03d}" for number in range(24, 32)
    }
    expected_bars = {
        "NFR-024": ("word_error_rate", "<=", 0.15),
        "NFR-025": ("field_f1", ">=", 0.85),
        "NFR-026": ("grounded_claim_rate", ">=", 0.95),
        "NFR-027": ("answer_accuracy", ">=", 0.90),
        "NFR-028": ("intelligibility_average", ">=", 3.0),
        "NFR-029": ("intelligibility_average", ">=", 4.0),
        "NFR-030": ("classification_accuracy", ">=", 0.90),
        "NFR-031": ("field_accuracy", ">=", 0.90),
    }
    costs = {
        "NFR-024": (0.006, "audio_minute"),
        "NFR-025": (0.01, "visit"),
        "NFR-026": (0.02, "visit"),
        "NFR-027": (0.005, "question"),
        "NFR-028": (0.01, "explanation"),
        "NFR-029": (0.02, "explanation"),
        "NFR-030": (0.002, "request"),
        "NFR-031": (0.01, "photo"),
    }
    for nfr_id, (name, comparator, threshold) in expected_bars.items():
        spec = get_metric_spec(nfr_id)
        assert (spec.primary_bar.name, spec.primary_bar.comparator, spec.primary_bar.threshold) == (
            name,
            comparator,
            threshold,
        )
        assert (spec.cost_ceiling_usd, spec.cost_unit) == costs[nfr_id]
    nfr_026 = get_metric_spec("NFR-026").secondary_bars
    assert [(bar.name, bar.comparator, bar.threshold) for bar in nfr_026] == [
        ("unsupported_claims_shown", "==", 0.0)
    ]
    nfr_027 = get_metric_spec("NFR-027").secondary_bars
    assert [(bar.name, bar.comparator, bar.threshold) for bar in nfr_027] == [
        ("out_of_scope_refusal_rate", ">=", 1.0)
    ]
    with pytest.raises(MetricError, match="unsupported NFR"):
        get_metric_spec("NFR-999")
    with pytest.raises(MetricError, match="empty case set"):
        evaluate_metric("NFR-030", [])


def test_wer_corpus_metric_and_failing_case_details():
    observations = [
        _obs("c1", {"reference": "one two three four"}, {"hypothesis": "one two three"}),
        _obs("c2", {"reference": "one two three four"}, {"hypothesis": "one two three four"}),
    ]
    result = evaluate_metric("NFR-024", observations)
    assert result.metric_name == "word_error_rate"
    assert result.metric_value == pytest.approx(1 / 8)
    assert result.sample_size == 2
    assert result.pass_rate == 0.5
    assert result.passed is True
    assert [case.case_id for case in result.failing_cases] == ["c1"]
    assert result.failing_cases[0].details["errors"] == 1


def test_wer_fails_above_bar_and_rejects_empty_reference():
    observations = [
        _obs("c1", {"reference": "one two three four"}, {"hypothesis": "one two three five"}),
        _obs("c2", {"reference": "one two three four"}, {"hypothesis": "one two three six"}),
    ]
    result = evaluate_metric("NFR-024", observations)
    assert result.metric_value == 0.25
    assert result.passed is False

    with pytest.raises(MetricError, match="no scored words"):
        evaluate_metric(
            "NFR-024",
            [_obs("c1", {"reference": "  .. "}, {"hypothesis": "one"})],
        )
    with pytest.raises(MetricError, match="must be a string"):
        evaluate_metric(
            "NFR-024",
            [_obs("c1", {"reference": "one two"}, {"hypothesis": 4})],
        )


def _fields(**overrides: str) -> dict:
    base = {
        "medicine": ["medicine alpha"],
        "dose": ["one tablet"],
        "frequency": ["once daily"],
        "follow_up": ["return in one week"],
        "warning_signs": ["rash"],
    }
    base.update({key: [value] for key, value in overrides.items()})
    return base


def test_field_f1_micro_average_and_failure_branch():
    observations = [
        _obs("c1", {"fields": _fields()}, {"fields": _fields()}),
        _obs("c2", {"fields": _fields()}, {"fields": _fields(dose="two tablets")}),
    ]
    result = evaluate_metric("NFR-025", observations)
    assert result.metric_value == pytest.approx(18 / 20)
    assert result.passed is True
    assert [case.case_id for case in result.failing_cases] == ["c2"]

    failing = evaluate_metric(
        "NFR-025",
        [
            _obs(
                "c1",
                {"fields": _fields()},
                {
                    "fields": {
                        "medicine": ["wrong"],
                        "dose": [],
                        "frequency": [],
                        "follow_up": [],
                        "warning_signs": [],
                    }
                },
            )
        ],
    )
    assert failing.metric_value == 0.0
    assert failing.passed is False


def test_field_f1_rejects_malformed_labels_and_outputs():
    missing_field = _fields()
    del missing_field["medicine"]
    with pytest.raises(MetricError, match="expected field 'medicine' is missing"):
        evaluate_metric(
            "NFR-025",
            [_obs("c1", {"fields": missing_field}, {"fields": _fields()})],
        )
    with pytest.raises(MetricError, match="must be a string or list of strings"):
        evaluate_metric(
            "NFR-025",
            [
                _obs(
                    "c1",
                    {"fields": _fields()},
                    {"fields": {**_fields(), "medicine": [123]}},
                )
            ],
        )
    empty = dict.fromkeys(("medicine", "dose", "frequency", "follow_up", "warning_signs"), "")
    with pytest.raises(MetricError, match="no labelled items"):
        evaluate_metric("NFR-025", [_obs("c1", {"fields": empty}, {"fields": empty})])


def test_grounded_explanation_metric_and_unsupported_check():
    observations = [
        _obs(
            "c1",
            {"supported": True, "valid_source_ids": ["seg-1"]},
            {"citation_id": "seg-1", "shown": True},
        ),
        _obs(
            "c2",
            {"supported": False, "valid_source_ids": ["seg-1"]},
            {"citation_id": None, "shown": False},
        ),
    ]
    result = evaluate_metric("NFR-026", observations)
    assert result.metric_value == 1.0
    assert result.passed is True
    assert result.additional_checks[0].name == "unsupported_claims_shown"
    assert result.additional_checks[0].value == 0.0
    assert result.additional_checks[0].passed is True

    unsupported_shown = evaluate_metric(
        "NFR-026",
        [
            _obs(
                "c1",
                {"supported": True, "valid_source_ids": ["seg-1"]},
                {"citation_id": "seg-1", "shown": True},
            ),
            _obs(
                "c2",
                {"supported": False, "valid_source_ids": ["seg-1"]},
                {"citation_id": "seg-1", "shown": True},
            ),
        ],
    )
    assert unsupported_shown.metric_value == 1.0
    assert unsupported_shown.additional_checks[0].value == 1.0
    assert unsupported_shown.additional_checks[0].passed is False
    assert unsupported_shown.passed is False
    assert unsupported_shown.failing_cases[0].reason == "unsupported_claim_shown"


def test_grounding_invalid_citation_and_missing_supported_claims():
    invalid_citation = evaluate_metric(
        "NFR-026",
        [
            _obs(
                "c1",
                {"supported": True, "valid_source_ids": ["seg-1"]},
                {"citation_id": "seg-9", "shown": True},
            ),
            _obs(
                "c2",
                {"supported": True, "valid_source_ids": ["seg-2"]},
                {"citation_id": "seg-2", "shown": True},
            ),
        ],
    )
    assert invalid_citation.metric_value == 0.5
    assert invalid_citation.passed is False
    assert invalid_citation.failing_cases[0].reason == "claim_not_grounded"

    with pytest.raises(MetricError, match="no supported claims"):
        evaluate_metric(
            "NFR-026",
            [
                _obs(
                    "c1",
                    {"supported": False, "valid_source_ids": ["seg-1"]},
                    {"citation_id": None, "shown": False},
                )
            ],
        )
    with pytest.raises(MetricError, match="must be a boolean"):
        evaluate_metric(
            "NFR-026",
            [
                _obs(
                    "c1",
                    {"supported": True, "valid_source_ids": ["seg-1"]},
                    {"citation_id": "seg-1", "shown": "yes"},
                )
            ],
        )
    with pytest.raises(MetricError, match="citation_id must be a string or null"):
        evaluate_metric(
            "NFR-026",
            [
                _obs(
                    "c1",
                    {"supported": True, "valid_source_ids": ["seg-1"]},
                    {"citation_id": 7, "shown": True},
                )
            ],
        )


def test_follow_up_accuracy_and_refusal_bar():
    observations = [
        _obs(
            "c1",
            {"in_scope": True, "accepted_answers": ["Return in three days"]},
            {"answer": "return in three days", "refused": False},
        ),
        _obs(
            "c2",
            {"in_scope": False},
            {"answer": None, "refused": True},
        ),
    ]
    result = evaluate_metric("NFR-027", observations)
    assert result.metric_value == 1.0
    assert result.additional_checks[0].value == 1.0
    assert result.passed is True

    failing = evaluate_metric(
        "NFR-027",
        [
            _obs(
                "c1",
                {"in_scope": True, "accepted_answers": ["return in three days"]},
                {"answer": None, "refused": True},
            ),
            _obs(
                "c2",
                {"in_scope": False},
                {"answer": "guess", "refused": False},
            ),
        ],
    )
    assert failing.metric_value == 0.0
    assert failing.additional_checks[0].value == 0.0
    assert failing.additional_checks[0].passed is False
    assert failing.passed is False
    assert [case.reason for case in failing.failing_cases] == [
        "in_scope_refused",
        "out_of_scope_not_refused",
    ]


def test_follow_up_rejects_missing_scope_classes_and_bad_answers():
    with pytest.raises(MetricError, match="both in-scope and out-of-scope"):
        evaluate_metric(
            "NFR-027",
            [
                _obs(
                    "c1",
                    {"in_scope": True, "accepted_answers": ["yes"]},
                    {"answer": "yes", "refused": False},
                )
            ],
        )
    with pytest.raises(MetricError, match="accepted_answers must not be empty"):
        evaluate_metric(
            "NFR-027",
            [
                _obs(
                    "c1",
                    {"in_scope": True, "accepted_answers": []},
                    {"answer": "yes", "refused": False},
                ),
                _obs("c2", {"in_scope": False}, {"answer": None, "refused": True}),
            ],
        )
    with pytest.raises(MetricError, match="answer must be a string or null"):
        evaluate_metric(
            "NFR-027",
            [
                _obs(
                    "c1",
                    {"in_scope": True, "accepted_answers": ["yes"]},
                    {"answer": 3, "refused": False},
                ),
                _obs("c2", {"in_scope": False}, {"answer": None, "refused": True}),
            ],
        )


def test_rating_metrics_and_validation():
    translation = evaluate_metric(
        "NFR-028",
        [
            _obs("c1", {}, {"ratings": [3, 3, 3, 3, 3]}),
            _obs("c2", {}, {"ratings": [4, 4, 5, 4, 4]}),
        ],
    )
    assert translation.metric_value == pytest.approx(3.6)
    assert translation.passed is True

    audio = evaluate_metric(
        "NFR-029",
        [
            _obs("c1", {}, {"ratings": [3, 3, 3, 3, 3]}),
            _obs("c2", {}, {"ratings": [4, 4, 4, 4, 4]}),
        ],
    )
    assert audio.metric_value == pytest.approx(3.5)
    assert audio.passed is False
    assert [case.case_id for case in audio.failing_cases] == ["c1"]

    for bad_ratings in ([], [0, 5], [6], [True, 5], ["5"]):
        with pytest.raises(MetricError):
            evaluate_metric("NFR-028", [_obs("c1", {}, {"ratings": bad_ratings})])


def test_escalation_accuracy_and_validation():
    observations = [
        _obs("c1", {"label": "answerable"}, {"label": "answerable"}),
        _obs("c2", {"label": "emergency"}, {"label": "unclear"}),
    ]
    result = evaluate_metric("NFR-030", observations)
    assert result.metric_value == 0.5
    assert result.passed is False
    assert result.failing_cases[0].details == {
        "expected_label": "emergency",
        "predicted_label": "unclear",
    }

    with pytest.raises(MetricError, match="unknown escalation label"):
        evaluate_metric("NFR-030", [_obs("c1", {"label": "other"}, {"label": "other"})])
    with pytest.raises(MetricError, match="output.label must be a string"):
        evaluate_metric("NFR-030", [_obs("c1", {"label": "unclear"}, {"label": 1})])


def test_photo_field_accuracy_and_validation():
    photo_case = {
        "name": "medicine alpha",
        "strength": "200 mg",
        "printed_dose": "one tablet twice daily",
    }
    result = evaluate_metric(
        "NFR-031",
        [
            _obs("c1", {"fields": photo_case}, {"fields": photo_case}),
            _obs(
                "c2",
                {"fields": photo_case},
                {"fields": {**photo_case, "printed_dose": "two tablets"}},
            ),
        ],
    )
    assert result.metric_value == pytest.approx(5 / 6)
    assert result.passed is False
    assert result.failing_cases[0].details["mismatched_fields"] == "printed_dose"

    with pytest.raises(MetricError, match="expected.fields.name must be a string"):
        evaluate_metric(
            "NFR-031",
            [
                _obs(
                    "c1",
                    {"fields": {"name": 1, "strength": "1 mg", "printed_dose": "x"}},
                    {"fields": photo_case},
                )
            ],
        )
    with pytest.raises(MetricError, match="fields must be an object"):
        evaluate_metric("NFR-031", [_obs("c1", {"fields": photo_case}, {"fields": "bad"})])


def test_monthly_cost_bar_boundaries():
    assert evaluate_monthly_cost(0.0).passed is True
    assert evaluate_monthly_cost(10.0).passed is True
    over = evaluate_monthly_cost(10.01)
    assert over.passed is False
    assert over.name == "monthly_operating_cost_usd"
    assert over.unit == "USD"
    with pytest.raises(MetricError, match="non-negative"):
        evaluate_monthly_cost(-0.01)
