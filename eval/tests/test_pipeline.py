"""End-to-end deterministic runner tests against offline recorded fixtures."""

from __future__ import annotations

import json
import socket

import pytest

from runner.datasets import load_dataset
from runner.errors import (
    HarnessError,
    ManifestMismatchError,
    ManifestPinError,
    ProviderError,
)
from runner.manifest import load_manifest
from runner.pipeline import run_evaluation
from runner.providers import ProviderOutput, RecordedProvider, load_recorded_provider
from runner.reporter import serialize_report
from runner.schema import Dataset, ReleaseManifest


class _UnexpectedProvider:
    def verify_manifest(self, manifest: ReleaseManifest) -> None:
        raise AssertionError("provider must not be contacted when gating fails")

    def predict(self, case):
        raise AssertionError("provider must not be contacted when gating fails")


def _dataset_paths(dataset_dir):
    return sorted(dataset_dir.glob("*.json"))


def _run_fixture(manifest, dataset_path, recorded_provider_path):
    dataset = load_dataset(dataset_path)
    provider = load_recorded_provider(recorded_provider_path, manifest, dataset.dataset_id)
    return dataset, run_evaluation(manifest, dataset, provider)


def test_all_nfr_fixtures_run_offline(monkeypatch, manifest, dataset_dir, recorded_provider_path):
    def _blocked_socket(*args, **kwargs):
        raise RuntimeError("live network access is forbidden in tests")

    monkeypatch.setattr(socket, "socket", _blocked_socket)
    reports = {}
    for path in _dataset_paths(dataset_dir):
        _, report = _run_fixture(manifest, path, recorded_provider_path)
        reports[report.result.nfr_id] = report

    assert set(reports) == {f"NFR-{number:03d}" for number in range(24, 32)}
    assert all(report.passed for report in reports.values())

    wer = reports["NFR-024"]
    assert wer.result.metric_value == pytest.approx(3 / 27)
    assert wer.result.sample_size == 3
    assert wer.result.pass_rate == pytest.approx(1 / 3)
    assert [case.case_id for case in wer.result.failing_cases] == ["nfr024-c1", "nfr024-c3"]
    assert wer.total_cost_usd == pytest.approx(0.014)
    assert wer.result.cost_per_unit_usd == pytest.approx(0.014 / 3.5)
    assert wer.result.cost_passed is True
    assert wer.result.cost_unit == "audio_minute"

    assert reports["NFR-025"].result.metric_value == pytest.approx(20 / 22)
    assert reports["NFR-025"].result.pass_rate == pytest.approx(0.5)
    assert reports["NFR-026"].result.metric_value == 1.0
    assert reports["NFR-026"].result.additional_checks[0].value == 0.0
    assert reports["NFR-027"].result.metric_value == 1.0
    assert reports["NFR-027"].result.additional_checks[0].value == 1.0
    assert reports["NFR-028"].result.metric_value == pytest.approx(3.6)
    assert reports["NFR-029"].result.metric_value == pytest.approx(4.3)
    assert reports["NFR-030"].result.metric_value == 1.0
    assert reports["NFR-031"].result.metric_value == pytest.approx(11 / 12)
    assert reports["NFR-031"].result.pass_rate == pytest.approx(0.75)
    assert reports["NFR-025"].total_cost_usd is None
    assert reports["NFR-025"].result.cost_passed is None


def test_repeated_runs_are_byte_identical(manifest, dataset_dir, recorded_provider_path):
    path = dataset_dir / "nfr-025.json"
    first_dataset, first = _run_fixture(manifest, path, recorded_provider_path)
    second_dataset, second = _run_fixture(manifest, path, recorded_provider_path)
    assert first_dataset.fingerprint() == second_dataset.fingerprint()
    assert first.run_id == second.run_id
    assert serialize_report(first) == serialize_report(second)


def test_dataset_manifest_mismatch_fails_before_provider(manifest, dataset_dir):
    dataset = load_dataset(dataset_dir / "nfr-030.json")
    mismatched = dataset.model_copy(update={"evaluated_manifest_fingerprint": "0" * 64})
    assert isinstance(mismatched, Dataset)
    with pytest.raises(ManifestMismatchError, match="was evaluated against manifest"):
        run_evaluation(manifest, mismatched, _UnexpectedProvider())


def test_provider_manifest_mismatch_fails_before_scoring(manifest, dataset_dir):
    dataset = load_dataset(dataset_dir / "nfr-030.json")
    provider = RecordedProvider("0" * 64, dataset.dataset_id, {})
    with pytest.raises(ManifestMismatchError, match="recorded fixture"):
        run_evaluation(manifest, dataset, provider)


def test_missing_capability_pin_fails(manifest_path, dataset_dir, recorded_provider_path):
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    del payload["model_pins"]["tts"]
    without_tts = ReleaseManifest.model_validate(payload)
    dataset = load_dataset(dataset_dir / "nfr-029.json")
    dataset = dataset.model_copy(
        update={"evaluated_manifest_fingerprint": without_tts.fingerprint()}
    )
    fixture = json.loads(recorded_provider_path.read_text(encoding="utf-8"))
    entries = fixture["datasets"][dataset.dataset_id]["responses"]
    responses = {
        case_id: ProviderOutput.model_validate(entry) for case_id, entry in entries.items()
    }
    provider = RecordedProvider(without_tts.fingerprint(), dataset.dataset_id, responses)
    with pytest.raises(ManifestPinError, match="requires a pinned 'tts' model"):
        run_evaluation(without_tts, dataset, provider)
    report = run_evaluation(without_tts, dataset, provider, require_pin=False)
    assert report.result.nfr_id == "NFR-029"


def test_blank_run_id_and_monthly_cost_bar(manifest, dataset_dir, recorded_provider_path):
    dataset = load_dataset(dataset_dir / "nfr-030.json")
    provider = load_recorded_provider(recorded_provider_path, manifest, dataset.dataset_id)
    with pytest.raises(HarnessError, match="run_id must not be blank"):
        run_evaluation(manifest, dataset, provider, run_id="   ")

    at_limit = run_evaluation(manifest, dataset, provider, monthly_cost_usd=10.0)
    assert at_limit.monthly_budget_usd == 10.0
    assert at_limit.monthly_budget_passed is True
    assert at_limit.passed is True

    over_limit = run_evaluation(manifest, dataset, provider, monthly_cost_usd=10.01)
    assert over_limit.monthly_budget_passed is False
    assert over_limit.passed is False


def _nfr024_dataset(dataset_dir):
    return load_dataset(dataset_dir / "nfr-024.json")


def test_cost_over_ceiling_fails_report_but_not_quality_bar(manifest, dataset_dir):
    dataset = _nfr024_dataset(dataset_dir)
    responses = {
        case.case_id: ProviderOutput(
            output={"hypothesis": case.expected["reference"]},
            cost_usd=0.1,
        )
        for case in dataset.cases
    }
    provider = RecordedProvider(manifest.fingerprint(), dataset.dataset_id, responses)
    report = run_evaluation(manifest, dataset, provider)
    assert report.result.metric_value == 0.0
    assert report.result.passed is True
    assert report.result.cost_passed is False
    assert report.result.cost_per_unit_usd == pytest.approx(0.3 / 3.5)
    assert report.passed is False


def test_partial_cost_data_and_missing_response_are_provider_errors(
    manifest, dataset_dir, recorded_provider_path
):
    dataset = _nfr024_dataset(dataset_dir)
    fixture = json.loads(recorded_provider_path.read_text(encoding="utf-8"))
    entries = fixture["datasets"][dataset.dataset_id]["responses"]
    responses = {
        case_id: ProviderOutput.model_validate(entry) for case_id, entry in entries.items()
    }
    first_id = dataset.cases[0].case_id
    responses[first_id] = ProviderOutput(**responses[first_id].model_dump(exclude={"cost_usd"}))
    provider = RecordedProvider(manifest.fingerprint(), dataset.dataset_id, responses)
    with pytest.raises(ProviderError, match="every case must include cost_usd"):
        run_evaluation(manifest, dataset, provider)

    missing = RecordedProvider(
        manifest.fingerprint(),
        dataset.dataset_id,
        {key: value for key, value in responses.items() if key != first_id},
    )
    with pytest.raises(ProviderError, match="has no response for case"):
        run_evaluation(manifest, dataset, missing)


def test_load_manifest_fixture_from_path(manifest_path):
    manifest = load_manifest(manifest_path)
    assert (
        manifest.fingerprint()
        == "2a285e289fd1c838d851ca6123a9046eae62e9adba5fe9b5a812e986402b4c0a"
    )
