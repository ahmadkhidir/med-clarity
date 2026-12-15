"""Tests for pinned release manifest loading and validation."""

from __future__ import annotations

import json
from copy import deepcopy

import pytest
from pydantic import ValidationError

from runner.errors import ManifestPinError
from runner.manifest import load_manifest
from runner.schema import ReleaseManifest


def test_load_fixture_manifest_is_deterministic(manifest_path):
    first = load_manifest(manifest_path)
    second = load_manifest(manifest_path)
    assert first.fingerprint() == second.fingerprint()
    assert set(first.model_pins) == {"asr", "llm", "tts"}
    assert first.policy_version == "2026.12-phase0"


def test_fingerprint_changes_when_a_pin_changes(manifest_path):
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    original = ReleaseManifest.model_validate(payload)
    payload["model_pins"]["llm"]["decoding"]["temperature"] = 0.2
    changed = ReleaseManifest.model_validate(payload)
    assert changed.fingerprint() != original.fingerprint()


@pytest.mark.parametrize("alias", ["latest", "LATEST", "current", "default", "auto", "*"])
def test_unpinned_model_version_is_rejected(manifest_path, alias):
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["model_pins"]["llm"]["model_version"] = alias
    with pytest.raises(ValidationError):
        ReleaseManifest.model_validate(payload)


def test_latest_suffix_model_id_is_rejected(manifest_path):
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["model_pins"]["asr"]["model_id"] = "asr-latest"
    with pytest.raises(ValidationError):
        ReleaseManifest.model_validate(payload)


def test_missing_pin_fields_and_empty_decoding_are_rejected(manifest_path):
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    del payload["model_pins"]["llm"]["provider"]
    with pytest.raises(ValidationError):
        ReleaseManifest.model_validate(payload)

    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["model_pins"]["llm"]["decoding"] = {}
    with pytest.raises(ValidationError):
        ReleaseManifest.model_validate(payload)

    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["model_pins"]["llm"]["decoding"] = {"temperature": None}
    with pytest.raises(ValidationError):
        ReleaseManifest.model_validate(payload)


def test_empty_pins_and_artifact_versions_are_rejected(manifest_path):
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["model_pins"] = {}
    with pytest.raises(ValidationError):
        ReleaseManifest.model_validate(payload)

    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["prompt_versions"] = {}
    with pytest.raises(ValidationError):
        ReleaseManifest.model_validate(payload)

    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["schema_versions"]["answer"] = "latest"
    with pytest.raises(ValidationError):
        ReleaseManifest.model_validate(payload)


def test_load_manifest_wraps_io_json_and_validation_errors(tmp_path, manifest_path):
    with pytest.raises(ManifestPinError, match="unable to read"):
        load_manifest(tmp_path / "missing.json")

    invalid_json = tmp_path / "invalid.json"
    invalid_json.write_text("{", encoding="utf-8")
    with pytest.raises(ManifestPinError, match="not valid JSON"):
        load_manifest(invalid_json)

    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    broken = deepcopy(payload)
    broken["manifest_version"] = "latest"
    broken_path = tmp_path / "broken.json"
    broken_path.write_text(json.dumps(broken), encoding="utf-8")
    with pytest.raises(ManifestPinError, match="failed pin validation"):
        load_manifest(broken_path)
