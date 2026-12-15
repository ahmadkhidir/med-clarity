"""Compose configuration, script validation, and live service health for the Phase 0 gate (#9)."""

from __future__ import annotations

import json
import shutil
import time
import uuid

import pytest
from conftest import REPO_ROOT, free_port, run_command

COMPOSE_FILE = REPO_ROOT / "infra" / "compose.yaml"
ENV_EXAMPLE = REPO_ROOT / ".env.example"


def _docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    return run_command(["docker", "info"], timeout=30).returncode == 0


def _compose(
    project: str,
    env: dict[str, str],
    *args: str,
    timeout: int = 240,
):
    return run_command(
        [
            "docker",
            "compose",
            "-f",
            str(COMPOSE_FILE),
            "--env-file",
            str(ENV_EXAMPLE),
            "-p",
            project,
            *args,
        ],
        env=env,
        timeout=timeout,
    )


def test_compose_config_and_deployment_scripts_validate() -> None:
    """Compose config and the deployment shell/Python scripts pass their syntax checks."""
    config = run_command(
        ["docker", "compose", "-f", "infra/compose.yaml", "config", "--quiet"],
        timeout=60,
    )
    assert config.returncode == 0, f"{config.stdout}\n{config.stderr}"

    shell_check = run_command(["sh", "-n", "infra/deploy/rollback.sh"], timeout=30)
    assert shell_check.returncode == 0, f"{shell_check.stdout}\n{shell_check.stderr}"

    script_path = REPO_ROOT / "infra" / "deploy" / "scripts" / "run-retention-job.py"
    compile(script_path.read_text(encoding="utf-8"), str(script_path), "exec")


@pytest.mark.skipif(not _docker_available(), reason="Docker daemon is not available")
def test_compose_stack_health_and_bucket_and_database_initialization() -> None:
    """Bring up an isolated Compose stack, wait for health, and verify init jobs and stores."""
    project = f"medclarity-phase0-{uuid.uuid4().hex[:8]}"
    env = {
        "POSTGRES_HOST_PORT": str(free_port()),
        "MINIO_API_PORT": str(free_port()),
        "MINIO_CONSOLE_PORT": str(free_port()),
    }

    up = _compose(project, env, "up", "-d")
    assert up.returncode == 0, f"{up.stdout}\n{up.stderr}"

    try:
        deadline = time.monotonic() + 120
        services: dict[str, dict[str, object]] = {}
        while time.monotonic() < deadline:
            ids = run_command(
                [
                    "docker",
                    "ps",
                    "-aq",
                    "--filter",
                    f"label=com.docker.compose.project={project}",
                ]
            )
            container_ids = ids.stdout.split()
            if container_ids:
                inspected = run_command(["docker", "inspect", *container_ids])
                if inspected.returncode == 0:
                    containers = json.loads(inspected.stdout)
                    services = {
                        str(item["Config"]["Labels"].get("com.docker.compose.service")): item
                        for item in containers
                    }
                    if _stack_is_ready(services):
                        break
            time.sleep(1)
        else:
            logs = _compose(project, env, "logs", "--no-color", timeout=60)
            summaries = {name: _state_summary(item) for name, item in services.items()}
            pytest.fail(
                "Compose stack did not become healthy before timeout.\n"
                f"services={summaries}\n"
                f"logs:\n{logs.stdout}\n{logs.stderr}"
            )

        assert _state_summary(services["postgres"])["health"] == "healthy"
        assert _state_summary(services["minio"])["health"] == "healthy"
        assert _state_summary(services["postgres-init"])["exit_code"] == 0
        assert _state_summary(services["minio-init"])["exit_code"] == 0

        database = _compose(
            project,
            env,
            "exec",
            "-T",
            "postgres",
            "psql",
            "--no-psqlrc",
            "-U",
            "medclarity",
            "-d",
            "medclarity",
            "-tAc",
            "SELECT 1",
        )
        assert database.returncode == 0, f"{database.stdout}\n{database.stderr}"
        assert database.stdout.strip() == "1"

        buckets = _compose(
            project,
            env,
            "exec",
            "-T",
            "minio",
            "sh",
            "-c",
            "mc alias set phase0 http://127.0.0.1:9000 "
            "local-minio-access-key local-minio-secret-key >/dev/null && mc ls phase0",
        )
        assert buckets.returncode == 0, f"{buckets.stdout}\n{buckets.stderr}"
        assert "medclarity-audio/" in buckets.stdout
        assert "medclarity-photos/" in buckets.stdout
    finally:
        _compose(project, env, "down", "-v", "--remove-orphans", timeout=120)


def _state_summary(container: dict[str, object]) -> dict[str, object]:
    state = container.get("State")
    if not isinstance(state, dict):
        return {"status": None, "health": None, "exit_code": None}
    health = state.get("Health")
    health_status = health.get("Status") if isinstance(health, dict) else None
    return {
        "status": state.get("Status"),
        "health": health_status,
        "exit_code": state.get("ExitCode"),
    }


def _stack_is_ready(services: dict[str, dict[str, object]]) -> bool:
    if not {"postgres", "minio", "postgres-init", "minio-init"} <= set(services):
        return False
    postgres = _state_summary(services["postgres"])
    minio = _state_summary(services["minio"])
    postgres_init = _state_summary(services["postgres-init"])
    minio_init = _state_summary(services["minio-init"])
    return (
        postgres["status"] == "running"
        and postgres["health"] == "healthy"
        and minio["status"] == "running"
        and minio["health"] == "healthy"
        and postgres_init["status"] == "exited"
        and postgres_init["exit_code"] == 0
        and minio_init["status"] == "exited"
        and minio_init["exit_code"] == 0
    )
