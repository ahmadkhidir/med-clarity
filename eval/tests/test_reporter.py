"""Tests for deterministic report serialization, storage, and summaries."""

from __future__ import annotations

import pytest

from runner.datasets import load_dataset
from runner.errors import ReporterError
from runner.pipeline import run_evaluation
from runner.providers import load_recorded_provider
from runner.reporter import (
    load_report,
    render_summary,
    report_filename,
    serialize_report,
    write_report,
)
from runner.schema import FailingCase, MetricCheck


def _report(manifest, dataset_dir, recorded_provider_path, nfr_file="nfr-024.json"):
    dataset = load_dataset(dataset_dir / nfr_file)
    provider = load_recorded_provider(recorded_provider_path, manifest, dataset.dataset_id)
    return run_evaluation(manifest, dataset, provider, monthly_cost_usd=9.5)


def _failing_report(manifest, dataset_dir, recorded_provider_path):
    dataset = load_dataset(dataset_dir / "nfr-025.json")
    provider = load_recorded_provider(recorded_provider_path, manifest, dataset.dataset_id)
    return run_evaluation(manifest, dataset, provider, monthly_cost_usd=10.5)


def test_serialization_is_stable_and_contains_required_fields(
    manifest, dataset_dir, recorded_provider_path
):
    report = _report(manifest, dataset_dir, recorded_provider_path)
    serialized = serialize_report(report)
    assert serialized == serialize_report(report)
    assert '"sample_size"' in serialized
    assert '"pass_rate"' in serialized
    assert '"metric_value"' in serialized
    assert '"threshold"' in serialized
    assert '"failing_cases"' in serialized
    assert '"manifest"' in serialized
    assert serialized.index('"dataset"') < serialized.index('"manifest"')
    assert serialized.index('"manifest"') < serialized.index('"passed"')


def test_write_and_load_round_trip_and_overwrite_guard(
    tmp_path, manifest, dataset_dir, recorded_provider_path
):
    report = _report(manifest, dataset_dir, recorded_provider_path)
    path = write_report(report, tmp_path)
    assert path == tmp_path / f"{report.run_id}.json"
    loaded = load_report(path)
    assert loaded == report
    assert serialize_report(loaded) == serialize_report(report)

    with pytest.raises(ReporterError, match="already exists"):
        write_report(report, tmp_path)
    overwritten = write_report(report, tmp_path, overwrite=True)
    assert overwritten == path


def test_report_filename_rejects_unsafe_run_ids():
    assert report_filename("run-1") == "run-1.json"
    for bad in ("../escape", "a/b", ".", "..", "with space", ""):
        with pytest.raises(ReporterError, match="not safe"):
            report_filename(bad)


def test_write_and_load_report_error_branches(
    tmp_path, manifest, dataset_dir, recorded_provider_path
):
    report = _report(manifest, dataset_dir, recorded_provider_path)
    with pytest.raises(ReporterError, match="unable to read"):
        load_report(tmp_path / "missing.json")
    invalid = tmp_path / "invalid.json"
    invalid.write_text("{", encoding="utf-8")
    with pytest.raises(ReporterError, match="not valid JSON"):
        load_report(invalid)
    bad_shape = tmp_path / "bad-shape.json"
    bad_shape.write_text('{"run_id": 1}', encoding="utf-8")
    with pytest.raises(ReporterError, match="failed validation"):
        load_report(bad_shape)

    blocking_file = tmp_path / "not-a-directory"
    blocking_file.write_text("x", encoding="utf-8")
    with pytest.raises(ReporterError, match="unable to write"):
        write_report(report, blocking_file)


def test_summary_includes_pass_fields_checks_costs_and_failing_cases(
    manifest, dataset_dir, recorded_provider_path
):
    summary = render_summary(_report(manifest, dataset_dir, recorded_provider_path))
    assert "NFR-024 FEAT-003: word_error_rate" in summary
    assert "Sample size: 3" in summary
    assert "Pass rate: 0.3333" in summary
    assert "Cost: $0.004000 per audio_minute" in summary
    assert "Monthly cost: $9.50" in summary
    assert "Failing cases:" in summary
    assert "- nfr024-c1: word_error_rate_above_bar" in summary


def test_summary_for_failing_run_shows_all_failed_bars(
    manifest, dataset_dir, recorded_provider_path
):
    report = _failing_report(manifest, dataset_dir, recorded_provider_path)
    assert report.passed is False
    summary = render_summary(report)
    assert summary.startswith("Run ")
    assert ": FAIL" in summary
    assert "Monthly cost: $10.50" in summary
    assert "[FAIL]" in summary
    assert "- nfr025-c2: field_f1_below_bar" in summary

    with_checks = report.model_copy(
        update={
            "result": report.result.model_copy(
                update={
                    "passed": False,
                    "additional_checks": [
                        MetricCheck(
                            name="unsupported_claims_shown",
                            value=1.0,
                            comparator="==",
                            threshold=0.0,
                            unit="claims",
                            passed=False,
                        )
                    ],
                    "failing_cases": [
                        FailingCase(
                            case_id="c1",
                            reason="unsupported_claim_shown",
                            details={"shown": True},
                        )
                    ],
                    "cost_per_unit_usd": 0.02,
                    "cost_ceiling_per_unit_usd": 0.01,
                    "cost_unit": "visit",
                    "cost_passed": False,
                }
            )
        }
    )
    detailed = render_summary(with_checks)
    assert "Check unsupported_claims_shown: 1.0000" in detailed
    assert "Cost: $0.020000 per visit" in detailed
    assert "- c1: unsupported_claim_shown (shown=True)" in detailed
    assert detailed.count("[FAIL]") == 3
