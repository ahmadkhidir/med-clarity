"""Case execution, manifest gating, metric aggregation, and report assembly."""

from __future__ import annotations

from runner.errors import HarnessError, ManifestMismatchError, ManifestPinError, ProviderError
from runner.metrics import (
    CaseObservation,
    MetricSpec,
    evaluate_metric,
    evaluate_monthly_cost,
    get_metric_spec,
)
from runner.providers import PredictionProvider, ProviderOutput
from runner.schema import (
    Dataset,
    DatasetSummary,
    ManifestSummary,
    MetricResult,
    ReleaseManifest,
    RunReport,
)
from runner.serialization import sha256_hex


def _assign_costs(
    outputs: list[ProviderOutput],
    dataset: Dataset,
    result: MetricResult,
    spec: MetricSpec,
) -> tuple[float | None, MetricResult]:
    costs = [item.cost_usd for item in outputs]
    if all(cost is None for cost in costs):
        return None, result
    if any(cost is None for cost in costs):
        raise ProviderError(
            f"{dataset.dataset_id}: every case must include cost_usd once any case is metered"
        )
    numeric_costs = [cost for cost in costs if cost is not None]
    total_cost = sum(numeric_costs)
    billing_units = sum(case.billing_units for case in dataset.cases)
    cost_per_unit = total_cost / billing_units
    cost_passed = cost_per_unit <= spec.cost_ceiling_usd
    updated = result.model_copy(
        update={
            "cost_per_unit_usd": cost_per_unit,
            "cost_ceiling_per_unit_usd": spec.cost_ceiling_usd,
            "cost_unit": spec.cost_unit,
            "cost_passed": cost_passed,
        }
    )
    return total_cost, updated


def run_evaluation(
    manifest: ReleaseManifest,
    dataset: Dataset,
    provider: PredictionProvider,
    *,
    monthly_cost_usd: float | None = None,
    run_id: str | None = None,
    require_pin: bool = True,
) -> RunReport:
    """Fail closed on pin drift, score the dataset, and return a complete report."""
    spec = get_metric_spec(dataset.nfr_id)
    manifest_fingerprint = manifest.fingerprint()
    if dataset.evaluated_manifest_fingerprint != manifest_fingerprint:
        raise ManifestMismatchError(
            f"{dataset.dataset_id} was evaluated against manifest "
            f"{dataset.evaluated_manifest_fingerprint}, not {manifest_fingerprint}"
        )
    if require_pin and spec.capability not in manifest.model_pins:
        raise ManifestPinError(
            f"{dataset.nfr_id} requires a pinned {spec.capability!r} model in the manifest"
        )
    provider.verify_manifest(manifest)

    observations: list[CaseObservation] = []
    outputs: list[ProviderOutput] = []
    for case in dataset.cases:
        provider_output = provider.predict(case)
        outputs.append(provider_output)
        observations.append(CaseObservation(case=case, output=provider_output.output))

    result = evaluate_metric(dataset.nfr_id, observations)
    total_cost, result = _assign_costs(outputs, dataset, result, spec)

    monthly_budget_passed: bool | None = None
    monthly_budget_usd: float | None = None
    if monthly_cost_usd is not None:
        budget_check = evaluate_monthly_cost(monthly_cost_usd)
        monthly_budget_usd = budget_check.threshold
        monthly_budget_passed = budget_check.passed

    manifest_summary = ManifestSummary.from_manifest(manifest)
    dataset_summary = DatasetSummary.from_dataset(dataset)
    if run_id is None:
        run_id = (
            f"{dataset.dataset_id}-{sha256_hex([manifest_fingerprint, dataset.fingerprint()])[:12]}"
        )
    if not run_id.strip():
        raise HarnessError("run_id must not be blank")

    passed = (
        result.passed
        and result.cost_passed is not False
        and monthly_budget_passed is not False
    )
    return RunReport(
        run_id=run_id,
        manifest=manifest_summary,
        dataset=dataset_summary,
        result=result,
        passed=passed,
        total_cost_usd=total_cost,
        monthly_cost_usd=monthly_cost_usd,
        monthly_budget_usd=monthly_budget_usd,
        monthly_budget_passed=monthly_budget_passed,
    )
