"""Medicine-check listing tests for C-024 (FEAT-010, NFR-037)."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from medicine_check_helpers import (
    NOW,
    SESSION_KEY,
    consented_consultation,
    create_manual,
    seed_ready_summary,
    session_headers,
    stored_checks,
    upload_photo,
)
from sqlalchemy.orm import sessionmaker

from app.jobs.clock import FixedClock
from app.models.consultation import Consultation


def _list(api_client: TestClient, consultation_id: str, *, session_key: str = SESSION_KEY):
    return api_client.get(
        f"/consultations/{consultation_id}/medicine-checks",
        headers=session_headers(session_key),
    )


def test_list_starts_empty(api_client: TestClient, session_factory: sessionmaker) -> None:
    consultation_id = consented_consultation(api_client, session_factory)

    response = _list(api_client, consultation_id)

    assert response.status_code == 200, response.text
    assert response.json() == {"checks": []}


def test_list_orders_by_uploaded_at_ascending(
    api_client: TestClient, session_factory: sessionmaker, clock: FixedClock
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    first = create_manual(api_client, consultation_id, medicine_name="Paracetamol")
    assert first.status_code == 201, first.text
    clock.advance_to(NOW + timedelta(hours=1))
    second = create_manual(api_client, consultation_id, medicine_name="Zorblaxin")
    assert second.status_code == 201, second.text

    response = _list(api_client, consultation_id)

    assert response.status_code == 200, response.text
    checks = response.json()["checks"]
    assert [c["id"] for c in checks] == [first.json()["id"], second.json()["id"]]
    assert [c["medicineName"] for c in checks] == ["Paracetamol", "Zorblaxin"]


def test_list_never_exposes_photo_object_keys(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(session_factory, consultation_id)
    created = upload_photo(api_client, consultation_id)
    assert created.status_code == 201, created.text
    stored_key = stored_checks(session_factory)[0].photo_object_key
    assert stored_key is not None
    assert stored_key not in created.text

    response = _list(api_client, consultation_id)

    assert response.status_code == 200, response.text
    assert stored_key not in response.text
    check = response.json()["checks"][0]
    assert check["photoObjectKey"] is None
    assert check["expiresAt"] is not None


def test_list_only_returns_this_consultations_checks(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    first_id = consented_consultation(api_client, session_factory)
    second_id = consented_consultation(
        api_client, session_factory, session_key="medicine-check-test-session-key-002"
    )
    assert create_manual(api_client, first_id).status_code == 201
    assert (
        create_manual(
            api_client,
            second_id,
            medicine_name="Zorblaxin",
            session_key="medicine-check-test-session-key-002",
        ).status_code
        == 201
    )

    response = _list(api_client, second_id, session_key="medicine-check-test-session-key-002")

    assert response.status_code == 200, response.text
    checks = response.json()["checks"]
    assert len(checks) == 1
    assert checks[0]["consultationId"] == second_id
    assert checks[0]["medicineName"] == "Zorblaxin"


def test_list_for_deleted_consultation_is_gone(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = "deleted"
        session.commit()

    response = _list(api_client, consultation_id)

    assert response.status_code == 410, response.text


def test_list_without_access_is_unauthorized(api_client: TestClient) -> None:
    response = api_client.get("/consultations/some-id/medicine-checks")
    assert response.status_code == 401, response.text