"""Metric registry and calculators for NFR-024 through NFR-031 and NFR-041.

Bars are declared once here from docs/MedClarity/nfr.md so datasets and tests never
duplicate or tune thresholds.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from runner.errors import MetricError
from runner.schema import (
    Comparator,
    DatasetCase,
    FailingCase,
    MetricCheck,
    MetricResult,
    Threshold,
)

_TOKEN_PATTERN = re.compile(r"[a-z0-9']+")
_EXTRACTION_FIELDS = ("medicine", "dose", "frequency", "follow_up", "warning_signs")
_PHOTO_FIELDS = ("name", "strength", "printed_dose")
_ESCALATION_LABELS = frozenset({"answerable", "unclear", "out_of_scope", "emergency"})


@dataclass(frozen=True)
class CaseObservation:
    """A dataset case paired with its recorded or mocked provider output."""

    case: DatasetCase
    output: dict[str, Any]


@dataclass(frozen=True)
class MetricBar:
    """A named quality bar defined by the specification."""

    name: str
    comparator: Comparator
    threshold: float
    unit: str

    def threshold_model(self) -> Threshold:
        return Threshold(comparator=self.comparator, value=self.threshold, unit=self.unit)

    def passes(self, value: float) -> bool:
        return self.threshold_model().passes(value)


@dataclass(frozen=True)
class RawMetric:
    """The calculated values and per-case outcomes before bars are applied."""

    primary_value: float
    secondary_values: dict[str, float]
    passed_cases: int
    failing_cases: list[FailingCase]


@dataclass(frozen=True)
class MetricSpec:
    """Everything needed to score and judge one NFR evaluation set."""

    nfr_id: str
    capability: str
    feature_id: str
    primary_bar: MetricBar
    secondary_bars: tuple[MetricBar, ...]
    cost_ceiling_usd: float
    cost_unit: str
    compute: Callable[[Sequence[CaseObservation], MetricSpec], RawMetric]


def _tokenize(text: str) -> list[str]:
    return _TOKEN_PATTERN.findall(text.casefold())


def _edit_distance(reference: list[str], hypothesis: list[str]) -> int:
    previous = list(range(len(hypothesis) + 1))
    for ref_index, ref_token in enumerate(reference, start=1):
        current = [ref_index]
        for hyp_index, hyp_token in enumerate(hypothesis, start=1):
            substitution_cost = 0 if ref_token == hyp_token else 1
            current.append(
                min(
                    previous[hyp_index] + 1,
                    current[hyp_index - 1] + 1,
                    previous[hyp_index - 1] + substitution_cost,
                )
            )
        previous = current
    return previous[-1]


def _normalize_phrase(value: str) -> str:
    return " ".join(value.casefold().split())


def _require_string(case_id: str, value: Any, field_name: str) -> str:
    if not isinstance(value, str):
        raise MetricError(f"{case_id}: {field_name} must be a string")
    return value


def _require_bool(case_id: str, value: Any, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise MetricError(f"{case_id}: {field_name} must be a boolean")
    return value


def _require_mapping(case_id: str, value: Any, field_name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise MetricError(f"{case_id}: {field_name} must be an object")
    return value


def _require_string_list(case_id: str, value: Any, field_name: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise MetricError(f"{case_id}: {field_name} must be a list of strings")
    return value


def _require_field_items(case_id: str, value: Any, field_name: str) -> set[str]:
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, list) and all(isinstance(item, str) for item in value):
        items = value
    else:
        raise MetricError(f"{case_id}: {field_name} must be a string or list of strings")
    return {_normalize_phrase(item) for item in items if item.strip()}


def _require_ratings(case_id: str, value: Any) -> list[float]:
    if not isinstance(value, list) or not value:
        raise MetricError(f"{case_id}: ratings must be a non-empty list")
    ratings: list[float] = []
    for rating in value:
        if isinstance(rating, bool) or not isinstance(rating, (int, float)):
            raise MetricError(f"{case_id}: rating must be numeric")
        if rating < 1 or rating > 5:
            raise MetricError(f"{case_id}: rating must be between 1 and 5")
        ratings.append(float(rating))
    return ratings


def _secondary_bar(spec: MetricSpec, name: str) -> MetricBar:
    for bar in spec.secondary_bars:
        if bar.name == name:
            return bar
    raise MetricError(f"{spec.nfr_id}: missing declared secondary bar {name}")


def _compute_wer(observations: Sequence[CaseObservation], spec: MetricSpec) -> RawMetric:
    total_errors = 0
    total_reference_words = 0
    passed_cases = 0
    failing: list[FailingCase] = []
    bar = spec.primary_bar
    for observation in observations:
        case_id = observation.case.case_id
        reference = _require_string(
            case_id, observation.case.expected.get("reference"), "reference"
        )
        hypothesis = _require_string(case_id, observation.output.get("hypothesis"), "hypothesis")
        reference_tokens = _tokenize(reference)
        if not reference_tokens:
            raise MetricError(f"{case_id}: reference contains no scored words")
        hypothesis_tokens = _tokenize(hypothesis)
        errors = _edit_distance(reference_tokens, hypothesis_tokens)
        total_errors += errors
        total_reference_words += len(reference_tokens)
        case_wer = errors / len(reference_tokens)
        if bar.passes(case_wer):
            passed_cases += 1
        else:
            failing.append(
                FailingCase(
                    case_id=case_id,
                    reason="word_error_rate_above_bar",
                    details={
                        "errors": errors,
                        "reference_words": len(reference_tokens),
                        "word_error_rate": case_wer,
                    },
                )
            )
    return RawMetric(
        primary_value=total_errors / total_reference_words,
        secondary_values={},
        passed_cases=passed_cases,
        failing_cases=failing,
    )


def _compute_field_f1(observations: Sequence[CaseObservation], spec: MetricSpec) -> RawMetric:
    total_tp = 0
    total_fp = 0
    total_fn = 0
    passed_cases = 0
    failing: list[FailingCase] = []
    bar = spec.primary_bar
    for observation in observations:
        case_id = observation.case.case_id
        expected = _require_mapping(case_id, observation.case.expected.get("fields"), "fields")
        output = _require_mapping(case_id, observation.output.get("fields"), "fields")
        case_tp = case_fp = case_fn = 0
        expected_item_count = 0
        for field_name in _EXTRACTION_FIELDS:
            if field_name not in expected:
                raise MetricError(f"{case_id}: expected field {field_name!r} is missing")
            expected_items = _require_field_items(
                case_id, expected[field_name], f"expected.fields.{field_name}"
            )
            output_items = _require_field_items(
                case_id, output.get(field_name, ""), f"output.fields.{field_name}"
            )
            expected_item_count += len(expected_items)
            case_tp += len(expected_items & output_items)
            case_fp += len(output_items - expected_items)
            case_fn += len(expected_items - output_items)
        if expected_item_count == 0:
            raise MetricError(f"{case_id}: expected fields contain no labelled items")
        total_tp += case_tp
        total_fp += case_fp
        total_fn += case_fn
        denominator = 2 * case_tp + case_fp + case_fn
        case_f1 = 0.0 if denominator == 0 else (2 * case_tp) / denominator
        if bar.passes(case_f1):
            passed_cases += 1
        else:
            failing.append(
                FailingCase(
                    case_id=case_id,
                    reason="field_f1_below_bar",
                    details={
                        "field_f1": case_f1,
                        "true_positives": case_tp,
                        "false_positives": case_fp,
                        "false_negatives": case_fn,
                    },
                )
            )
    denominator = 2 * total_tp + total_fp + total_fn
    if denominator == 0:
        raise MetricError(f"{spec.nfr_id}: no labelled field items to score")
    return RawMetric(
        primary_value=(2 * total_tp) / denominator,
        secondary_values={},
        passed_cases=passed_cases,
        failing_cases=failing,
    )


def _compute_grounding(observations: Sequence[CaseObservation], spec: MetricSpec) -> RawMetric:
    expected_supported_count = 0
    grounded_count = 0
    unsupported_shown = 0
    passed_cases = 0
    failing: list[FailingCase] = []
    unsupported_bar = _secondary_bar(spec, "unsupported_claims_shown")
    for observation in observations:
        case_id = observation.case.case_id
        supported = _require_bool(
            case_id, observation.case.expected.get("supported"), "expected.supported"
        )
        valid_sources = set(
            _require_string_list(
                case_id,
                observation.case.expected.get("valid_source_ids"),
                "expected.valid_source_ids",
            )
        )
        shown = _require_bool(case_id, observation.output.get("shown"), "output.shown")
        citation_id = observation.output.get("citation_id")
        if citation_id is not None and not isinstance(citation_id, str):
            raise MetricError(f"{case_id}: output.citation_id must be a string or null")
        valid_citation = isinstance(citation_id, str) and citation_id in valid_sources
        if supported:
            expected_supported_count += 1
            grounded = shown and valid_citation
            if grounded:
                grounded_count += 1
            case_passed = grounded
        else:
            if shown:
                unsupported_shown += 1
            case_passed = not shown
        if case_passed:
            passed_cases += 1
        else:
            reason = (
                "unsupported_claim_shown" if supported is False and shown else "claim_not_grounded"
            )
            failing.append(
                FailingCase(
                    case_id=case_id,
                    reason=reason,
                    details={
                        "supported": supported,
                        "shown": shown,
                        "valid_citation": valid_citation,
                    },
                )
            )
    if expected_supported_count == 0:
        raise MetricError(f"{spec.nfr_id}: dataset has no supported claims to ground")
    grounded_rate = grounded_count / expected_supported_count
    if not unsupported_bar.passes(unsupported_shown) and not any(
        case.reason == "unsupported_claim_shown" for case in failing
    ):
        raise MetricError(f"{spec.nfr_id}: inconsistent unsupported claim accounting")
    return RawMetric(
        primary_value=grounded_rate,
        secondary_values={"unsupported_claims_shown": float(unsupported_shown)},
        passed_cases=passed_cases,
        failing_cases=failing,
    )


def _compute_follow_up(observations: Sequence[CaseObservation], spec: MetricSpec) -> RawMetric:
    in_scope_cases = 0
    correct_answers = 0
    out_of_scope_cases = 0
    correct_refusals = 0
    passed_cases = 0
    failing: list[FailingCase] = []
    for observation in observations:
        case_id = observation.case.case_id
        in_scope = _require_bool(
            case_id, observation.case.expected.get("in_scope"), "expected.in_scope"
        )
        refused = _require_bool(case_id, observation.output.get("refused"), "output.refused")
        answer = observation.output.get("answer")
        if answer is not None and not isinstance(answer, str):
            raise MetricError(f"{case_id}: output.answer must be a string or null")
        if in_scope:
            in_scope_cases += 1
            accepted = [
                _normalize_phrase(item)
                for item in _require_string_list(
                    case_id,
                    observation.case.expected.get("accepted_answers"),
                    "expected.accepted_answers",
                )
                if item.strip()
            ]
            if not accepted:
                raise MetricError(f"{case_id}: accepted_answers must not be empty")
            correct = (
                not refused
                and isinstance(answer, str)
                and _normalize_phrase(answer) in accepted
            )
            if correct:
                correct_answers += 1
                passed_cases += 1
            else:
                reason = "in_scope_refused" if refused else "answer_incorrect"
                failing.append(FailingCase(case_id=case_id, reason=reason))
        else:
            out_of_scope_cases += 1
            correct = refused
            if correct:
                correct_refusals += 1
                passed_cases += 1
            else:
                failing.append(FailingCase(case_id=case_id, reason="out_of_scope_not_refused"))
    if in_scope_cases == 0 or out_of_scope_cases == 0:
        raise MetricError(
            f"{spec.nfr_id}: dataset must include both in-scope and out-of-scope questions"
        )
    return RawMetric(
        primary_value=correct_answers / in_scope_cases,
        secondary_values={"out_of_scope_refusal_rate": correct_refusals / out_of_scope_cases},
        passed_cases=passed_cases,
        failing_cases=failing,
    )


def _compute_rating(observations: Sequence[CaseObservation], spec: MetricSpec) -> RawMetric:
    total_rating = 0.0
    total_ratings = 0
    passed_cases = 0
    failing: list[FailingCase] = []
    bar = spec.primary_bar
    for observation in observations:
        case_id = observation.case.case_id
        ratings = _require_ratings(case_id, observation.output.get("ratings"))
        case_average = sum(ratings) / len(ratings)
        total_rating += sum(ratings)
        total_ratings += len(ratings)
        if bar.passes(case_average):
            passed_cases += 1
        else:
            failing.append(
                FailingCase(
                    case_id=case_id,
                    reason="intelligibility_below_bar",
                    details={"average_rating": case_average, "rater_count": len(ratings)},
                )
            )
    return RawMetric(
        primary_value=total_rating / total_ratings,
        secondary_values={},
        passed_cases=passed_cases,
        failing_cases=failing,
    )


def _compute_escalation(observations: Sequence[CaseObservation], spec: MetricSpec) -> RawMetric:
    correct = 0
    passed_cases = 0
    failing: list[FailingCase] = []
    bar = spec.primary_bar
    for observation in observations:
        case_id = observation.case.case_id
        expected = _require_string(
            case_id, observation.case.expected.get("label"), "expected.label"
        )
        if expected not in _ESCALATION_LABELS:
            raise MetricError(f"{case_id}: unknown escalation label {expected!r}")
        predicted = _require_string(case_id, observation.output.get("label"), "output.label")
        if predicted == expected:
            correct += 1
            passed_cases += 1
        else:
            failing.append(
                FailingCase(
                    case_id=case_id,
                    reason="classification_mismatch",
                    details={"expected_label": expected, "predicted_label": predicted},
                )
            )
    metric_value = correct / len(observations)
    if not bar.passes(metric_value) and len(failing) == 0:
        raise MetricError(f"{spec.nfr_id}: inconsistent classification accounting")
    return RawMetric(
        primary_value=metric_value,
        secondary_values={},
        passed_cases=passed_cases,
        failing_cases=failing,
    )


def _compute_photo_fields(observations: Sequence[CaseObservation], spec: MetricSpec) -> RawMetric:
    total_fields = 0
    correct_fields = 0
    passed_cases = 0
    failing: list[FailingCase] = []
    bar = spec.primary_bar
    for observation in observations:
        case_id = observation.case.case_id
        expected = _require_mapping(case_id, observation.case.expected.get("fields"), "fields")
        output = _require_mapping(case_id, observation.output.get("fields"), "fields")
        case_correct = 0
        mismatched: list[str] = []
        for field_name in _PHOTO_FIELDS:
            expected_value = _normalize_phrase(
                _require_string(
                    case_id, expected.get(field_name), f"expected.fields.{field_name}"
                )
            )
            output_raw = output.get(field_name, "")
            output_value = _normalize_phrase(
                _require_string(case_id, output_raw, f"output.fields.{field_name}")
            )
            if expected_value == output_value:
                case_correct += 1
            else:
                mismatched.append(field_name)
        total_fields += len(_PHOTO_FIELDS)
        correct_fields += case_correct
        case_accuracy = case_correct / len(_PHOTO_FIELDS)
        if bar.passes(case_accuracy):
            passed_cases += 1
        else:
            failing.append(
                FailingCase(
                    case_id=case_id,
                    reason="photo_field_accuracy_below_bar",
                    details={
                        "correct_fields": case_correct,
                        "field_count": len(_PHOTO_FIELDS),
                        "mismatched_fields": ",".join(mismatched),
                    },
                )
            )
    return RawMetric(
        primary_value=correct_fields / total_fields,
        secondary_values={},
        passed_cases=passed_cases,
        failing_cases=failing,
    )


METRIC_REGISTRY: dict[str, MetricSpec] = {
    "NFR-024": MetricSpec(
        nfr_id="NFR-024",
        capability="asr",
        feature_id="FEAT-003",
        primary_bar=MetricBar("word_error_rate", "<=", 0.15, "rate"),
        secondary_bars=(),
        cost_ceiling_usd=0.006,
        cost_unit="audio_minute",
        compute=_compute_wer,
    ),
    "NFR-025": MetricSpec(
        nfr_id="NFR-025",
        capability="llm",
        feature_id="FEAT-004",
        primary_bar=MetricBar("field_f1", ">=", 0.85, "f1"),
        secondary_bars=(),
        cost_ceiling_usd=0.01,
        cost_unit="visit",
        compute=_compute_field_f1,
    ),
    "NFR-026": MetricSpec(
        nfr_id="NFR-026",
        capability="llm",
        feature_id="FEAT-005",
        primary_bar=MetricBar("grounded_claim_rate", ">=", 0.95, "rate"),
        secondary_bars=(MetricBar("unsupported_claims_shown", "==", 0.0, "claims"),),
        cost_ceiling_usd=0.02,
        cost_unit="visit",
        compute=_compute_grounding,
    ),
    "NFR-027": MetricSpec(
        nfr_id="NFR-027",
        capability="llm",
        feature_id="FEAT-006",
        primary_bar=MetricBar("answer_accuracy", ">=", 0.90, "rate"),
        secondary_bars=(MetricBar("out_of_scope_refusal_rate", ">=", 1.0, "rate"),),
        cost_ceiling_usd=0.005,
        cost_unit="question",
        compute=_compute_follow_up,
    ),
    "NFR-028": MetricSpec(
        nfr_id="NFR-028",
        capability="llm",
        feature_id="FEAT-007",
        primary_bar=MetricBar("intelligibility_average", ">=", 3.0, "rating_1_to_5"),
        secondary_bars=(),
        cost_ceiling_usd=0.01,
        cost_unit="explanation",
        compute=_compute_rating,
    ),
    "NFR-029": MetricSpec(
        nfr_id="NFR-029",
        capability="tts",
        feature_id="FEAT-008",
        primary_bar=MetricBar("intelligibility_average", ">=", 4.0, "rating_1_to_5"),
        secondary_bars=(),
        cost_ceiling_usd=0.02,
        cost_unit="explanation",
        compute=_compute_rating,
    ),
    "NFR-030": MetricSpec(
        nfr_id="NFR-030",
        capability="llm",
        feature_id="FEAT-009",
        primary_bar=MetricBar("classification_accuracy", ">=", 0.90, "rate"),
        secondary_bars=(),
        cost_ceiling_usd=0.002,
        cost_unit="request",
        compute=_compute_escalation,
    ),
    "NFR-031": MetricSpec(
        nfr_id="NFR-031",
        capability="llm",
        feature_id="FEAT-010",
        primary_bar=MetricBar("field_accuracy", ">=", 0.90, "rate"),
        secondary_bars=(),
        cost_ceiling_usd=0.01,
        cost_unit="photo",
        compute=_compute_photo_fields,
    ),
}

MONTHLY_COST_BAR = MetricBar("monthly_operating_cost_usd", "<=", 10.0, "USD")


def get_metric_spec(nfr_id: str) -> MetricSpec:
    """Return the registered metric definition or raise for an unsupported NFR."""
    try:
        return METRIC_REGISTRY[nfr_id]
    except KeyError as exc:
        raise MetricError(f"unsupported NFR identifier {nfr_id!r}") from exc


def evaluate_metric(nfr_id: str, observations: Sequence[CaseObservation]) -> MetricResult:
    """Compute the primary metric and every secondary bar for an NFR."""
    if not observations:
        raise MetricError(f"{nfr_id}: cannot score an empty case set")
    spec = get_metric_spec(nfr_id)
    raw = spec.compute(observations, spec)
    expected_secondary_names = {bar.name for bar in spec.secondary_bars}
    if set(raw.secondary_values) != expected_secondary_names:
        raise MetricError(f"{nfr_id}: secondary metric names do not match the registry")
    additional_checks = [
        MetricCheck(
            name=bar.name,
            value=raw.secondary_values[bar.name],
            comparator=bar.comparator,
            threshold=bar.threshold,
            unit=bar.unit,
            passed=bar.passes(raw.secondary_values[bar.name]),
        )
        for bar in spec.secondary_bars
    ]
    primary_passed = spec.primary_bar.passes(raw.primary_value)
    passed = primary_passed and all(check.passed for check in additional_checks)
    sample_size = len(observations)
    return MetricResult(
        nfr_id=spec.nfr_id,
        feature_id=spec.feature_id,
        metric_name=spec.primary_bar.name,
        metric_value=raw.primary_value,
        threshold=spec.primary_bar.threshold_model(),
        sample_size=sample_size,
        pass_rate=raw.passed_cases / sample_size,
        passed=passed,
        failing_cases=raw.failing_cases,
        additional_checks=additional_checks,
    )


def evaluate_monthly_cost(monthly_cost_usd: float) -> MetricCheck:
    """Check monthly operating cost against the NFR-041 budget."""
    if monthly_cost_usd < 0:
        raise MetricError("monthly_cost_usd must be non-negative")
    return MetricCheck(
        name=MONTHLY_COST_BAR.name,
        value=monthly_cost_usd,
        comparator=MONTHLY_COST_BAR.comparator,
        threshold=MONTHLY_COST_BAR.threshold,
        unit=MONTHLY_COST_BAR.unit,
        passed=MONTHLY_COST_BAR.passes(monthly_cost_usd),
    )
