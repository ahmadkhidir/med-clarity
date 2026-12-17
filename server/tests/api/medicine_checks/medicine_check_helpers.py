"""Deterministic helpers and fakes for medicine-check API tests (C-024 to C-027, FEAT-010)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.prescription_photo import (
    PrescriptionPhotoResult,
    ReadMedicineFields,
)
from app.models.consultation import Consultation
from app.models.medicine import MedicineCheck, MedicineReference
from app.models.summary import SummaryItem, VisitSummary

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
SESSION_KEY = "medicine-check-test-session-key-001"
SECRET_MEDICINE = "SECRET_PHOTO_MEDICINE_MARKER"
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"jpeg-photo-payload"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"png-photo-payload"
WEBP_BYTES = b"RIFF\x24\x00\x00\x00WEBP" + b"webp-photo-payload"
GIF_BYTES = b"GIF89a" + b"gif-photo-payload"

PARACETAMOL_PHOTO = ReadMedicineFields(
    medicine_name="Paracetamol",
    strength="500 mg",
    printed_dose="One tablet twice daily",
    confidence=0.92,
)


class FakeObjectStore:
    """In-memory object-store double recording puts and deletes."""

    def __init__(self) -> None:
        self.objects: dict[tuple[object, str], bytes] = {}
        self.puts: list[tuple[object, str, str]] = []
        self.deleted: list[tuple[object, str]] = []

    def put_bytes(self, bucket: object, key: str, data: bytes, content_type: str) -> None:
        self.objects[(bucket, key)] = data
        self.puts.append((bucket, key, content_type))

    def get_bytes(self, bucket: object, key: str) -> bytes:
        return self.objects[(bucket, key)]

    def delete(self, bucket: object, key: str) -> None:
        self.deleted.append((bucket, key))
        self.objects.pop((bucket, key), None)


@dataclass
class FakePrescriptionPhotoAdapter:
    """Scripted photo-reading double; queued exceptions are raised in order."""

    results: list[object] = field(default_factory=list)
    requests: list[tuple[bytes, str]] = field(default_factory=list)

    def queue(self, result: object) -> None:
        self.results.append(result)

    def read_photo(
        self,
        photo: bytes,
        *,
        mime_type: str,
        idempotency_key: str,
    ) -> PrescriptionPhotoResult:
        self.requests.append((photo, mime_type))
        if self.results:
            result = self.results.pop(0)
            if isinstance(result, BaseException):
                raise result
            assert isinstance(result, PrescriptionPhotoResult)
            return result
        return PrescriptionPhotoResult(medicines=(PARACETAMOL_PHOTO,))


def session_headers(session_key: str = SESSION_KEY) -> dict[str, str]:
    return {"X-Session-Key": session_key}


def start_consultation(
    client: TestClient,
    *,
    session_key: str = SESSION_KEY,
) -> tuple[str, str]:
    response = client.post("/consultations/start", headers=session_headers(session_key))
    assert response.status_code == 201, response.text
    body = response.json()
    return str(body["consultation"]["id"]), str(body["accessToken"])


def grant_dual_consent(
    client: TestClient,
    consultation_id: str,
    *,
    session_key: str = SESSION_KEY,
) -> None:
    headers = session_headers(session_key)
    patient = client.post(
        f"/consultations/{consultation_id}/consent/patient", headers=headers
    )
    assert patient.status_code == 200, patient.text
    clinician = client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=headers,
        json={"approved": True, "method": "screen"},
    )
    assert clinician.status_code == 200, clinician.text


def seed_medicine_reference(
    session_factory: sessionmaker[Session],
    *,
    reference_id: str,
    generic_name: str,
    brand_names: list[str],
    strength: str = "500 mg",
) -> None:
    with session_factory() as session:
        if session.get(MedicineReference, reference_id) is not None:
            return
        session.add(
            MedicineReference(
                id=reference_id,
                generic_name=generic_name,
                brand_names=brand_names,
                strength=strength,
                form="tablet",
                uses="Pain and fever",
                warnings=["Follow the label"],
                dose="500 mg every 6 hours",
                source="NEML 2020",
                source_version="2020",
                updated_at=NOW,
            )
        )
        session.commit()


def seed_paracetamol_reference(session_factory: sessionmaker[Session]) -> None:
    seed_medicine_reference(
        session_factory,
        reference_id="med-paracetamol",
        generic_name="Paracetamol",
        brand_names=["Panadol"],
    )


def seed_ready_summary(
    session_factory: sessionmaker[Session],
    consultation_id: str,
    *,
    items: list[dict[str, object]] | None = None,
    status: str = "ready",
) -> str:
    """Seed a visit summary; default item names Paracetamol in the medicines section."""
    item_specs = items or [
        {
            "section": "medicines",
            "text": "Paracetamol 500 mg twice daily",
            "genericName": "Paracetamol",
        }
    ]
    summary_id = f"sum-{consultation_id}"
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        session.add(
            VisitSummary(
                id=summary_id,
                consultation_id=consultation_id,
                status=status,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.flush()
        for index, spec in enumerate(item_specs):
            session.add(
                SummaryItem(
                    id=f"item-{consultation_id}-{index}",
                    summary_id=summary_id,
                    section=str(spec.get("section", "medicines")),
                    text=str(spec["text"]),
                    position=int(spec.get("position", index)),
                    flags=[],
                    generic_name=spec.get("genericName"),
                    created_at=NOW,
                )
            )
        session.commit()
    return summary_id


def stored_checks(session_factory: sessionmaker[Session]) -> list[MedicineCheck]:
    with session_factory() as session:
        session.expunge_all()
        from sqlalchemy import select

        return list(
            session.scalars(
                select(MedicineCheck).order_by(
                    MedicineCheck.uploaded_at.asc(), MedicineCheck.id.asc()
                )
            )
        )


def upload_photo(
    client: TestClient,
    consultation_id: str,
    *,
    data: bytes = JPEG_BYTES,
    filename: str = "pack.jpg",
    content_type: str = "image/jpeg",
    session_key: str = SESSION_KEY,
):
    return client.post(
        f"/consultations/{consultation_id}/medicine-checks/photo",
        headers=session_headers(session_key),
        files={"photo": (filename, data, content_type)},
    )


def create_manual(
    client: TestClient,
    consultation_id: str,
    *,
    medicine_name: str = "Paracetamol",
    strength: str = "500 mg",
    printed_dose: str = "One tablet twice daily",
    belongs: bool = True,
    session_key: str = SESSION_KEY,
):
    return client.post(
        f"/consultations/{consultation_id}/medicine-checks/manual",
        headers=session_headers(session_key),
        json={
            "medicineName": medicine_name,
            "strength": strength,
            "printedDose": printed_dose,
            "belongsToConsultation": belongs,
        },
    )


def confirm_check(
    client: TestClient,
    consultation_id: str,
    check_id: str,
    *,
    medicine_name: str = "Paracetamol",
    strength: str = "500 mg",
    printed_dose: str = "One tablet twice daily",
    belongs: bool = True,
    session_key: str = SESSION_KEY,
):
    return client.post(
        f"/consultations/{consultation_id}/medicine-checks/{check_id}/confirm",
        headers=session_headers(session_key),
        json={
            "medicineName": medicine_name,
            "strength": strength,
            "printedDose": printed_dose,
            "belongsToConsultation": belongs,
        },
    )


def consented_consultation(
    client: TestClient,
    session_factory: sessionmaker[Session],
    *,
    session_key: str = SESSION_KEY,
) -> str:
    """Start a consultation with dual consent and the Paracetamol reference seeded."""
    seed_paracetamol_reference(session_factory)
    consultation_id, _token = start_consultation(client, session_key=session_key)
    grant_dual_consent(client, consultation_id, session_key=session_key)
    return consultation_id


def future_expiry() -> datetime:
    return NOW + timedelta(hours=24)
