"""Manual medicine-check entry tests for C-026 (FEAT-010)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from medicine_check_helpers import (
    NOW,
    consented_consultation,
    create_manual,
    start_consultation,
    stored_checks,
)
from sqlalchemy.orm import sessionmaker


def test_manual_entry_with_reference_match_is_confirmed(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)

    response = create_manual(api_client, consultation_id)

    assert response.status_code == 201, response.text
    check = response.json()
    assert check["consultationId"] == consultation_id
    assert check["medicineName"] == "Paracetamol"
    assert check["status"] == "confirmed"
    assert check["belongsToConsultation"] is True
    assert check["medicineReferenceId"] == "med-paracetamol"
    assert check["confidence"] is None
    assert check["photoObjectKey"] is None
    assert check["expiresAt"] is None
    assert check["confirmedAt"] == NOW.isoformat().replace("+00:00", "Z")

    stored = stored_checks(session_factory)
    assert len(stored) == 1
    assert stored[0].photo_object_key is None
    assert stored[0].expires_at is None
    assert stored[0].confidence is None


def test_manual_entry_outside_reference_set_is_unverified(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)

    response = create_manual(api_client, consultation_id, medicine_name="Zorblaxin")

    assert response.status_code == 201, response.text
    check = response.json()
    assert check["status"] == "unverified"
    assert check["medicineReferenceId"] is None
    assert check["belongsToConsultation"] is True
    assert check["confirmedAt"] is not None


def test_manual_entry_matches_brand_name_through_reference(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)

    response = create_manual(api_client, consultation_id, medicine_name="Panadol")

    assert response.status_code == 201, response.text
    check = response.json()
    assert check["status"] == "confirmed"
    assert check["medicineReferenceId"] == "med-paracetamol"


def test_manual_entry_without_belonging_confirmation_is_blocked(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)

    response = create_manual(api_client, consultation_id, belongs=False)

    assert response.status_code == 422, response.text
    assert stored_checks(session_factory) == []


def test_manual_entry_with_blank_field_is_a_validation_error(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)

    response = create_manual(api_client, consultation_id, medicine_name="   ")

    assert response.status_code == 422, response.text
    assert stored_checks(session_factory) == []


def test_manual_entry_without_dual_consent_is_forbidden(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    consultation_id, _token = start_consultation(api_client)

    response = create_manual(api_client, consultation_id)

    assert response.status_code == 403, response.text
    assert stored_checks(session_factory) == []


def test_manual_entry_needs_no_visit_summary(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    # No summary is seeded: manual entry stays available without a ready visit.
    consultation_id = consented_consultation(api_client, session_factory)

    response = create_manual(api_client, consultation_id, medicine_name="Ibuprofen")

    assert response.status_code == 201, response.text
    assert response.json()["status"] == "unverified"