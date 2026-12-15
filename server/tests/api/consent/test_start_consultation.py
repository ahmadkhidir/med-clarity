"""C-004 start consultation contract, token hashing, validation, and rollback tests."""

from __future__ import annotations

import hashlib
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from helpers import NOW, SESSION_KEY
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.jobs.clock import FixedClock
from app.models.consultation import AccessLink, Consultation
from app.services.consent import ConsentService


def _assert_error_envelope(body: dict[str, object], correlation_id: str, code: str) -> None:
    error = body["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    assert set(error) <= {"code", "message", "correlationId", "retryable"}


def test_start_consultation_returns_201_exact_shape_and_stores_only_token_hash(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    response = api_client.post(
        "/consultations/start",
        headers={"X-Session-Key": SESSION_KEY, "X-Correlation-ID": "corr-start-1"},
    )

    assert response.status_code == 201
    assert response.headers["X-Correlation-ID"] == "corr-start-1"
    body = response.json()
    assert set(body) == {"consultation", "accessToken"}
    consultation = body["consultation"]
    assert set(consultation) == {
        "id",
        "status",
        "createdAt",
        "updatedAt",
        "followUpDate",
        "retentionExpiresAt",
    }
    assert consultation["status"] == "consent_pending"
    assert consultation["followUpDate"] is None
    assert consultation["createdAt"] == NOW.isoformat().replace("+00:00", "Z")
    assert consultation["updatedAt"] == NOW.isoformat().replace("+00:00", "Z")
    expected_expiry = (NOW + timedelta(days=14)).isoformat().replace("+00:00", "Z")
    assert consultation["retentionExpiresAt"] == expected_expiry
    token = body["accessToken"]
    assert isinstance(token, str) and token

    with session_factory() as session:
        stored = session.get(Consultation, consultation["id"])
        assert stored is not None
        assert stored.status == "consent_pending"
        assert stored.created_at == NOW
        assert stored.updated_at == NOW
        assert stored.follow_up_date is None
        assert stored.retention_expires_at == NOW + timedelta(days=14)

        links = list(session.scalars(select(AccessLink)))
        assert len(links) == 1
        link = links[0]
        assert link.consultation_id == consultation["id"]
        assert link.token_hash == hashlib.sha256(token.encode("ascii")).hexdigest()
        assert link.token_hash != token
        assert len(link.token_hash) <= 128
        assert link.expires_at == NOW + timedelta(days=14)
        assert link.revoked_at is None
        assert link.created_at == NOW


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Session-Key": ""},
        {"X-Session-Key": "   "},
        {"X-Session-Key": "x" * 129},
        {"X-Session-Key": "invalid key"},
        {"X-Session-Key": "bad\ttab"},
    ],
)
def test_start_consultation_rejects_missing_or_invalid_session_key(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    headers: dict[str, str],
) -> None:
    request_headers = {**headers, "X-Correlation-ID": "corr-start-401"}
    response = api_client.post("/consultations/start", headers=request_headers)

    assert response.status_code == 401
    assert response.headers["X-Correlation-ID"] == "corr-start-401"
    _assert_error_envelope(response.json(), "corr-start-401", "unauthorized")
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Consultation)) == 0
        assert session.scalar(select(func.count()).select_from(AccessLink)) == 0


def test_start_consultation_rolls_back_consultation_when_commit_fails(
    session_factory: sessionmaker[Session],
    settings: Settings,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = session_factory()
    try:
        service = ConsentService(session=session, settings=settings, clock=clock)
        original_flush = session.flush

        def fail_commit() -> None:
            original_flush()
            raise RuntimeError("simulated commit failure")

        monkeypatch.setattr(session, "commit", fail_commit)
        with pytest.raises(RuntimeError, match="simulated commit failure"):
            service.start_consultation(SESSION_KEY)

        assert session.scalar(select(func.count()).select_from(Consultation)) == 0
        assert session.scalar(select(func.count()).select_from(AccessLink)) == 0
    finally:
        session.close()
