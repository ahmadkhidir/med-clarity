"""Shared fixtures for the Phase 1 gate acceptance tests (issue #25).

The gate boots the shipped system against the real dependency stack: an isolated Docker Compose
PostgreSQL 17 and S3-compatible object store, the applied Alembic migration, a live uvicorn API
process, and the production Next.js build. Anchors: FEAT-001, C-004, C-008-C-011, NFR-015,
NFR-021, NFR-023, NFR-032, NFR-034, NFR-035, NFR-036, NFR-038.
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import boto3
import pytest
from botocore.config import Config
from botocore.exceptions import ClientError
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = REPO_ROOT / "infra" / "compose.yaml"

POSTGRES_USER = "medclarity"
POSTGRES_PASSWORD = "local-postgres-password"
POSTGRES_DATABASE = "medclarity"
MINIO_ACCESS_KEY = "local-minio-access-key"
MINIO_SECRET_KEY = "local-minio-secret-key"
AUDIO_BUCKET = "medclarity-audio"
PHOTO_BUCKET = "medclarity-photos"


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
    """Wait until an HTTP endpoint responds below 500, raising on timeout."""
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


@dataclass(frozen=True)
class GateStack:
    """Connection details for the isolated Phase 1 dependency stack."""

    compose_project: str
    compose_env: dict[str, str]
    postgres_port: int
    minio_api_port: int
    minio_console_port: int
    admin_database_url: str
    database_url: str
    minio_endpoint: str
    bucket_audio: str
    bucket_photos: str
    minio_access_key: str
    minio_secret_key: str


@dataclass(frozen=True)
class LiveServer:
    """A running uvicorn boot against the migrated gate database and object store."""

    url: str
    port: int
    log_path: Path
    database_url: str
    process: subprocess.Popen[str]


def _compose(
    project: str,
    env: dict[str, str],
    *args: str,
    timeout: int = 240,
) -> subprocess.CompletedProcess[str]:
    return run_command(
        ["docker", "compose", "-f", str(COMPOSE_FILE), "-p", project, *args],
        env=env,
        timeout=timeout,
    )


def _wait_for_postgres(admin_url: str, *, timeout: float = 90.0) -> Engine:
    deadline = time.monotonic() + timeout
    last_error: BaseException | None = None
    while time.monotonic() < deadline:
        engine = create_engine(
            admin_url,
            isolation_level="AUTOCOMMIT",
            connect_args={"connect_timeout": 2},
        )
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return engine
        except Exception as exc:  # noqa: BLE001 - retried until the stack is healthy
            last_error = exc
            engine.dispose()
            time.sleep(0.5)
    raise AssertionError(f"PostgreSQL did not become ready: {last_error}")


def _s3_client(endpoint: str):
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name="eu-frankfurt-1",
        aws_access_key_id=MINIO_ACCESS_KEY,
        aws_secret_access_key=MINIO_SECRET_KEY,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def _wait_for_buckets(endpoint: str, *, timeout: float = 90.0) -> None:
    deadline = time.monotonic() + timeout
    last_error: BaseException | None = None
    client = _s3_client(endpoint)
    while time.monotonic() < deadline:
        try:
            existing = {bucket["Name"] for bucket in client.list_buckets().get("Buckets", [])}
            if {AUDIO_BUCKET, PHOTO_BUCKET} <= existing:
                return
            last_error = AssertionError(
                f"buckets missing: expected {AUDIO_BUCKET}, {PHOTO_BUCKET}; got {sorted(existing)}"
            )
        except (ClientError, ConnectionError, OSError) as exc:
            last_error = exc
        time.sleep(0.5)
    raise AssertionError(f"Object store buckets did not become ready: {last_error}")


@pytest.fixture(scope="session")
def dependency_stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[GateStack]:
    """Bring up an isolated Compose stack, migrate a fresh database, and tear it down after."""
    docker_check = run_command(["docker", "info"], timeout=30)
    assert docker_check.returncode == 0, (
        "The Phase 1 gate requires a running Docker daemon for PostgreSQL 17 and object storage.\n"
        f"{docker_check.stdout}\n{docker_check.stderr}"
    )

    project = f"medclarity-phase1-gate-{uuid.uuid4().hex[:8]}"
    postgres_port = free_port()
    minio_api_port = free_port()
    minio_console_port = free_port()
    compose_env = {
        "POSTGRES_HOST_PORT": str(postgres_port),
        "MINIO_API_PORT": str(minio_api_port),
        "MINIO_CONSOLE_PORT": str(minio_console_port),
    }
    up = _compose(project, compose_env, "up", "-d", timeout=300)
    assert up.returncode == 0, (
        "Failed to start the isolated Phase 1 Compose stack.\n"
        f"stdout:\n{up.stdout}\nstderr:\n{up.stderr}"
    )

    admin_url = (
        f"postgresql+psycopg://{POSTGRES_USER}:{POSTGRES_PASSWORD}"
        f"@127.0.0.1:{postgres_port}/{POSTGRES_DATABASE}"
    )
    base_admin_url = (
        f"postgresql+psycopg://{POSTGRES_USER}:{POSTGRES_PASSWORD}"
        f"@127.0.0.1:{postgres_port}/postgres"
    )
    database_name = f"medclarity_phase1_gate_{uuid.uuid4().hex[:12]}"
    admin_engine: Engine | None = None
    database_url = ""
    try:
        admin_engine = _wait_for_postgres(base_admin_url)
        database_url = (
            make_url(admin_url).set(database=database_name).render_as_string(hide_password=False)
        )
        with admin_engine.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{database_name}"'))
            connection.execute(text(f'CREATE DATABASE "{database_name}"'))

        migrate = run_command(
            ["uv", "run", "--directory", "server", "alembic", "upgrade", "head"],
            env={"DATABASE_URL": database_url},
            timeout=180,
        )
        assert migrate.returncode == 0, (
            "Alembic migration failed against the fresh Phase 1 database.\n"
            f"stdout:\n{migrate.stdout}\nstderr:\n{migrate.stderr}"
        )

        endpoint = f"http://127.0.0.1:{minio_api_port}"
        wait_for_http(f"{endpoint}/minio/health/live", timeout=90)
        _wait_for_buckets(endpoint)

        yield GateStack(
            compose_project=project,
            compose_env=compose_env,
            postgres_port=postgres_port,
            minio_api_port=minio_api_port,
            minio_console_port=minio_console_port,
            admin_database_url=base_admin_url,
            database_url=database_url,
            minio_endpoint=endpoint,
            bucket_audio=AUDIO_BUCKET,
            bucket_photos=PHOTO_BUCKET,
            minio_access_key=MINIO_ACCESS_KEY,
            minio_secret_key=MINIO_SECRET_KEY,
        )
    finally:
        if admin_engine is not None:
            try:
                with admin_engine.connect() as connection:
                    connection.execute(
                        text(
                            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                            "WHERE datname = :name AND pid <> pg_backend_pid()"
                        ),
                        {"name": database_name},
                    )
                    connection.execute(text(f'DROP DATABASE IF EXISTS "{database_name}"'))
            except Exception:  # noqa: BLE001, S110 - best-effort cleanup of the temporary database
                pass
            admin_engine.dispose()
        _compose(project, compose_env, "down", "-v", "--remove-orphans", timeout=180)


@pytest.fixture(scope="session")
def live_server(
    dependency_stack: GateStack,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[LiveServer]:
    """Boot the FastAPI app on uvicorn against the migrated Phase 1 database."""
    port = free_port()
    log_path = tmp_path_factory.mktemp("phase1-server") / "uvicorn.log"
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
        env={
            "APP_ENV": "test",
            "LOG_LEVEL": "INFO",
            "DATABASE_URL": dependency_stack.database_url,
            "OBJECT_STORAGE_ENDPOINT": dependency_stack.minio_endpoint,
            "OBJECT_STORAGE_REGION": "eu-frankfurt-1",
            "OBJECT_STORAGE_BUCKET_AUDIO": dependency_stack.bucket_audio,
            "OBJECT_STORAGE_BUCKET_PHOTOS": dependency_stack.bucket_photos,
            "OBJECT_STORAGE_ACCESS_KEY": dependency_stack.minio_access_key,
            "OBJECT_STORAGE_SECRET_KEY": dependency_stack.minio_secret_key,
            "SESSION_KEY_PEPPER": "phase1-gate-session-key-pepper",
            "CONSULTATION_LINK_SIGNING_KEY": "phase1-gate-link-signing-key",
        },
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        wait_for_http(f"{base_url}/health", timeout=60)
        yield LiveServer(
            url=base_url,
            port=port,
            log_path=log_path,
            database_url=dependency_stack.database_url,
            process=process,
        )
    except BaseException:  # noqa: BLE001 - fixture setup must surface the boot log
        process_log = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
        _terminate_process(process)
        raise AssertionError(f"Server failed to boot. Log:\n{process_log}") from None
    finally:
        _terminate_process(process)


@pytest.fixture(scope="session")
def built_client(live_server: LiveServer) -> Iterator[None]:
    """Build the production Next.js client against the live Phase 1 API."""
    completed = run_command(
        ["pnpm", "--dir", "client", "build"],
        env={"NEXT_PUBLIC_API_BASE_URL": live_server.url},
        timeout=300,
    )
    assert completed.returncode == 0, (
        "Client production build failed.\n"
        f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
    )
    yield None


@pytest.fixture(scope="session")
def client_url(
    built_client: None,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[str]:
    """Boot the built production Next.js client with `next start`."""
    del built_client
    port = free_port()
    log_path = tmp_path_factory.mktemp("phase1-client") / "next.log"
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
        wait_for_http(f"{base_url}/consultations/new/consent", timeout=60)
        yield base_url
    except BaseException:  # noqa: BLE001 - fixture setup must surface the boot log
        process_log = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
        _terminate_process(process)
        raise AssertionError(f"Client failed to boot. Log:\n{process_log}") from None
    finally:
        _terminate_process(process)


@pytest.fixture(scope="session")
def database_engine(dependency_stack: GateStack) -> Iterator[Engine]:
    """Direct SQL access to the migrated Phase 1 database for state assertions."""
    engine = create_engine(dependency_stack.database_url, pool_pre_ping=True)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def minio_client(dependency_stack: GateStack):
    """S3-compatible client for seeding and checking recorded-content objects."""
    return _s3_client(dependency_stack.minio_endpoint)
