"""Shared fixtures for the Phase 0 gate acceptance tests (issue #9)."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def run_command(
    args: list[str],
    *,
    cwd: Path = REPO_ROOT,
    env: dict[str, str] | None = None,
    timeout: int = 300,
) -> subprocess.CompletedProcess[str]:
    """Run a command from the repository root with captured output."""
    merged_env = os.environ.copy()
    merged_env.setdefault("NEXT_TELEMETRY_DISABLED", "1")
    if env:
        merged_env.update(env)
    return subprocess.run(
        args,
        cwd=cwd,
        env=merged_env,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def free_port() -> int:
    """Reserve and release an available localhost TCP port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for_http(url: str, *, timeout: float = 60.0) -> None:
    """Wait until an HTTP endpoint responds, raising with the last error on timeout."""
    deadline = time.monotonic() + timeout
    last_error: BaseException | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status < 500:
                    return
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last_error = exc
        time.sleep(0.25)
    raise AssertionError(f"Timed out waiting for {url}: {last_error}")


def _terminate_process(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)


def _start_process(
    args: list[str],
    log_path: Path,
    *,
    env: dict[str, str] | None = None,
) -> subprocess.Popen[str]:
    merged_env = os.environ.copy()
    merged_env.setdefault("NEXT_TELEMETRY_DISABLED", "1")
    if env:
        merged_env.update(env)
    log_file = log_path.open("w", encoding="utf-8")
    return subprocess.Popen(
        args,
        cwd=REPO_ROOT,
        env=merged_env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def built_client() -> None:
    """Build the production Next.js client once for the gate tests."""
    completed = run_command(["pnpm", "--dir", "client", "build"], timeout=300)
    assert completed.returncode == 0, (
        "Client production build failed.\n"
        f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
    )


@pytest.fixture(scope="session")
def server_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Boot the FastAPI app with uvicorn and yield its base URL."""
    port = free_port()
    log_path = tmp_path_factory.mktemp("phase0-server") / "uvicorn.log"
    process = _start_process(
        [
            "uv",
            "run",
            "--directory",
            "server",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        log_path,
        env={"APP_ENV": "test", "LOG_LEVEL": "INFO"},
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        wait_for_http(f"{base_url}/health", timeout=45)
        yield base_url
    except BaseException:
        process_log = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
        _terminate_process(process)
        raise AssertionError(f"Server failed to boot. Log:\n{process_log}") from None
    finally:
        _terminate_process(process)


@pytest.fixture(scope="session")
def client_url(
    built_client: None,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[str]:
    """Boot the built Next.js client with `next start` and yield its base URL."""
    del built_client
    port = free_port()
    log_path = tmp_path_factory.mktemp("phase0-client") / "next.log"
    process = _start_process(
        [
            "pnpm",
            "--dir",
            "client",
            "exec",
            "next",
            "start",
            "-H",
            "127.0.0.1",
            "-p",
            str(port),
        ],
        log_path,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        wait_for_http(f"{base_url}/", timeout=45)
        yield base_url
    except BaseException:
        process_log = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
        _terminate_process(process)
        raise AssertionError(f"Client failed to boot. Log:\n{process_log}") from None
    finally:
        _terminate_process(process)
