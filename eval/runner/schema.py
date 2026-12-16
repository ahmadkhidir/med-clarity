"""Schemas for pinned manifests, datasets, metrics, and run reports.

The result shape carries every field required to gate a release under NFR-024 through
NFR-031: sample size, pass rate, metric value against its bar, and failing cases.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from runner.serialization import sha256_hex

Comparator = Literal["<=", ">=", "=="]
Provenance = Literal["synthetic", "deidentified"]
UNPINNED_ALIASES = frozenset({"latest", "current", "default", "auto", "*"})


def _require_text(value: str, field_name: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field_name} must not be blank")
    return stripped


def _require_pinned(value: str, field_name: str) -> str:
    stripped = _require_text(value, field_name)
    lowered = stripped.casefold()
    if (
        lowered in UNPINNED_ALIASES
        or lowered.endswith("-latest")
        or lowered.endswith(":latest")
    ):
        raise ValueError(f"{field_name} must be an explicit pinned value, not {stripped!r}")
    return stripped


class ModelPin(BaseModel):
    """A provider and model identity pinned in the release manifest."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    model_id: str
    model_version: str
    decoding: dict[str, Any]

    @field_validator("provider", "model_id")
    @classmethod
    def _pinned_identity(cls, value: str, info: Any) -> str:
        return _require_pinned(value, info.field_name)

    @field_validator("model_version")
    @classmethod
    def _pinned_version(cls, value: str, info: Any) -> str:
        return _require_pinned(value, info.field_name)

    @field_validator("decoding")
    @classmethod
    def _decoding_params(cls, value: dict[str, Any]) -> dict[str, Any]:
        if not value:
            raise ValueError("decoding parameters must not be empty")
        if any(param is None for param in value.values()):
            raise ValueError("decoding parameters must not contain null values")
        return value


class ReleaseManifest(BaseModel):
    """Pinned model, prompt, and policy versions for an evaluation run."""

    model_config = ConfigDict(extra="forbid")

    manifest_version: str
    policy_version: str
    prompt_versions: dict[str, str]
    schema_versions: dict[str, str]
    model_pins: dict[str, ModelPin]

    @field_validator("manifest_version", "policy_version")
    @classmethod
    def _version(cls, value: str, info: Any) -> str:
        return _require_pinned(value, info.field_name)

    @field_validator("prompt_versions", "schema_versions")
    @classmethod
    def _artifact_versions(cls, value: dict[str, str], info: Any) -> dict[str, str]:
        if not value:
            raise ValueError(f"{info.field_name} must not be empty")
        return {
            _require_text(name, "artifact name"): _require_pinned(version, "artifact version")
            for name, version in value.items()
        }

    @field_validator("model_pins")
    @classmethod
    def _pins(cls, value: dict[str, ModelPin]) -> dict[str, ModelPin]:
        if not value:
            raise ValueError("model_pins must not be empty")
        return value

    def fingerprint(self) -> str:
        """Return the deterministic identity of every pinned manifest field."""
        return sha256_hex(self.model_dump(mode="json"))


class DatasetCase(BaseModel):
    """One synthetic or de-identified evaluation case with reviewer labels."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    expected: dict[str, Any]
    input: dict[str, Any] = Field(default_factory=dict)
    billing_units: float = Field(default=1.0, gt=0)

    @field_validator("case_id")
    @classmethod
    def _case_id(cls, value: str) -> str:
        return _require_text(value, "case_id")


class Dataset(BaseModel):
    """Versioned case set declared against one NFR quality bar."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    nfr_id: str
    version: str
    provenance: Provenance
    evaluated_manifest_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    cases: list[DatasetCase] = Field(min_length=1)

    @field_validator("dataset_id", "version")
    @classmethod
    def _identifier(cls, value: str, info: Any) -> str:
        return _require_pinned(value, info.field_name)

    @field_validator("nfr_id")
    @classmethod
    def _nfr_id(cls, value: str) -> str:
        if not (value.startswith("NFR-") and len(value) == 7 and value[4:].isdigit()):
            raise ValueError("nfr_id must have the form NFR-###")
        return value

    @model_validator(mode="after")
    def _unique_cases(self) -> Dataset:
        seen: set[str] = set()
        for case in self.cases:
            if case.case_id in seen:
                raise ValueError(f"duplicate case_id {case.case_id!r}")
            seen.add(case.case_id)
        return self

    def fingerprint(self) -> str:
        """Return the deterministic identity of the dataset contents."""
        return sha256_hex(self.model_dump(mode="json"))


class Threshold(BaseModel):
    """A quality-bar comparison used to judge a metric value."""

    model_config = ConfigDict(extra="forbid")

    comparator: Comparator
    value: float
    unit: str

    def passes(self, observed: float) -> bool:
        if self.comparator == "<=":
            return observed <= self.value
        if self.comparator == ">=":
            return observed >= self.value
        return observed == self.value


class MetricCheck(BaseModel):
    """A named measurement compared against its specification bar."""

    model_config = ConfigDict(extra="forbid")

    name: str
    value: float
    comparator: Comparator
    threshold: float
    unit: str
    passed: bool


class FailingCase(BaseModel):
    """A case that missed the bar, recorded without raw consultation content."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    reason: str
    details: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class MetricResult(BaseModel):
    """Serializable outcome of scoring one dataset against one NFR bar."""

    model_config = ConfigDict(extra="forbid")

    nfr_id: str
    feature_id: str
    metric_name: str
    metric_value: float
    threshold: Threshold
    sample_size: int = Field(ge=1)
    pass_rate: float = Field(ge=0, le=1)
    passed: bool
    failing_cases: list[FailingCase]
    additional_checks: list[MetricCheck] = Field(default_factory=list)
    cost_per_unit_usd: float | None = Field(default=None, ge=0)
    cost_ceiling_per_unit_usd: float | None = Field(default=None, ge=0)
    cost_unit: str | None = None
    cost_passed: bool | None = None


class ManifestSummary(BaseModel):
    """The manifest pin identity recorded in a run report."""

    model_config = ConfigDict(extra="forbid")

    fingerprint: str
    manifest_version: str
    policy_version: str
    prompt_versions: dict[str, str]
    schema_versions: dict[str, str]
    model_pins: dict[str, ModelPin]

    @classmethod
    def from_manifest(cls, manifest: ReleaseManifest) -> ManifestSummary:
        return cls(
            fingerprint=manifest.fingerprint(),
            manifest_version=manifest.manifest_version,
            policy_version=manifest.policy_version,
            prompt_versions=manifest.prompt_versions,
            schema_versions=manifest.schema_versions,
            model_pins=manifest.model_pins,
        )


class DatasetSummary(BaseModel):
    """The dataset identity recorded in a run report."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    nfr_id: str
    version: str
    provenance: Provenance
    fingerprint: str
    case_count: int = Field(ge=1)

    @classmethod
    def from_dataset(cls, dataset: Dataset) -> DatasetSummary:
        return cls(
            dataset_id=dataset.dataset_id,
            nfr_id=dataset.nfr_id,
            version=dataset.version,
            provenance=dataset.provenance,
            fingerprint=dataset.fingerprint(),
            case_count=len(dataset.cases),
        )


class RunReport(BaseModel):
    """Complete, deterministic record of one evaluation run."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    run_id: str
    manifest: ManifestSummary
    dataset: DatasetSummary
    result: MetricResult
    passed: bool
    total_cost_usd: float | None = Field(default=None, ge=0)
    monthly_cost_usd: float | None = Field(default=None, ge=0)
    monthly_budget_usd: float | None = Field(default=None, ge=0)
    monthly_budget_passed: bool | None = None
