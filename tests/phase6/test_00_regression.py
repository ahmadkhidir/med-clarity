"""Phase 6 gate regression sweep (issue #88, FEAT-006, FEAT-009, C-022, C-023).

Runs the repository's verified install, lint, type-check, build, unit, browser, server-with-
PostgreSQL, evaluation, and contract checks exactly as CI and root AGENTS.md declare them, checks
the revised contracts are frozen revisions and indexed, and checks the FEAT-006/FEAT-009 code carries no
stub or placeholder markers.

Anchors: FEAT-006, FEAT-009, C-006, C-013, C-014, C-015, C-017, C-018, C-020, C-022, C-023,
C-028, NFR-004, NFR-015, NFR-018, NFR-019, NFR-020, NFR-021, NFR-023, NFR-027, NFR-030, NFR-034,
NFR-036, NFR-041.
"""

from __future__ import annotations

import re

from conftest import (
    GOOGLE_FONT_MOCKS,
    REPO_ROOT,
    GateStack,
    _start_process,
    _terminate_process,
    run_command,
    wait_for_http,
)

CONTRACT_PATHS = REPO_ROOT / ".contracts" / "api" / "paths"
CONTRACT_INDEX = REPO_ROOT / ".contracts" / "README.md"
OPENAPI = REPO_ROOT / ".contracts" / "api" / "openapi.yaml"
PHASE6_CONTRACT_STATUS = {
    "C-022": (
        r"x-contract-status:\s*frozen-revision-1\b",
        "/consultations/{consultationId}/conversation",
    ),
    "C-023": (
        r"x-contract-status:\s*frozen-revision-1\b",
        "/consultations/{consultationId}/messages",
    ),
}
SUPPORTING_CONTRACTS = ("C-006", "C-013", "C-014", "C-015", "C-017", "C-018", "C-020", "C-028")
FEAT006_SOURCE_PATHS = (
    REPO_ROOT / "server" / "app" / "api" / "messages.py",
    REPO_ROOT / "server" / "app" / "api" / "router.py",
    REPO_ROOT / "server" / "app" / "core" / "config.py",
    REPO_ROOT / "server" / "app" / "schemas" / "message.py",
    REPO_ROOT / "server" / "app" / "models" / "conversation.py",
    REPO_ROOT / "server" / "app" / "models" / "__init__.py",
    REPO_ROOT / "server" / "app" / "services" / "follow_up",
    REPO_ROOT / "server" / "migrations" / "versions" / "0006_message_citation_language_fields.py",
    REPO_ROOT / "server" / "migrations" / "versions" / "0007_follow_up_queue.py",
    REPO_ROOT / "client" / "components" / "consultation-chat",
    REPO_ROOT / "client" / "lib" / "follow_up",
    REPO_ROOT / "client" / "lib" / "api" / "client.ts",
    REPO_ROOT / "client" / "lib" / "api" / "types.ts",
    REPO_ROOT / "client" / "app" / "consultations" / "[consultationId]" / "page.tsx",
)
STUB_PATTERN = re.compile(
    r"\b(TODO|FIXME|XXX|NotImplementedError|NotImplemented|coming soon|lorem ipsum)\b",
    re.IGNORECASE,
)
PLACEHOLDER_PATTERN = re.compile(r"\bplaceholder\b", re.IGNORECASE)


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


def _feat006_sources() -> list:
    files = []
    for root in FEAT006_SOURCE_PATHS:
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


def test_client_playwright_tests_pass(tmp_path) -> None:
    """Playwright runs against a hermetic offline webpack dev server on its fixed port."""
    log_path = tmp_path / "next-dev.log"
    process = _start_process(
        [
            "pnpm",
            "--dir",
            "client",
            "exec",
            "next",
            "dev",
            "--webpack",
            "-H",
            "127.0.0.1",
            "-p",
            "3100",
        ],
        log_path,
        env={"NEXT_FONT_GOOGLE_MOCKED_RESPONSES": str(GOOGLE_FONT_MOCKS)},
    )
    try:
        wait_for_http("http://127.0.0.1:3100/consultations/new/consent", timeout=120)
        output = _run_ok(
            [
                "pnpm",
                "--dir",
                "client",
                "exec",
                "playwright",
                "test",
                "--workers=2",
                "--retries=1",
            ],
            env={
                "CI": "",
                "NEXT_FONT_GOOGLE_MOCKED_RESPONSES": str(GOOGLE_FONT_MOCKS),
            },
            timeout=900,
        )
        assert re.search(r"\b\d+ passed\b", output), output
    finally:
        _terminate_process(process)


def test_client_production_build_passes() -> None:
    _run_ok(
        ["pnpm", "--dir", "client", "exec", "next", "build", "--webpack"],
        env={"NEXT_FONT_GOOGLE_MOCKED_RESPONSES": str(GOOGLE_FONT_MOCKS)},
        timeout=300,
    )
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
            "TEST_DATABASE_URL": dependency_stack.admin_database_url,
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


def test_contract_lint_and_phase6_contracts_are_frozen() -> None:
    """OpenAPI lints clean; revised C-022 and C-023 are indexed and frozen revisions."""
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
    for contract_id, (status_pattern, expected_path) in PHASE6_CONTRACT_STATUS.items():
        files = sorted(CONTRACT_PATHS.glob(f"{contract_id}-*.yaml"))
        assert len(files) == 1, f"{contract_id} should resolve to exactly one contract file"
        path = files[0]
        source = path.read_text(encoding="utf-8")
        assert f"x-contract-id: {contract_id}" in source
        assert re.search(status_pattern, source), (
            f"{path.name} must carry the settled contract status"
        )
        assert re.search(rf"^\|\s*{contract_id}\s*\|", index, re.MULTILINE), (
            f"{contract_id} has no contract index row"
        )
        assert f"(api/paths/{path.name})" in index
        assert f"./paths/{path.name}" in openapi
        assert f"  {expected_path}:\n    $ref: './paths/{path.name}'" in openapi
    for contract_id in SUPPORTING_CONTRACTS:
        files = sorted(CONTRACT_PATHS.glob(f"{contract_id}-*.yaml"))
        assert len(files) == 1
        source = files[0].read_text(encoding="utf-8")
        assert re.search(r"x-contract-status:\s*frozen(?:-revision-\d+)?\b", source), (
            f"{files[0].name} is not frozen"
        )


def test_feat006_has_no_stub_or_placeholder_markers() -> None:
    """No TODO, stub, or placeholder remains in the FEAT-006/FEAT-009 implementation."""
    findings: list[str] = []
    for path in _feat006_sources():
        text = path.read_text(encoding="utf-8")
        for line_number, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if STUB_PATTERN.search(line):
                findings.append(f"{path.relative_to(REPO_ROOT)}:{line_number}: {stripped}")
                continue
            if (
                not stripped.startswith(("*", "//", "/*", "#", "<!--"))
                and PLACEHOLDER_PATTERN.search(line)
                and "placeholder=" not in line
                and "placeholder:" not in line
                and "PLACEHOLDER" not in line
            ):
                findings.append(f"{path.relative_to(REPO_ROOT)}:{line_number}: {stripped}")
    assert findings == [], "Stub/placeholder markers in FEAT-006/FEAT-009 code:\n" + "\n".join(findings)
