"""Prescription-photo check tests for C-025 (FEAT-010, NFR-007, NFR-020, NFR-031, NFR-037)."""

from __future__ import annotations

import logging
from datetime import timedelta

from fastapi.testclient import TestClient
from medicine_check_helpers import (
    GIF_BYTES,
    JPEG_BYTES,
    NOW,
    PNG_BYTES,
    SECRET_MEDICINE,
    FakeObjectStore,
    FakePrescriptionPhotoAdapter,
    consented_consultation,
    seed_medicine_reference,
    seed_ready_summary,
    session_headers,
    start_consultation,
    stored_checks,
    upload_photo,
)
from sqlalchemy.orm import sessionmaker

from app.adapters.object_store import Bucket
from app.adapters.prescription_photo import (
    PrescriptionPhotoProviderUnavailable,
    PrescriptionPhotoResult,
    ReadMedicineFields,
)


def _medicine(
    name: str,
    *,
    strength: str = "500 mg",
    dose: str = "One tablet twice daily",
    confidence: float = 0.9,
) -> ReadMedicineFields:
    return ReadMedicineFields(
        medicine_name=name,
        strength=strength,
        printed_dose=dose,
        confidence=confidence,
    )


def test_clear_photo_matching_visit_creates_pending_linked_check(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
    object_store: FakeObjectStore,
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(session_factory, consultation_id)

    response = upload_photo(api_client, consultation_id)

    assert response.status_code == 201, response.text
    checks = response.json()["checks"]
    assert len(checks) == 1
    check = checks[0]
    assert check["consultationId"] == consultation_id
    assert check["medicineName"] == "Paracetamol"
    assert check["strength"] == "500 mg"
    assert check["printedDose"] == "One tablet twice daily"
    assert check["confidence"] == 0.92
    assert check["status"] == "pending"
    assert check["belongsToConsultation"] is False
    assert check["medicineReferenceId"] == "med-paracetamol"
    assert check["photoObjectKey"] is None
    assert check["confirmedAt"] is None
    assert check["expiresAt"] == (NOW + timedelta(hours=24)).isoformat().replace("+00:00", "Z")

    stored = stored_checks(session_factory)
    assert len(stored) == 1
    assert stored[0].photo_object_key is not None
    assert stored[0].photo_object_key.startswith(f"photos/{consultation_id}/")
    assert object_store.objects[(Bucket.PHOTO, stored[0].photo_object_key)] == JPEG_BYTES
    assert photo_adapter.requests[0][1] == "image/jpeg"


def test_multiple_medicines_in_one_photo_each_listed_separately(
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
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(
        session_factory,
        consultation_id,
        items=[
            {"text": "Paracetamol 500 mg twice daily", "genericName": "Paracetamol"},
            {"text": "Ibuprofen 400 mg when needed", "genericName": "Ibuprofen"},
        ],
    )
    photo_adapter.queue(
        PrescriptionPhotoResult(
            medicines=(
                _medicine("Paracetamol"),
                _medicine("Ibuprofen", strength="400 mg", dose="One tablet when needed"),
            )
        )
    )

    response = upload_photo(api_client, consultation_id)

    assert response.status_code == 201, response.text
    checks = response.json()["checks"]
    assert [c["medicineName"] for c in checks] == ["Paracetamol", "Ibuprofen"]
    assert [c["status"] for c in checks] == ["pending", "pending"]
    assert [c["medicineReferenceId"] for c in checks] == ["med-paracetamol", "med-ibuprofen"]
    # Both checks share the one stored photo and its expiry.
    stored = stored_checks(session_factory)
    assert stored[0].photo_object_key == stored[1].photo_object_key
    assert stored[0].expires_at == stored[1].expires_at


def test_photo_naming_a_different_medicine_than_the_visit_is_a_mismatch(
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
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(session_factory, consultation_id)
    photo_adapter.queue(
        PrescriptionPhotoResult(medicines=(_medicine("Ibuprofen", strength="400 mg"),))
    )

    response = upload_photo(api_client, consultation_id)

    assert response.status_code == 201, response.text
    check = response.json()["checks"][0]
    assert check["status"] == "mismatch"
    assert check["medicineReferenceId"] == "med-ibuprofen"
    assert check["belongsToConsultation"] is False


def test_brand_name_matching_visit_generic_through_reference_is_not_a_mismatch(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(session_factory, consultation_id)
    # The pack shows the brand name; the visit named the generic. The reference
    # confirms both name the same medicine, so the match is marked.
    photo_adapter.queue(PrescriptionPhotoResult(medicines=(_medicine("Panadol"),)))

    response = upload_photo(api_client, consultation_id)

    assert response.status_code == 201, response.text
    check = response.json()["checks"][0]
    assert check["status"] == "pending"
    assert check["medicineReferenceId"] == "med-paracetamol"


def test_medicine_outside_reference_set_matching_visit_is_unverified(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(
        session_factory,
        consultation_id,
        items=[{"text": "Zorblaxin 10 mg daily", "genericName": "Zorblaxin"}],
    )
    photo_adapter.queue(PrescriptionPhotoResult(medicines=(_medicine("Zorblaxin"),)))

    response = upload_photo(api_client, consultation_id)

    assert response.status_code == 201, response.text
    check = response.json()["checks"][0]
    assert check["status"] == "unverified"
    assert check["medicineReferenceId"] is None


def test_blurry_photo_returns_validation_response_and_persists_nothing(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
    object_store: FakeObjectStore,
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(session_factory, consultation_id)
    photo_adapter.queue(PrescriptionPhotoResult(medicines=()))

    response = upload_photo(api_client, consultation_id, data=PNG_BYTES, content_type="image/png")

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"
    assert stored_checks(session_factory) == []
    assert object_store.objects == {}


def test_photo_with_no_valid_fields_persists_nothing(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
    object_store: FakeObjectStore,
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(session_factory, consultation_id)
    photo_adapter.queue(PrescriptionPhotoResult(medicines=(_medicine("  "),)))

    response = upload_photo(api_client, consultation_id)

    assert response.status_code == 422, response.text
    assert stored_checks(session_factory) == []
    assert object_store.objects == {}


def test_provider_failure_returns_retryable_502_and_persists_nothing(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
    object_store: FakeObjectStore,
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(session_factory, consultation_id)
    photo_adapter.queue(PrescriptionPhotoProviderUnavailable())

    response = upload_photo(api_client, consultation_id)

    assert response.status_code == 502, response.text
    error = response.json()["error"]
    assert error["code"] == "bad_gateway"
    assert error["retryable"] is True
    assert SECRET_MEDICINE not in response.text
    assert stored_checks(session_factory) == []
    assert object_store.objects == {}


def test_oversized_photo_is_rejected_before_any_provider_call(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
    object_store: FakeObjectStore,
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(session_factory, consultation_id)
    oversized = b"\xff\xd8\xff\xe0" + b"x" * (10 * 1024 * 1024)

    response = upload_photo(api_client, consultation_id, data=oversized)

    assert response.status_code == 413, response.text
    assert photo_adapter.requests == []
    assert stored_checks(session_factory) == []
    assert object_store.objects == {}


def test_unsupported_image_type_is_rejected(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(session_factory, consultation_id)

    response = upload_photo(
        api_client, consultation_id, data=GIF_BYTES, filename="pack.gif", content_type="image/gif"
    )

    assert response.status_code == 415, response.text
    assert photo_adapter.requests == []
    assert stored_checks(session_factory) == []


def test_missing_photo_field_is_a_validation_error(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(session_factory, consultation_id)

    response = api_client.post(
        f"/consultations/{consultation_id}/medicine-checks/photo",
        headers=session_headers(),
        files={"document": ("pack.jpg", JPEG_BYTES, "image/jpeg")},
    )

    assert response.status_code == 422, response.text
    assert stored_checks(session_factory) == []


def test_photo_without_ready_visit_summary_conflicts(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
    object_store: FakeObjectStore,
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)

    response = upload_photo(api_client, consultation_id)

    assert response.status_code == 409, response.text
    assert photo_adapter.requests == []
    assert stored_checks(session_factory) == []
    assert object_store.objects == {}


def test_photo_without_dual_consent_is_forbidden(
    api_client: TestClient, session_factory: sessionmaker
) -> None:
    consultation_id, _token = start_consultation(api_client)
    seed_ready_summary(session_factory, consultation_id)

    response = upload_photo(api_client, consultation_id)

    assert response.status_code == 403, response.text
    assert stored_checks(session_factory) == []


def test_photo_without_access_is_unauthorized(api_client: TestClient) -> None:
    response = api_client.post(
        "/consultations/unknown-id/medicine-checks/photo",
        files={"photo": ("pack.jpg", JPEG_BYTES, "image/jpeg")},
    )
    assert response.status_code == 401, response.text


def test_extracted_photo_fields_never_enter_logs(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
    caplog: logging.LogCaptureFixture,
) -> None:
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(session_factory, consultation_id)
    photo_adapter.queue(PrescriptionPhotoResult(medicines=(_medicine(SECRET_MEDICINE),)))

    with caplog.at_level(logging.INFO):
        response = upload_photo(api_client, consultation_id)

    assert response.status_code == 201, response.text
    assert SECRET_MEDICINE not in caplog.text
