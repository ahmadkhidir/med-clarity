"""Medicine-check confirmation tests for C-027 (FEAT-010)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from medicine_check_helpers import (
    SESSION_KEY,
    FakePrescriptionPhotoAdapter,
    confirm_check,
    consented_consultation,
    create_manual,
    seed_medicine_reference,
    seed_ready_summary,
    start_consultation,
    stored_checks,
    upload_photo,
)
from sqlalchemy.orm import sessionmaker

from app.adapters.prescription_photo import PrescriptionPhotoResult, ReadMedicineFields


def _photo_pending_check(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
    *,
    medicine_name: str = "Paracetamol",
    session_key: str = SESSION_KEY,
) -> tuple[str, str]:
    consultation_id = consented_consultation(api_client, session_factory, session_key=session_key)
    seed_ready_summary(session_factory, consultation_id)
    photo_adapter.queue(
        PrescriptionPhotoResult(
            medicines=(
                ReadMedicineFields(
                    medicine_name=medicine_name,
                    strength="500 mg",
                    printed_dose="One tablet twice daily",
                    confidence=0.9,
                ),
            )
        )
    )
    response = upload_photo(api_client, consultation_id, session_key=session_key)
    assert response.status_code == 201, response.text
    return consultation_id, str(response.json()["checks"][0]["id"])


def test_confirm_pending_check_resolves_confirmed_with_reference_match(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
) -> None:
    consultation_id, check_id = _photo_pending_check(api_client, session_factory, photo_adapter)

    response = confirm_check(
        api_client, consultation_id, check_id, strength="250 mg", printed_dose="Half tablet daily"
    )

    assert response.status_code == 200, response.text
    check = response.json()
    assert check["status"] == "confirmed"
    assert check["belongsToConsultation"] is True
    assert check["medicineReferenceId"] == "med-paracetamol"
    assert check["strength"] == "250 mg"
    assert check["printedDose"] == "Half tablet daily"
    assert check["confirmedAt"] is not None
    # Photo provenance survives confirmation.
    assert check["confidence"] == 0.9
    assert check["expiresAt"] is not None
    assert check["photoObjectKey"] is None


def test_confirm_after_mismatch_choosing_visit_medicine_resolves_confirmed(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
) -> None:
    seed_medicine_reference(
        session_factory,
        reference_id="med-ibuprofen",
        generic_name="Ibuprofen",
        brand_names=["Brufen"],
        strength="400 mg",
    )
    consultation_id, check_id = _photo_pending_check(
        api_client, session_factory, photo_adapter, medicine_name="Ibuprofen"
    )
    assert stored_checks(session_factory)[0].status == "mismatch"

    response = confirm_check(api_client, consultation_id, check_id)

    assert response.status_code == 200, response.text
    check = response.json()
    assert check["medicineName"] == "Paracetamol"
    assert check["status"] == "confirmed"
    assert check["medicineReferenceId"] == "med-paracetamol"


def test_confirm_outside_reference_set_resolves_unverified(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
) -> None:
    consultation_id, check_id = _photo_pending_check(
        api_client, session_factory, photo_adapter, medicine_name="Zorblaxin"
    )

    response = confirm_check(api_client, consultation_id, check_id, medicine_name="Zorblaxin")

    assert response.status_code == 200, response.text
    check = response.json()
    assert check["status"] == "unverified"
    assert check["medicineReferenceId"] is None
    assert check["confirmedAt"] is not None
    assert check["belongsToConsultation"] is True


def test_confirm_without_belonging_confirmation_is_blocked_and_stores_nothing(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
) -> None:
    consultation_id, check_id = _photo_pending_check(api_client, session_factory, photo_adapter)

    response = confirm_check(
        api_client, consultation_id, check_id, strength="999 mg", belongs=False
    )

    assert response.status_code == 422, response.text
    stored = stored_checks(session_factory)
    assert len(stored) == 1
    assert stored[0].status == "pending"
    assert stored[0].belongs_to_consultation is False
    assert stored[0].strength == "500 mg"
    assert stored[0].confirmed_at is None


def test_confirming_an_already_confirmed_check_conflicts(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
) -> None:
    consultation_id, check_id = _photo_pending_check(api_client, session_factory, photo_adapter)
    first = confirm_check(api_client, consultation_id, check_id)
    assert first.status_code == 200, first.text

    second = confirm_check(api_client, consultation_id, check_id)

    assert second.status_code == 409, second.text


def test_confirming_a_manual_check_conflicts(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    created = create_manual(api_client, consultation_id)
    assert created.status_code == 201, created.text
    check_id = str(created.json()["id"])

    response = confirm_check(api_client, consultation_id, check_id)

    assert response.status_code == 409, response.text


def test_confirm_unknown_or_foreign_check_is_not_found(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
) -> None:
    consultation_id, check_id = _photo_pending_check(api_client, session_factory, photo_adapter)
    other_id = _photo_pending_check(
        api_client,
        session_factory,
        photo_adapter,
        session_key="medicine-check-test-session-key-002",
    )[0]

    unknown = confirm_check(api_client, consultation_id, "no-such-check")
    assert unknown.status_code == 404, unknown.text

    foreign = confirm_check(
        api_client,
        other_id,
        check_id,
        session_key="medicine-check-test-session-key-002",
    )
    assert foreign.status_code == 404, foreign.text


def test_confirm_without_dual_consent_is_forbidden(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    consultation_id, _token = start_consultation(
        api_client, session_key="medicine-check-test-session-key-003"
    )

    response = confirm_check(
        api_client,
        consultation_id,
        "any-check",
        session_key="medicine-check-test-session-key-003",
    )

    assert response.status_code == 403, response.text