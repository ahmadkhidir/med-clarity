"""Tests for recorded provider fixture loading and validation."""

from __future__ import annotations

import json

import pytest

from runner.errors import ManifestMismatchError, ProviderError
from runner.providers import RecordedProvider, load_recorded_provider
from runner.schema import DatasetCase


def test_load_recorded_provider_returns_responses(manifest, recorded_provider_path):
    provider = load_recorded_provider(recorded_provider_path, manifest, "nfr-030-synthetic-v1")
    case = DatasetCase(case_id="nfr030-c1", expected={"label": "answerable"})
    assert provider.predict(case).output == {"label": "answerable"}


def test_recorded_fixture_manifest_mismatch_is_rejected(
    tmp_path, manifest, recorded_provider_path
):
    payload = json.loads(recorded_provider_path.read_text(encoding="utf-8"))
    payload["manifest_fingerprint"] = "b" * 64
    path = tmp_path / "fixture.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ManifestMismatchError):
        load_recorded_provider(path, manifest, "nfr-030-synthetic-v1")


def test_missing_dataset_and_io_errors(tmp_path, manifest, recorded_provider_path):
    with pytest.raises(ProviderError, match="no dataset"):
        load_recorded_provider(recorded_provider_path, manifest, "missing-dataset")
    with pytest.raises(ProviderError, match="unable to read"):
        load_recorded_provider(tmp_path / "missing.json", manifest, "nfr-030-synthetic-v1")
    invalid = tmp_path / "invalid.json"
    invalid.write_text("{", encoding="utf-8")
    with pytest.raises(ProviderError, match="not valid JSON"):
        load_recorded_provider(invalid, manifest, "nfr-030-synthetic-v1")


def test_invalid_fixture_payload_and_cost_validation(tmp_path, manifest):
    invalid = tmp_path / "invalid-shape.json"
    invalid.write_text(json.dumps({"manifest_fingerprint": "short"}), encoding="utf-8")
    with pytest.raises(ProviderError, match="failed validation"):
        load_recorded_provider(invalid, manifest, "nfr-030-synthetic-v1")

    negative_cost = tmp_path / "negative-cost.json"
    payload = {
        "manifest_fingerprint": manifest.fingerprint(),
        "datasets": {
            "nfr-030-synthetic-v1": {
                "responses": {
                    "nfr030-c1": {"output": {"label": "answerable"}, "cost_usd": -1}
                }
            }
        },
    }
    negative_cost.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ProviderError, match="failed validation"):
        load_recorded_provider(negative_cost, manifest, "nfr-030-synthetic-v1")


def test_recorded_provider_verify_manifest_and_missing_case(manifest):
    provider = RecordedProvider(
        manifest.fingerprint(),
        "synthetic-v1",
        {},
    )
    provider.verify_manifest(manifest)
    with pytest.raises(ProviderError, match="has no response"):
        provider.predict(DatasetCase(case_id="c1", expected={}))
    wrong = RecordedProvider("c" * 64, "synthetic-v1", {})
    with pytest.raises(ManifestMismatchError):
        wrong.verify_manifest(manifest)
