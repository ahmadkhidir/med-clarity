"""C-001 health contract and correlation ID behavior."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.correlation import MAX_CORRELATION_ID_LENGTH, resolve_correlation_id


def test_health_returns_only_the_contract_status(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.headers["content-type"].split(";")[0] == "application/json"
    assert response.json() == {"status": "ok"}
    correlation_id = response.headers["X-Correlation-ID"]
    assert 1 <= len(correlation_id) <= MAX_CORRELATION_ID_LENGTH


def test_health_accepts_and_propagates_a_client_correlation_id(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Correlation-ID": "client-corr-42"})

    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "client-corr-42"
    assert response.json() == {"status": "ok"}


def test_health_generates_a_correlation_id_when_header_is_missing(client: TestClient) -> None:
    response = client.get("/health")

    correlation_id = response.headers["X-Correlation-ID"]
    assert correlation_id
    assert len(correlation_id) <= MAX_CORRELATION_ID_LENGTH


@pytest.mark.parametrize("invalid_header", ["   ", "x" * 129])
def test_health_replaces_invalid_correlation_id_header(
    client: TestClient, invalid_header: str
) -> None:
    response = client.get("/health", headers={"X-Correlation-ID": invalid_header})

    assert response.status_code == 200
    resolved = response.headers["X-Correlation-ID"]
    assert resolved != invalid_header
    assert 1 <= len(resolved) <= MAX_CORRELATION_ID_LENGTH
    assert resolved.strip() == resolved


@pytest.mark.parametrize("candidate", ["line\nbreak", "tab\tcharacter", "x" * 129, ""])
def test_resolve_correlation_id_rejects_unsafe_candidates(candidate: str) -> None:
    resolved = resolve_correlation_id(candidate)

    assert 1 <= len(resolved) <= MAX_CORRELATION_ID_LENGTH
    assert all(character.isprintable() for character in resolved)
