"""Read-only loading for versioned evaluation datasets."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from runner.errors import DatasetError
from runner.metrics import get_metric_spec
from runner.schema import Dataset

DEFAULT_DATASETS_DIR = Path(__file__).resolve().parent.parent / "datasets"


def load_dataset(path: Path) -> Dataset:
    """Load one dataset JSON file and validate its registry anchor and case ids."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise DatasetError(f"unable to read dataset at {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise DatasetError(f"dataset at {path} is not valid JSON: {exc}") from exc
    try:
        dataset = Dataset.model_validate(payload)
    except ValidationError as exc:
        raise DatasetError(f"dataset at {path} failed validation: {exc}") from exc
    get_metric_spec(dataset.nfr_id)
    return dataset


class DatasetLoader:
    """Discover and load evaluation datasets from a read-only directory."""

    def __init__(self, datasets_dir: Path = DEFAULT_DATASETS_DIR) -> None:
        self.datasets_dir = datasets_dir

    def load_path(self, path: Path) -> Dataset:
        return load_dataset(path)

    def load_all(self) -> list[Dataset]:
        """Load every JSON dataset in sorted filename order."""
        if not self.datasets_dir.exists():
            return []
        datasets = [load_dataset(path) for path in sorted(self.datasets_dir.glob("*.json"))]
        seen_ids: set[str] = set()
        for dataset in datasets:
            if dataset.dataset_id in seen_ids:
                raise DatasetError(f"duplicate dataset_id {dataset.dataset_id!r}")
            seen_ids.add(dataset.dataset_id)
        return datasets

    def load_dataset(self, dataset_id: str) -> Dataset:
        """Return the dataset with the requested id."""
        for dataset in self.load_all():
            if dataset.dataset_id == dataset_id:
                return dataset
        raise DatasetError(f"dataset {dataset_id!r} was not found in {self.datasets_dir}")

    def load_for_nfr(self, nfr_id: str) -> list[Dataset]:
        """Return all datasets declared for an NFR anchor."""
        datasets = [dataset for dataset in self.load_all() if dataset.nfr_id == nfr_id]
        if not datasets:
            raise DatasetError(f"no dataset found for {nfr_id} in {self.datasets_dir}")
        return datasets
