"""Phase 11 gate acceptance tests for preferences retention (FEAT-012, C-002, C-003, NFR-042).

Gate-only boundary beyond the #119/#120 contract suite: the hourly retention job
purges a Preference exactly 30 days after its last use (`Preference.updatedAt`),
keeps it one second before that boundary, and a later save with new values
refreshes the retention clock. No live provider or object store is touched.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.jobs.clock import FixedClock
from app.jobs.retention import RetentionJob

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
SESSION_KEY = "phase11-gate-session-key-001"
SECOND_SESSION_KEY = "phase11-gate-session-key-002"


class _NoOpObjectStore:
    """Retention phases with no due audio or photos never call the store."""

    def __init__(self) -> None:
        self.deleted: list[tuple[object, str]] = []

    def delete(self, bucket: object, key: str) -> None:
        self.deleted.append((bucket, key))


def _headers(session_key: str = SESSION_KEY) -> dict[str, str]:
    return {"X-Session-Key": session_key}


def _payload(language: str = "ha") -> dict[str, object]:
    return {
        "language": language,
        "textSize": "large",
        "highContrast": True,
        "autoplay": False,
        "reduceMotion": False,
    }


def _save(
    api_client: TestClient, language: str = "ha", *, session_key: str = SESSION_KEY
) -> dict[str, object]:
    response = api_client.put(
        "/preferences/current", headers=_headers(session_key), json=_payload(language)
    )
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def _read(api_client: TestClient, *, session_key: str = SESSION_KEY) -> dict[str, object] | None:
    response = api_client.get("/preferences", headers=_headers(session_key))
    assert response.status_code == 200, response.text
    preference = response.json()["preference"]
    return preference if isinstance(preference, dict) else None


def _run_retention(session_factory: sessionmaker[Session], clock: FixedClock, key: str):
    job = RetentionJob(
        session_factory=session_factory,
        object_store=_NoOpObjectStore(),  # type: ignore[arg-type]
        clock=clock,
    )
    return job.run(key)


def test_gate_preference_purge_boundary_thirty_days_after_last_use(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    """NFR-042: kept one second before 30 days after last use, purged at the boundary."""
    saved = _save(api_client)
    assert saved["updatedAt"].startswith("2026-12-15T12:00:00")

    clock.advance_to(NOW + timedelta(days=30) - timedelta(seconds=1))
    result = _run_retention(session_factory, clock, "gate-pref-boundary-before")
    assert result.preferences_deleted == 0
    assert _read(api_client) == saved

    clock.advance_to(NOW + timedelta(days=30))
    result = _run_retention(session_factory, clock, "gate-pref-boundary-at")
    assert result.preferences_deleted == 1
    assert _read(api_client) is None


def test_gate_preference_last_use_refresh_extends_retention(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    """NFR-042: retention runs from the last save with new values, not from creation."""
    _save(api_client, "en-NG")
    other = _save(api_client, "pcm", session_key=SECOND_SESSION_KEY)

    clock.advance_to(NOW + timedelta(days=20))
    refreshed = _save(api_client, "ha")
    assert refreshed["updatedAt"].startswith("2027-01-04T12:00:00")

    # 30 days after creation but only 10 days after the last use of SESSION_KEY:
    # its preference survives while the untouched second session is purged.
    clock.advance_to(NOW + timedelta(days=30))
    result = _run_retention(session_factory, clock, "gate-pref-refresh-survives")
    assert result.preferences_deleted == 1
    assert _read(api_client) == refreshed
    assert _read(api_client, session_key=SECOND_SESSION_KEY) is None
    assert other["sessionKey"] == SECOND_SESSION_KEY

    clock.advance_to(NOW + timedelta(days=50))
    result = _run_retention(session_factory, clock, "gate-pref-refresh-purged")
    assert result.preferences_deleted == 1
    assert _read(api_client) is None