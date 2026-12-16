"""Regression: expired signed links stay 410 after the hourly retention job purges AccessLink."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from helpers import (
    NOW,
    SECOND_SESSION_KEY,
    FakeObjectStore,
    bearer_headers,
    session_headers,
    start_consultation,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.jobs.clock import FixedClock
from app.jobs.retention import RetentionJob
from app.models.consultation import AccessLink
from app.services.consent.tokens import issue_access_token


def assert_error_envelope(body: dict[str, object], correlation_id: str, code: str) -> None:
    error = body["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    assert set(error) <= {"code", "message", "correlationId", "retryable"}


def test_expired_bearer_link_returns_410_after_retention_purge_and_unknown_stays_401(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
    settings: Settings,
) -> None:
    consultation_id, token = start_consultation(api_client)

    # A validly signed token that is not the stored link remains an unknown-link 401 while active.
    unknown_link = issue_access_token(
        consultation_id=consultation_id,
        created_at=NOW,
        expires_at=NOW + timedelta(days=14),
        session_key=SECOND_SESSION_KEY,
        settings=settings,
    )
    active_unknown = api_client.get(
        f"/consultations/{consultation_id}",
        headers={**bearer_headers(unknown_link), "X-Correlation-ID": "corr-unknown-link"},
    )
    assert active_unknown.status_code == 401
    assert_error_envelope(active_unknown.json(), "corr-unknown-link", "unauthorized")

    clock.advance_to(NOW + timedelta(days=14))
    job = RetentionJob(
        session_factory=session_factory,
        object_store=object_store,
        clock=clock,
    )
    result = job.run("retention-post-purge-regression")
    assert result.consultations_deleted == 1
    with session_factory() as session:
        remaining_links = session.scalar(
            select(func.count())
            .select_from(AccessLink)
            .where(AccessLink.consultation_id == consultation_id)
        )
        assert remaining_links == 0

    for path in (
        f"/consultations/{consultation_id}",
        f"/consultations/{consultation_id}/consent",
    ):
        response = api_client.get(
            path,
            headers={**bearer_headers(token), "X-Correlation-ID": "corr-post-purge-410"},
        )
        assert response.status_code == 410
        assert response.headers["X-Correlation-ID"] == "corr-post-purge-410"
        assert_error_envelope(response.json(), "corr-post-purge-410", "gone")

    session_response = api_client.get(
        f"/consultations/{consultation_id}",
        headers={**session_headers(), "X-Correlation-ID": "corr-post-purge-session"},
    )
    assert session_response.status_code == 410
    assert_error_envelope(session_response.json(), "corr-post-purge-session", "gone")

    malformed = api_client.get(
        f"/consultations/{consultation_id}",
        headers={**bearer_headers("not-a-signed-link"), "X-Correlation-ID": "corr-post-purge-401"},
    )
    assert malformed.status_code == 401
    assert_error_envelope(malformed.json(), "corr-post-purge-401", "unauthorized")
