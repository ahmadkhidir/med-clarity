"""C-002/C-003 preferences contract tests (FEAT-012, Preference entity)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.jobs.clock import FixedClock
from app.models.preference import Preference

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
SESSION_KEY = "preferences-test-session-key-001"
SECOND_SESSION_KEY = "preferences-test-session-key-002"


def session_headers(session_key: str = SESSION_KEY) -> dict[str, str]:
    return {"X-Session-Key": session_key}


def valid_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "language": "pcm",
        "textSize": "large",
        "highContrast": True,
        "autoplay": False,
        "reduceMotion": True,
    }
    payload.update(overrides)
    return payload


def assert_error_envelope(body: dict[str, object], correlation_id: str, code: str) -> None:
    error = body["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    assert set(error) <= {"code", "message", "correlationId", "retryable"}


def save(api_client: TestClient, payload: dict[str, object], *, session_key: str = SESSION_KEY):
    return api_client.put(
        "/preferences/current", headers=session_headers(session_key), json=payload
    )


def test_read_preferences_first_visit_returns_null(api_client: TestClient) -> None:
    response = api_client.get(
        "/preferences",
        headers={**session_headers(), "X-Correlation-ID": "corr-pref-null"},
    )

    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "corr-pref-null"
    assert response.json() == {"preference": None}


def test_save_then_read_round_trip(api_client: TestClient) -> None:
    saved = save(api_client, valid_payload())

    assert saved.status_code == 200
    body = saved.json()
    assert set(body) == {
        "id",
        "sessionKey",
        "language",
        "textSize",
        "highContrast",
        "autoplay",
        "reduceMotion",
        "updatedAt",
    }
    assert body["id"]
    assert body["sessionKey"] == SESSION_KEY
    assert body["language"] == "pcm"
    assert body["textSize"] == "large"
    assert body["highContrast"] is True
    assert body["autoplay"] is False
    assert body["reduceMotion"] is True
    assert body["updatedAt"].startswith("2026-12-15T12:00:00")

    read = api_client.get("/preferences", headers=session_headers())
    assert read.status_code == 200
    assert read.json() == {"preference": body}


def test_save_is_idempotent_for_same_editable_values(
    api_client: TestClient, clock: FixedClock
) -> None:
    first = save(api_client, valid_payload())
    assert first.status_code == 200

    clock.advance_to(NOW + timedelta(hours=1))
    second = save(api_client, valid_payload())

    assert second.status_code == 200
    assert second.json() == first.json()


def test_save_upserts_replacing_editable_values(
    api_client: TestClient,
    clock: FixedClock,
    session_factory: sessionmaker[Session],
) -> None:
    first = save(api_client, valid_payload())
    assert first.status_code == 200

    clock.advance_to(NOW + timedelta(hours=2))
    updated = save(
        api_client,
        valid_payload(
            language="ha",
            textSize="xlarge",
            highContrast=False,
            autoplay=True,
            reduceMotion=False,
        ),
    )

    assert updated.status_code == 200
    body = updated.json()
    assert body["id"] == first.json()["id"]
    assert body["sessionKey"] == SESSION_KEY
    assert body["language"] == "ha"
    assert body["textSize"] == "xlarge"
    assert body["highContrast"] is False
    assert body["autoplay"] is True
    assert body["reduceMotion"] is False
    assert body["updatedAt"].startswith("2026-12-15T14:00:00")

    read = api_client.get("/preferences", headers=session_headers())
    assert read.json() == {"preference": body}

    with session_factory() as session:
        count = session.scalar(
            select(func.count())
            .select_from(Preference)
            .where(Preference.session_key == SESSION_KEY)
        )
        assert count == 1


def test_preferences_are_isolated_between_session_keys(api_client: TestClient) -> None:
    first = save(api_client, valid_payload(language="ha"))
    assert first.status_code == 200

    other_first_visit = api_client.get(
        "/preferences", headers=session_headers(SECOND_SESSION_KEY)
    )
    assert other_first_visit.status_code == 200
    assert other_first_visit.json() == {"preference": None}

    second = save(
        api_client, valid_payload(language="ig"), session_key=SECOND_SESSION_KEY
    )
    assert second.status_code == 200
    assert second.json()["id"] != first.json()["id"]
    assert second.json()["sessionKey"] == SECOND_SESSION_KEY

    reread_first = api_client.get("/preferences", headers=session_headers())
    assert reread_first.json() == {"preference": first.json()}


@pytest.mark.parametrize(
    "headers",
    [{}, {"X-Session-Key": "invalid key"}, {"X-Session-Key": "x" * 129}],
)
def test_read_preferences_requires_session_key(
    api_client: TestClient, headers: dict[str, str]
) -> None:
    response = api_client.get(
        "/preferences", headers={**headers, "X-Correlation-ID": "corr-pref-401"}
    )

    assert response.status_code == 401
    assert response.headers["X-Correlation-ID"] == "corr-pref-401"
    assert_error_envelope(response.json(), "corr-pref-401", "unauthorized")


def test_save_preferences_requires_session_key(api_client: TestClient) -> None:
    response = api_client.put(
        "/preferences/current",
        headers={"X-Correlation-ID": "corr-pref-put-401"},
        json=valid_payload(),
    )

    assert response.status_code == 401
    assert_error_envelope(response.json(), "corr-pref-put-401", "unauthorized")

    # The rejected save must not create a preference for any session.
    read = api_client.get("/preferences", headers=session_headers())
    assert read.json() == {"preference": None}


@pytest.mark.parametrize(
    "payload",
    [
        valid_payload(language="fr"),
        valid_payload(language=""),
        valid_payload(textSize="small"),
        valid_payload(highContrast="yes"),
        valid_payload(autoplay=1),
        valid_payload(reduceMotion=None),
        valid_payload(id="client-assigned-id"),
        valid_payload(sessionKey="client-assigned-key"),
        valid_payload(updatedAt="2026-12-15T12:00:00Z"),
        {k: v for k, v in valid_payload().items() if k != "language"},
        {k: v for k, v in valid_payload().items() if k != "reduceMotion"},
        {},
    ],
)
def test_save_preferences_rejects_invalid_values_with_422(
    api_client: TestClient, payload: dict[str, object]
) -> None:
    response = api_client.put(
        "/preferences/current",
        headers={**session_headers(), "X-Correlation-ID": "corr-pref-422"},
        json=payload,
    )

    assert response.status_code == 422
    assert response.headers["X-Correlation-ID"] == "corr-pref-422"
    assert_error_envelope(response.json(), "corr-pref-422", "validation_error")

    read = api_client.get("/preferences", headers=session_headers())
    assert read.json() == {"preference": None}