"""Deterministic provider adapters backed only by recorded offline fixtures."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from runner.errors import ManifestMismatchError, ProviderError
from runner.schema import DatasetCase, ReleaseManifest


class ProviderOutput(BaseModel):
    """Output and optional metered cost for one evaluation case."""

    model_config = ConfigDict(extra="forbid")

    output: dict[str, Any]
    cost_usd: float | None = Field(default=None, ge=0)

    @field_validator("cost_usd")
    @classmethod
    def _finite_cost(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("cost_usd must be finite")
        return value


class PredictionProvider(Protocol):
    """Interface the runner uses to obtain per-case model output."""

    def verify_manifest(self, manifest: ReleaseManifest) -> None: ...

    def predict(self, case: DatasetCase) -> ProviderOutput: ...


class RecordedDatasetFixture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    responses: dict[str, ProviderOutput]


class RecordedFixture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manifest_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    datasets: dict[str, RecordedDatasetFixture]


class RecordedProvider:
    """In-process replay of a recorded provider fixture for one dataset."""

    def __init__(
        self,
        manifest_fingerprint: str,
        dataset_id: str,
        responses: dict[str, ProviderOutput],
    ) -> None:
        self.manifest_fingerprint = manifest_fingerprint
        self.dataset_id = dataset_id
        self._responses = responses

    def verify_manifest(self, manifest: ReleaseManifest) -> None:
        actual = manifest.fingerprint()
        if actual != self.manifest_fingerprint:
            raise ManifestMismatchError(
                f"recorded fixture for {self.dataset_id} was produced under manifest "
                f"{self.manifest_fingerprint}, not {actual}"
            )

    def predict(self, case: DatasetCase) -> ProviderOutput:
        try:
            return self._responses[case.case_id]
        except KeyError as exc:
            raise ProviderError(
                f"recorded fixture for {self.dataset_id} has no response for case {case.case_id}"
            ) from exc


def load_recorded_provider(
    path: Path, manifest: ReleaseManifest, dataset_id: str
) -> RecordedProvider:
    """Load a recorded provider fixture and verify its manifest pin before scoring."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ProviderError(f"unable to read recorded fixture at {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ProviderError(f"recorded fixture at {path} is not valid JSON: {exc}") from exc
    try:
        fixture = RecordedFixture.model_validate(payload)
    except ValidationError as exc:
        raise ProviderError(f"recorded fixture at {path} failed validation: {exc}") from exc
    if fixture.manifest_fingerprint != manifest.fingerprint():
        raise ManifestMismatchError(
            f"recorded fixture at {path} was produced under manifest "
            f"{fixture.manifest_fingerprint}, not {manifest.fingerprint()}"
        )
    try:
        dataset_fixture = fixture.datasets[dataset_id]
    except KeyError as exc:
        raise ProviderError(f"recorded fixture at {path} has no dataset {dataset_id!r}") from exc
    return RecordedProvider(
        manifest_fingerprint=fixture.manifest_fingerprint,
        dataset_id=dataset_id,
        responses=dataset_fixture.responses,
    )
