"""C-005 `GET /consultations` contract tests for History (FEAT-011, NFR-021)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from consultation_helpers import (
    NOW,
    SECOND_SESSION_KEY,
    SESSION_KEY,
    assert_error_envelope,
    session_headers,
    start_consultation,
)
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.jobs.clock import FixedClock
from app.models.consultation import Consultation
from app.models.summary import SummaryItem, VisitSummary


def seed_summary(
    session_factory: sessionmaker[Session],
    consultation_id: str,
    *,
    status: str = "ready",
    medicines: list[tuple[int, str]] | None = None,
    other_items: list[tuple[str, int, str]] | None = None,
) -> None:
    """Insert one visit summary with the given items, in the order provided."""
    with session_factory() as session:
        summary = VisitSummary(
            id=f"summary-{consultation_id}",
            consultation_id=consultation_id,
            status=status,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(summary)
        session.flush()
        items: list[SummaryItem] = []
        for position, text in medicines or []:
            items.append(
                SummaryItem(
                    id=f"item-{consultation_id}-med-{position}",
                    summary_id=summary.id,
                    section="medicines",
                    text=text,
                    position=position,
                    flags=[],
                    generic_name=None,
                    created_at=NOW,
                )
            )
        for section, position, text in other_items or []:
            items.append(
                SummaryItem(
                    id=f"item-{consultation_id}-{section}-{position}",
                    summary_id=summary.id,
                    section=section,
                    text=text,
                    position=position,
                    flags=[],
                    generic_name=None,
                    created_at=NOW,
                )
            )
        session.add_all(items)
        session.commit()


def mutate_consultation(
    session_factory: sessionmaker[Session], consultation_id: str, **changes: object
) -> None:
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        for field, value in changes.items():
            setattr(consultation, field, value)
        session.commit()


def test_list_consultations_returns_empty_array_when_none_saved(
    api_client: TestClient,
) -> None:
    response = api_client.get(
        "/consultations",
        headers={**session_headers(), "X-Correlation-ID": "corr-list-empty"},
    )

    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "corr-list-empty"
    assert response.json() == {"consultations": []}


def test_list_consultations_orders_newest_first_with_medicines_in_position_order(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    first_id, _first_token, _first = start_consultation(api_client)
    clock.advance_to(NOW + timedelta(days=1))
    second_id, _second_token, _second = start_consultation(api_client)
    clock.advance_to(NOW + timedelta(days=2))
    third_id, _third_token, _third = start_consultation(api_client)

    mutate_consultation(
        session_factory, second_id, follow_up_date=date(2026, 12, 20)
    )
    # Seeded out of position order, with a non-medicines item mixed in.
    seed_summary(
        session_factory,
        first_id,
        medicines=[(1, "Ibuprofen 200 mg"), (0, "Paracetamol 500 mg")],
        other_items=[("condition", 0, "Fever")],
    )
    seed_summary(
        session_factory, third_id, medicines=[(0, "Amoxicillin 250 mg")]
    )

    response = api_client.get(
        "/consultations",
        headers={**session_headers(), "X-Correlation-ID": "corr-list-200"},
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"consultations"}
    rows = body["consultations"]
    assert [row["id"] for row in rows] == [third_id, second_id, first_id]
    for row in rows:
        assert set(row) == {
            "id",
            "status",
            "createdAt",
            "followUpDate",
            "retentionExpiresAt",
            "medicines",
        }
    assert rows[0]["createdAt"] == "2026-12-17T12:00:00Z"
    assert rows[0]["medicines"] == ["Amoxicillin 250 mg"]
    assert rows[0]["followUpDate"] is None
    assert rows[1]["medicines"] == []
    assert rows[1]["followUpDate"] == "2026-12-20"
    assert rows[2]["medicines"] == ["Paracetamol 500 mg", "Ibuprofen 200 mg"]


def test_list_consultations_includes_processing_rows_with_empty_medicines_until_summary_ready(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    processing_id, _token, _started = start_consultation(api_client)
    mutate_consultation(session_factory, processing_id, status="processing")
    seed_summary(
        session_factory,
        processing_id,
        status="pending",
        medicines=[(0, "Paracetamol 500 mg")],
    )
    clock.advance_to(NOW + timedelta(days=1))
    failed_id, _failed_token, _failed = start_consultation(api_client)
    mutate_consultation(session_factory, failed_id, status="failed")
    seed_summary(
        session_factory,
        failed_id,
        status="failed",
        medicines=[(0, "Ibuprofen 200 mg")],
    )

    response = api_client.get("/consultations", headers=session_headers())

    assert response.status_code == 200
    rows = response.json()["consultations"]
    assert [(row["id"], row["status"], row["medicines"]) for row in rows] == [
        (failed_id, "failed", []),
        (processing_id, "processing", []),
    ]


def test_list_consultations_omits_deleted_and_expired_rows(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    keep_id, _keep_token, _keep = start_consultation(api_client)
    clock.advance_to(NOW + timedelta(days=1))
    deleted_id, _deleted_token, _deleted = start_consultation(api_client)
    clock.advance_to(NOW + timedelta(days=2))
    expired_id, _expired_token, _expired = start_consultation(api_client)

    mutate_consultation(session_factory, deleted_id, status="deleted")
    # Retention expiring exactly now is already past the retention period (NFR-036).
    mutate_consultation(
        session_factory, expired_id, retention_expires_at=NOW + timedelta(days=2)
    )

    response = api_client.get("/consultations", headers=session_headers())

    assert response.status_code == 200
    rows = response.json()["consultations"]
    assert [row["id"] for row in rows] == [keep_id]


def test_list_consultations_is_scoped_to_the_calling_session(
    api_client: TestClient,
) -> None:
    own_id, _own_token, _own = start_consultation(api_client)
    other_id, _other_token, _other = start_consultation(
        api_client, session_key=SECOND_SESSION_KEY
    )

    own_response = api_client.get("/consultations", headers=session_headers())
    other_response = api_client.get(
        "/consultations", headers=session_headers(SECOND_SESSION_KEY)
    )
    unknown_response = api_client.get(
        "/consultations", headers=session_headers("brand-new-session-key-999")
    )

    assert own_response.status_code == 200
    assert [row["id"] for row in own_response.json()["consultations"]] == [own_id]
    assert other_response.status_code == 200
    assert [row["id"] for row in other_response.json()["consultations"]] == [other_id]
    assert unknown_response.status_code == 200
    assert unknown_response.json() == {"consultations": []}
    assert SESSION_KEY != SECOND_SESSION_KEY


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Session-Key": ""},
        {"X-Session-Key": "   "},
        {"X-Session-Key": "x" * 129},
        {"X-Session-Key": "invalid key"},
    ],
)
def test_list_consultations_rejects_missing_or_invalid_session_key(
    api_client: TestClient,
    headers: dict[str, str],
) -> None:
    response = api_client.get(
        "/consultations",
        headers={**headers, "X-Correlation-ID": "corr-list-401"},
    )

    assert response.status_code == 401
    assert response.headers["X-Correlation-ID"] == "corr-list-401"
    assert_error_envelope(response.json(), "corr-list-401", "unauthorized")
