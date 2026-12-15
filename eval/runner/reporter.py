"""Deterministic result serialization and reporting for the pytest harness."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import ValidationError

from runner.errors import ReporterError
from runner.schema import RunReport

_RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"
_RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")


def report_filename(run_id: str) -> str:
    """Build a safe report filename from a run id."""
    if not _RUN_ID_PATTERN.fullmatch(run_id) or run_id in {".", ".."}:
        raise ReporterError(f"run_id {run_id!r} is not safe for a report filename")
    return f"{run_id}.json"


def serialize_report(report: RunReport) -> str:
    """Serialize a report with stable key order and indent."""
    return json.dumps(
        report.model_dump(mode="json"),
        sort_keys=True,
        indent=2,
        ensure_ascii=False,
        allow_nan=False,
    )


def write_report(
    report: RunReport,
    results_dir: Path = _RESULTS_DIR,
    *,
    overwrite: bool = False,
) -> Path:
    """Write a report JSON file under the results directory."""
    target = results_dir / report_filename(report.run_id)
    if target.exists() and not overwrite:
        raise ReporterError(f"report already exists: {target}")
    try:
        results_dir.mkdir(parents=True, exist_ok=True)
        temp_path = target.with_suffix(".json.tmp")
        temp_path.write_text(serialize_report(report) + "\n", encoding="utf-8")
        temp_path.replace(target)
    except OSError as exc:
        raise ReporterError(f"unable to write report at {target}: {exc}") from exc
    return target


def load_report(path: Path) -> RunReport:
    """Read and validate a recorded report file."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ReporterError(f"unable to read report at {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ReporterError(f"report at {path} is not valid JSON: {exc}") from exc
    try:
        return RunReport.model_validate(payload)
    except ValidationError as exc:
        raise ReporterError(f"report at {path} failed validation: {exc}") from exc


def _format_float(value: float) -> str:
    return f"{value:.4f}"


def render_summary(report: RunReport) -> str:
    """Render a human-readable gate summary containing every required field."""
    result = report.result
    status = "PASS" if report.passed else "FAIL"
    lines = [
        f"Run {report.run_id}: {status}",
        f"{result.nfr_id} {result.feature_id}: {result.metric_name} = "
        f"{_format_float(result.metric_value)} "
        f"(bar {result.threshold.comparator} {_format_float(result.threshold.value)} "
        f"{result.threshold.unit})",
        f"Sample size: {result.sample_size}",
        f"Pass rate: {result.pass_rate:.4f}",
        f"Model manifest: {report.manifest.fingerprint} "
        f"(policy {report.manifest.policy_version})",
        f"Dataset: {report.dataset.dataset_id} v{report.dataset.version} "
        f"({report.dataset.case_count} cases, {report.dataset.provenance})",
    ]
    for check in result.additional_checks:
        check_status = "PASS" if check.passed else "FAIL"
        lines.append(
            f"Check {check.name}: {_format_float(check.value)} "
            f"(bar {check.comparator} {_format_float(check.threshold)} {check.unit}) "
            f"[{check_status}]"
        )
    if result.cost_per_unit_usd is not None:
        cost_status = "PASS" if result.cost_passed else "FAIL"
        lines.append(
            f"Cost: ${result.cost_per_unit_usd:.6f} per {result.cost_unit} "
            f"(ceiling ${result.cost_ceiling_per_unit_usd:.6f}) [{cost_status}]"
        )
    if report.monthly_cost_usd is not None:
        monthly_status = "PASS" if report.monthly_budget_passed else "FAIL"
        lines.append(
            f"Monthly cost: ${report.monthly_cost_usd:.2f} "
            f"(NFR-041 limit ${report.monthly_budget_usd:.2f} USD) [{monthly_status}]"
        )
    if result.failing_cases:
        lines.append("Failing cases:")
        for failing in result.failing_cases:
            details = ", ".join(f"{key}={value}" for key, value in sorted(failing.details.items()))
            suffix = f" ({details})" if details else ""
            lines.append(f"- {failing.case_id}: {failing.reason}{suffix}")
    else:
        lines.append("Failing cases: none")
    return "\n".join(lines)
