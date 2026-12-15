"""Tests for read-only dataset loading and validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from runner.datasets import DatasetLoader, load_dataset
from runner.errors import DatasetError, MetricError


def test_all_fixture_datasets_load_and_are_synthetic(dataset_dir):
    loader = DatasetLoader(dataset_dir)
    datasets = loader.load_all()
    assert len(datasets) == 8
    assert {dataset.nfr_id for dataset in datasets} == {
        f"NFR-{number:03d}" for number in range(24, 32)
    }
    assert all(dataset.provenance == "synthetic" for dataset in datasets)
    assert all(dataset.fingerprint() for dataset in datasets)


def test_loader_lookup_by_id_and_nfr(dataset_dir):
    loader = DatasetLoader(dataset_dir)
    dataset = loader.load_dataset("nfr-024-synthetic-v1")
    assert dataset.nfr_id == "NFR-024"
    assert [item.dataset_id for item in loader.load_for_nfr("NFR-031")] == [
        "nfr-031-synthetic-v1"
    ]
    with pytest.raises(DatasetError, match="not found"):
        loader.load_dataset("nfr-999-synthetic-v1")
    with pytest.raises(DatasetError, match="no dataset found"):
        loader.load_for_nfr("NFR-041")


def test_empty_or_missing_dataset_directory_returns_no_datasets(tmp_path):
    loader = DatasetLoader(tmp_path / "missing")
    assert loader.load_all() == []
    existing = tmp_path / "datasets"
    existing.mkdir()
    assert DatasetLoader(existing).load_all() == []


def _valid_payload() -> dict:
    return {
        "dataset_id": "synthetic-unit-v1",
        "nfr_id": "NFR-030",
        "version": "v1",
        "provenance": "synthetic",
        "evaluated_manifest_fingerprint": "a" * 64,
        "cases": [{"case_id": "c1", "expected": {"label": "answerable"}}],
    }


def test_duplicate_case_ids_and_invalid_fields_are_rejected(tmp_path):
    payload = _valid_payload()
    payload["cases"].append({"case_id": "c1", "expected": {"label": "unclear"}})
    path = tmp_path / "duplicate.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DatasetError, match="duplicate case_id"):
        load_dataset(path)

    payload = _valid_payload()
    payload["nfr_id"] = "bad-anchor"
    path = tmp_path / "bad-anchor.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DatasetError, match="failed validation"):
        load_dataset(path)

    payload = _valid_payload()
    payload["provenance"] = "raw"
    path = tmp_path / "bad-provenance.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DatasetError, match="failed validation"):
        load_dataset(path)

    payload = _valid_payload()
    payload["cases"] = []
    path = tmp_path / "no-cases.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DatasetError, match="failed validation"):
        load_dataset(path)


def test_unregistered_nfr_and_io_errors_are_rejected(tmp_path):
    payload = _valid_payload()
    payload["nfr_id"] = "NFR-099"
    path = tmp_path / "unknown.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(MetricError, match="unsupported NFR"):
        load_dataset(path)

    with pytest.raises(DatasetError, match="unable to read"):
        load_dataset(tmp_path / "missing.json")

    invalid = tmp_path / "invalid.json"
    invalid.write_text("{", encoding="utf-8")
    with pytest.raises(DatasetError, match="not valid JSON"):
        load_dataset(invalid)


def test_duplicate_dataset_ids_in_directory_are_rejected(tmp_path):
    payload = _valid_payload()
    for name in ("a.json", "b.json"):
        (tmp_path / name).write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DatasetError, match="duplicate dataset_id"):
        DatasetLoader(Path(tmp_path)).load_all()
