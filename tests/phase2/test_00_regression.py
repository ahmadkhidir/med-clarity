"""Phase 2 gate regression sweep (issue #34, FEAT-002, C-012/C-013/C-014, NFR-020/021/034/035).

Runs the repository's verified install, lint, type-check, build, unit, browser, server-with-
PostgreSQL, evaluation, and contract checks exactly as CI and root AGENTS.md declare them, and
checks the Phase 2 contract freeze state and absence of stubs in the recording feature code.
"""

from __future__ import annotations

import re

from conftest import REPO_ROOT, GateStack, run_command

CONTRACT_PATHS = REPO_ROOT / ".contracts" / "api" / "paths"
CONTRACT_INDEX = REPO_ROOT / ".contracts" / "README.md"
OPENAPI = REPO_ROOT / ".contracts" / "api" / "openapi.yaml"
PHASE2_CONTRACTS = ("C-012", "C-013", "C-014")
RECORDING_SOURCE_ROOTS = (
    REPO_ROOT / "server" / "app" / "api" / "recordings.py",
    REPO_ROOT / "server" / "app" / "services" / "recordings",
    REPO_ROOT / "server" / "app" / "schemas" / "recording.py",
    REPO_ROOT / "client" / "components" / "record",
    REPO_ROOT / "client" / "lib" / "recording",
    REPO_ROOT / "client" / "app" / "consultations" / "new" / "record",
)
STUB_PATTERN = re.compile(
    r"\b(TODO|FIXME|XXX|NotImplementedError|NotImplemented|placeholder|coming soon|lorem ipsum)\b",
    re.IGNORECASE,
)


def _run_ok(
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    timeout: int = 300,
) -> str:
    completed = run_command(args, env=env, timeout=timeout)
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"`{' '.join(args)}` failed:\n{output}"
    return output


def _recording_sources() -> list:
    files = []
    for root in RECORDING_SOURCE_ROOTS:
        if root.is_file():
            files.append(root)
        elif root.is_dir():
            files.extend(
                path
                for path in sorted(root.rglob("*"))
                if path.is_file()
                and path.suffix in {".py", ".ts", ".tsx", ".css"}
                and "__pycache__" not in path.parts
                and ".test." not in path.name
            )
    return files


def test_clean_install_syncs_from_lockfiles() -> None:
    """Fresh dependency install succeeds from the frozen pnpm, server uv, and eval uv locks."""
    _run_ok(["pnpm", "install", "--frozen-lockfile"], timeout=300)
    _run_ok(["uv", "sync", "--frozen", "--project", "server"], timeout=300)
    _run_ok(["uv", "sync", "--frozen", "--project", "eval"], timeout=300)


def test_client_lint_passes() -> None:
    _run_ok(["pnpm", "--dir", "client", "lint"], timeout=240)


def test_client_logic_tests_pass() -> None:
    output = _run_ok(["pnpm", "--dir", "client", "test"], timeout=300)
    assert "Test Files" in output and "passed" in output, output


def test_client_playwright_tests_pass() -> None:
    output = _run_ok(["pnpm", "--dir", "client", "test:e2e"], timeout=900)
    assert re.search(r"\b\d+ passed\b", output), output


def test_client_production_build_passes() -> None:
    _run_ok(["pnpm", "--dir", "client", "build"], timeout=300)
    assert (REPO_ROOT / "client" / ".next" / "BUILD_ID").is_file()


def test_server_ruff_and_mypy_pass() -> None:
    _run_ok(["uv", "run", "--directory", "server", "ruff", "check", "."], timeout=240)
    _run_ok(["uv", "run", "--directory", "server", "mypy", "app"], timeout=240)


def test_server_pytest_passes_with_postgresql(dependency_stack: GateStack) -> None:
    """Full server suite runs with PostgreSQL 17 required, including migration up/down tests."""
    completed = run_command(
        ["uv", "run", "--directory", "server", "pytest"],
        env={
            "DATABASE_URL": dependency_stack.database_url,
            "TEST_DATABASE_URL": dependency_stack.database_url,
            "MEDCLARITY_REQUIRE_DB_TESTS": "1",
        },
        timeout=900,
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode == 0, f"Server pytest failed:\n{output}"
    assert re.search(r"\b\d+ passed\b", output), output
    assert not re.search(r"\b\d+ skipped\b", output), (
        "PostgreSQL-required server tests must not skip:\n" + output
    )
    assert "PostgreSQL test database is unreachable" not in output


def test_evaluation_harness_tests_and_lint_pass() -> None:
    output = _run_ok(["uv", "run", "--directory", "eval", "pytest"], timeout=300)
    assert "passed" in output, output
    _run_ok(["uv", "run", "--directory", "eval", "ruff", "check", "."], timeout=240)


def test_contract_lint_and_phase2_contracts_are_frozen() -> None:
    """The OpenAPI contract lints clean, and C-012/C-013/C-014 are frozen and indexed."""
    output = _run_ok(
        [
            "pnpm",
            "--package=@redocly/cli",
            "dlx",
            "redocly",
            "lint",
            ".contracts/api/openapi.yaml",
        ],
        timeout=300,
    )
    assert "valid" in output.lower() or "woohoo" in output.lower(), output
    index = CONTRACT_INDEX.read_text(encoding="utf-8")
    openapi = OPENAPI.read_text(encoding="utf-8")
    expected_paths = {
        "C-012": "/consultations/{consultationId}/recording",
        "C-013": "/consultations/{consultationId}/recording/status",
        "C-014": "/consultations/{consultationId}/recording/audio",
    }
    for contract_id in PHASE2_CONTRACTS:
        files = sorted(CONTRACT_PATHS.glob(f"{contract_id}-*.yaml"))
        assert len(files) == 1, f"{contract_id} should resolve to exactly one contract file"
        path = files[0]
        source = path.read_text(encoding="utf-8")
        assert f"x-contract-id: {contract_id}" in source
        assert re.search(r"x-contract-status:\s*frozen\b", source), f"{path.name} is not frozen"
        assert re.search(rf"^\|\s*{contract_id}\s*\|", index, re.MULTILINE), (
            f"{contract_id} has no contract index row"
        )
        assert f"(api/paths/{path.name})" in index
        assert f"./paths/{path.name}" in openapi
        assert f"  {expected_paths[contract_id]}:\n    $ref: './paths/{path.name}'" in openapi


def test_recording_feature_has_no_stub_or_placeholder_markers() -> None:
    """No TODO, stub, or placeholder remains in the FEAT-002 recording implementation."""
    findings: list[str] = []
    for path in _recording_sources():
        text = path.read_text(encoding="utf-8")
        for line_number, line in enumerate(text.splitlines(), start=1):
            if STUB_PATTERN.search(line):
                findings.append(f"{path.relative_to(REPO_ROOT)}:{line_number}: {line.strip()}")
    assert findings == [], "Stub/placeholder markers in FEAT-002 code:\n" + "\n".join(findings)
