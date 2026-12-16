"""C-017 visit summary contract, ordering, states, auth, envelope, and log hygiene tests."""

from __future__ import annotations

import json
from datetime import timedelta
from io import StringIO

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from summary_helpers import (
    NOW,
    SECOND_SESSION_KEY,
    SECRET_ITEM_TEXT,
    SECRET_QUOTE,
    SECRET_TRANSCRIPT,
    SESSION_KEY,
    assert_error_envelope,
    bearer_headers,
    grant_dual_consent,
    seed_summary,
    seed_transcript,
    session_headers,
    start_consultation,
)

from app.jobs.clock import FixedClock
from app.models.consultation import Consultation
from app.services.extraction.service import SummaryService


def _seed_ordered_summary(
    client: TestClient,
    session_factory: sessionmaker[Session],
    *,
    session_key: str = SESSION_KEY,
) -> tuple[str, str]:
    consultation_id, token = start_consultation(client, session_key=session_key)
    grant_dual_consent(client, consultation_id, session_key=session_key)
    seed_transcript(
        session_factory,
        consultation_id,
        segments=[
            {
                "id": f"seg-{consultation_id}-cond-0",
                "text": "Condition matter zero",
                "start_seconds": 0.0,
            },
            {
                "id": f"seg-{consultation_id}-cond-1",
                "text": "Condition matter one",
                "start_seconds": 1.0,
            },
            {
                "id": f"seg-{consultation_id}-test",
                "text": "Blood test performed",
                "start_seconds": 2.0,
            },
            {
                "id": f"seg-{consultation_id}-med-0",
                "text": "Ibuprofen morning",
                "start_seconds": 3.0,
            },
            {
                "id": f"seg-{consultation_id}-med-1-early",
                "text": "Panadol early quote",
                "start_seconds": 4.0,
            },
            {
                "id": f"seg-{consultation_id}-med-1-late",
                "text": "Panadol late quote",
                "start_seconds": 5.0,
            },
            {
                "id": f"seg-{consultation_id}-follow",
                "text": "Return in two weeks",
                "start_seconds": 6.0,
            },
            {
                "id": f"seg-{consultation_id}-warn",
                "text": "Come back if fever",
                "start_seconds": 7.0,
            },
        ],
    )
    seed_summary(
        session_factory,
        consultation_id,
        status="ready",
        items=[
            # Deliberately inserted out of section/position order.
            {
                "id": f"item-{consultation_id}-warn",
                "section": "warning_signs",
                "text": "Return if fever",
                "position": 0,
                "flags": [],
                "genericName": None,
                "sources": [
                    {
                        "segmentId": f"seg-{consultation_id}-warn",
                        "quote": "Come back if fever",
                    }
                ],
            },
            {
                "id": f"item-{consultation_id}-follow",
                "section": "follow_up",
                "text": "Return in two weeks",
                "position": 0,
                "flags": ["corrected_instruction"],
                "genericName": None,
                "sources": [
                    {
                        "segmentId": f"seg-{consultation_id}-follow",
                        "quote": "Return in two weeks",
                    }
                ],
            },
            {
                "id": f"item-{consultation_id}-med-1",
                "section": "medicines",
                "text": "Panadol 500 mg",
                "position": 1,
                "flags": ["unconfirmed_dose"],
                "genericName": "Paracetamol",
                "sources": [
                    # Inserted in reverse chronological order; response sorts by segment time.
                    {
                        "id": f"src-{consultation_id}-med-1-late",
                        "segmentId": f"seg-{consultation_id}-med-1-late",
                        "quote": "Panadol late quote",
                    },
                    {
                        "id": f"src-{consultation_id}-med-1-early",
                        "segmentId": f"seg-{consultation_id}-med-1-early",
                        "quote": "Panadol early quote",
                    },
                ],
            },
            {
                "id": f"item-{consultation_id}-med-0",
                "section": "medicines",
                "text": "Ibuprofen",
                "position": 0,
                "flags": ["unverified_medicine"],
                "genericName": None,
                "sources": [
                    {
                        "segmentId": f"seg-{consultation_id}-med-0",
                        "quote": "Ibuprofen morning",
                    }
                ],
            },
            {
                "id": f"item-{consultation_id}-test",
                "section": "tests",
                "text": "Blood test",
                "position": 0,
                "flags": ["result_not_in_visit"],
                "genericName": None,
                "sources": [
                    {
                        "segmentId": f"seg-{consultation_id}-test",
                        "quote": "Blood test performed",
                    }
                ],
            },
            {
                "id": f"item-{consultation_id}-cond-1",
                "section": "condition",
                "text": "Condition one",
                "position": 1,
                "flags": [],
                "genericName": None,
                "sources": [
                    {
                        "segmentId": f"seg-{consultation_id}-cond-1",
                        "quote": "Condition matter one",
                    }
                ],
            },
            {
                "id": f"item-{consultation_id}-cond-0",
                "section": "condition",
                "text": "Condition zero",
                "position": 0,
                "flags": [],
                "genericName": None,
                "sources": [
                    {
                        "segmentId": f"seg-{consultation_id}-cond-0",
                        "quote": "Condition matter zero",
                    }
                ],
            },
        ],
    )
    return consultation_id, token


def test_get_summary_returns_ordered_items_sources_flags_and_no_internal_fields(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    consultation_id, _token = _seed_ordered_summary(api_client, session_factory)

    response = api_client.get(
        f"/consultations/{consultation_id}/summary",
        headers={**session_headers(), "X-Correlation-ID": "corr-summary-200"},
    )

    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "corr-summary-200"
    body = response.json()
    assert set(body) == {"summary", "items"}
    summary = body["summary"]
    assert set(summary) == {
        "id",
        "consultationId",
        "status",
        "createdAt",
        "updatedAt",
    }
    assert summary["id"] == f"sum-{consultation_id}"
    assert summary["consultationId"] == consultation_id
    assert summary["status"] == "ready"

    items = body["items"]
    assert [item["section"] for item in items] == [
        "condition",
        "condition",
        "tests",
        "medicines",
        "medicines",
        "follow_up",
        "warning_signs",
    ]
    assert [item["position"] for item in items[:2]] == [0, 1]
    assert [item["position"] for item in items[3:5]] == [0, 1]
    assert [item["text"] for item in items[3:5]] == ["Ibuprofen", "Panadol 500 mg"]

    required_item_keys = {
        "id",
        "summaryId",
        "section",
        "text",
        "position",
        "flags",
        "genericName",
        "createdAt",
        "sources",
    }
    required_source_keys = {"id", "summaryItemId", "segmentId", "quote"}
    for item in items:
        assert set(item) == required_item_keys
        assert item["summaryId"] == summary["id"]
        for source in item["sources"]:
            assert set(source) == required_source_keys
            assert source["summaryItemId"] == item["id"]

    by_id = {item["id"]: item for item in items}
    medicine = by_id[f"item-{consultation_id}-med-1"]
    assert medicine["flags"] == ["unconfirmed_dose"]
    assert medicine["genericName"] == "Paracetamol"
    assert [source["segmentId"] for source in medicine["sources"]] == [
        f"seg-{consultation_id}-med-1-early",
        f"seg-{consultation_id}-med-1-late",
    ]
    assert by_id[f"item-{consultation_id}-med-0"]["genericName"] is None
    assert by_id[f"item-{consultation_id}-test"]["flags"] == ["result_not_in_visit"]

    for internal_field in (
        "objectKey",
        "recordingId",
        "idempotencyKey",
        "attempts",
        "leaseExpiresAt",
        "lastErrorCode",
    ):
        assert internal_field not in response.text


def test_get_summary_ready_empty_summary_returns_items_empty(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    consultation_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    seed_transcript(session_factory, consultation_id)
    seed_summary(session_factory, consultation_id, status="ready", items=[])

    response = api_client.get(
        f"/consultations/{consultation_id}/summary", headers=session_headers()
    )

    assert response.status_code == 200
    assert response.json()["summary"]["status"] == "ready"
    assert response.json()["items"] == []


@pytest.mark.parametrize("status", ["pending", "failed"])
def test_get_summary_pending_or_failed_returns_409_with_no_items(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    status: str,
) -> None:
    consultation_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    seed_transcript(session_factory, consultation_id)
    seed_summary(
        session_factory,
        consultation_id,
        status=status,
        items=[
            {
                "section": "medicines",
                "text": "Should not be exposed",
                "position": 0,
                "flags": [],
                "genericName": None,
                "sources": [
                    {
                        "segmentId": f"seg-{consultation_id}-1",
                        "quote": SECRET_TRANSCRIPT,
                    }
                ],
            }
        ],
    )

    response = api_client.get(
        f"/consultations/{consultation_id}/summary",
        headers={**session_headers(), "X-Correlation-ID": "corr-summary-409"},
    )

    assert response.status_code == 409
    assert response.headers["X-Correlation-ID"] == "corr-summary-409"
    body = response.json()
    assert_error_envelope(body, "corr-summary-409", "conflict")
    assert "items" not in body
    assert "Should not be exposed" not in response.text


def test_get_summary_missing_summary_or_no_usable_speech_returns_409(
    api_client: TestClient,
) -> None:
    consultation_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)

    response = api_client.get(
        f"/consultations/{consultation_id}/summary",
        headers={**session_headers(), "X-Correlation-ID": "corr-no-summary"},
    )

    assert response.status_code == 409
    assert_error_envelope(response.json(), "corr-no-summary", "conflict")


def test_get_summary_auth_scope_expiry_and_deletion_errors(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    consultation_id, token = _seed_ordered_summary(api_client, session_factory)
    _other_id, other_token = start_consultation(
        api_client, session_key=SECOND_SESSION_KEY
    )

    missing = api_client.get(
        f"/consultations/{consultation_id}/summary",
        headers={"X-Correlation-ID": "corr-summary-401"},
    )
    wrong_session = api_client.get(
        f"/consultations/{consultation_id}/summary",
        headers={
            **session_headers(SECOND_SESSION_KEY),
            "X-Correlation-ID": "corr-summary-401",
        },
    )
    cross_token = api_client.get(
        f"/consultations/{consultation_id}/summary",
        headers={**bearer_headers(other_token), "X-Correlation-ID": "corr-summary-401"},
    )
    for response in (missing, wrong_session, cross_token):
        assert response.status_code == 401
        assert_error_envelope(response.json(), "corr-summary-401", "unauthorized")

    unknown = api_client.get(
        "/consultations/unknown-consultation/summary",
        headers={**session_headers(), "X-Correlation-ID": "corr-summary-404"},
    )
    assert unknown.status_code == 404
    assert_error_envelope(unknown.json(), "corr-summary-404", "not_found")

    clock.advance_to(NOW + timedelta(days=14))
    expired_session = api_client.get(
        f"/consultations/{consultation_id}/summary",
        headers={**session_headers(), "X-Correlation-ID": "corr-summary-410"},
    )
    expired_bearer = api_client.get(
        f"/consultations/{consultation_id}/summary",
        headers={
            **bearer_headers(token),
            "X-Correlation-ID": "corr-summary-410",
        },
    )
    for response in (expired_session, expired_bearer):
        assert response.status_code == 410
        assert_error_envelope(response.json(), "corr-summary-410", "gone")

    revoked_id, _revoked_token = _seed_ordered_summary(api_client, session_factory)
    revoked = api_client.post(
        f"/consultations/{revoked_id}/consent/revoke",
        headers=session_headers(),
    )
    assert revoked.status_code == 200
    after_revoke = api_client.get(
        f"/consultations/{revoked_id}/summary",
        headers={**session_headers(), "X-Correlation-ID": "corr-summary-revoked"},
    )
    assert after_revoke.status_code == 410
    assert_error_envelope(after_revoke.json(), "corr-summary-revoked", "gone")

    deleted_id, _deleted_token = start_consultation(api_client)
    with session_factory() as session:
        consultation = session.get(Consultation, deleted_id)
        assert consultation is not None
        consultation.status = "deleted"
        session.commit()
    deleted = api_client.get(
        f"/consultations/{deleted_id}/summary",
        headers={**session_headers(), "X-Correlation-ID": "corr-summary-deleted"},
    )
    assert deleted.status_code == 410
    assert_error_envelope(deleted.json(), "corr-summary-deleted", "gone")


def test_get_summary_unhandled_error_returns_safe_500_envelope(
    application: FastAPI,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TestClient(application, raise_server_exceptions=False) as client:
        consultation_id, _token = start_consultation(client)
        grant_dual_consent(client, consultation_id)
        seed_transcript(session_factory, consultation_id)
        seed_summary(session_factory, consultation_id, status="ready", items=[])

        def fail(self: SummaryService, access: object) -> object:
            raise RuntimeError("SUMMARY_SECRET_EXCEPTION")

        monkeypatch.setattr(SummaryService, "get_summary", fail)
        response = client.get(
            f"/consultations/{consultation_id}/summary",
            headers={**session_headers(), "X-Correlation-ID": "corr-summary-500"},
        )

    assert response.status_code == 500
    assert_error_envelope(response.json(), "corr-summary-500", "internal_error")
    assert "SUMMARY_SECRET_EXCEPTION" not in response.text


def test_get_summary_logs_never_expose_patient_content(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    log_buffer: StringIO,
) -> None:
    consultation_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    seed_transcript(
        session_factory,
        consultation_id,
        segments=[{"id": "seg-log", "text": SECRET_TRANSCRIPT, "start_seconds": 0.0}],
    )
    seed_summary(
        session_factory,
        consultation_id,
        status="ready",
        items=[
            {
                "section": "condition",
                "text": SECRET_ITEM_TEXT,
                "position": 0,
                "flags": [],
                "genericName": None,
                "sources": [{"segmentId": "seg-log", "quote": SECRET_QUOTE}],
            }
        ],
    )

    response = api_client.get(
        f"/consultations/{consultation_id}/summary",
        headers={**session_headers(), "X-Correlation-ID": "corr-summary-log"},
    )

    assert response.status_code == 200
    output = log_buffer.getvalue()
    for secret in (SECRET_TRANSCRIPT, SECRET_ITEM_TEXT, SECRET_QUOTE):
        assert secret not in output
    events = [json.loads(line) for line in output.splitlines() if line.strip()]
    requests = [event for event in events if event["event"] == "http_request"]
    assert any(event["correlation_id"] == "corr-summary-log" for event in requests)
