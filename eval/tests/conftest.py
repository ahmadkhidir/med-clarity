"""Shared paths and helpers for the evaluation harness tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

EVAL_ROOT = Path(__file__).resolve().parent.parent
if str(EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(EVAL_ROOT))

FIXTURES_DIR = EVAL_ROOT / "fixtures"
DATASETS_DIR = FIXTURES_DIR / "datasets"
MANIFEST_PATH = FIXTURES_DIR / "manifest.json"
RECORDED_PROVIDER_PATH = FIXTURES_DIR / "providers" / "recorded_responses.json"


@pytest.fixture
def manifest_path() -> Path:
    return MANIFEST_PATH


@pytest.fixture
def manifest():
    from runner.manifest import load_manifest

    return load_manifest(MANIFEST_PATH)


@pytest.fixture
def dataset_dir() -> Path:
    return DATASETS_DIR


@pytest.fixture
def recorded_provider_path() -> Path:
    return RECORDED_PROVIDER_PATH
