"""MedClarity evaluation harness foundation for NFR-024 through NFR-031 and NFR-041."""

from runner.datasets import DEFAULT_DATASETS_DIR, DatasetLoader, load_dataset
from runner.errors import (
    DatasetError,
    HarnessError,
    ManifestMismatchError,
    ManifestPinError,
    MetricError,
    ProviderError,
    ReporterError,
)
from runner.manifest import load_manifest
from runner.metrics import (
    METRIC_REGISTRY,
    MONTHLY_COST_BAR,
    CaseObservation,
    MetricSpec,
    evaluate_metric,
    evaluate_monthly_cost,
    get_metric_spec,
)
from runner.pipeline import run_evaluation
from runner.providers import (
    PredictionProvider,
    ProviderOutput,
    RecordedProvider,
    load_recorded_provider,
)
from runner.reporter import (
    load_report,
    render_summary,
    report_filename,
    serialize_report,
    write_report,
)
from runner.schema import (
    Dataset,
    DatasetCase,
    DatasetSummary,
    FailingCase,
    ManifestSummary,
    MetricCheck,
    MetricResult,
    ModelPin,
    ReleaseManifest,
    RunReport,
    Threshold,
)

__all__ = [
    "DEFAULT_DATASETS_DIR",
    "METRIC_REGISTRY",
    "MONTHLY_COST_BAR",
    "CaseObservation",
    "Dataset",
    "DatasetCase",
    "DatasetError",
    "DatasetLoader",
    "DatasetSummary",
    "FailingCase",
    "HarnessError",
    "ManifestMismatchError",
    "ManifestPinError",
    "ManifestSummary",
    "MetricCheck",
    "MetricError",
    "MetricResult",
    "MetricSpec",
    "ModelPin",
    "PredictionProvider",
    "ProviderError",
    "ProviderOutput",
    "RecordedProvider",
    "ReleaseManifest",
    "ReporterError",
    "RunReport",
    "Threshold",
    "evaluate_metric",
    "evaluate_monthly_cost",
    "get_metric_spec",
    "load_dataset",
    "load_manifest",
    "load_recorded_provider",
    "load_report",
    "render_summary",
    "report_filename",
    "run_evaluation",
    "serialize_report",
    "write_report",
]
