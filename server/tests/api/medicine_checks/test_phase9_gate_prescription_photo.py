"""Phase 9 gate acceptance tests for prescription photos (FEAT-010, C-024 to C-027).

Gate-only boundaries beyond the #122 unit/API suite: NFR-007 latency and parallelism under
5 concurrent photo checks against a delayed fake vision provider over a file-backed WAL
SQLite pool; one chained journey (blurry and handwritten rejection persisting nothing,
provider-failure retry, another-patient confirmation blocked with nothing stored, then
confirmation and manual entry listed together, extracted fields absent from logs per
NFR-020); multiple medicines in one photo confirmed independently including the
photo-medicine choice on a mismatch and a brand name matched through the reference; an
outside-reference medicine confirmed as unverified with its printed dose verbatim and no
added dose explanation; and the NFR-037 boundary where the retention job deletes the
photo object at expiresAt while the extracted fields and manual entries remain. The fake
provider never calls a live service; NFR-031 field accuracy stays the Product-owned
reviewer rating (30 photos, two reviewers), recorded rather than measured here.
"""

from __future__ import annotations

import logging
import statistics
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from medicine_check_helpers import (
    JPEG_BYTES,
    NOW,
    PARACETAMOL_PHOTO,
    PNG_BYTES,
    SECRET_MEDICINE,
    FakeObjectStore,
    FakePrescriptionPhotoAdapter,
    confirm_check,
    consented_consultation,
    create_manual,
    seed_medicine_reference,
    seed_ready_summary,
    session_headers,
    stored_checks,
    upload_photo,
)
from pydantic import SecretStr
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.adapters.object_store import Bucket
from app.adapters.prescription_photo import (
    PrescriptionPhotoProviderUnavailable,
    PrescriptionPhotoResult,
    ReadMedicineFields,
)
from app.core.auth import get_db_session
from app.core.config import Settings
from app.db.base import Base
from app.jobs.clock import FixedClock
from app.jobs.retention import RetentionJob
from app.main import create_app

_MEDICINE_CHECK_KEYS = {
    "id",
    "consultationId",
    "belongsToConsultation",
    "photoObjectKey",
    "medicineName",
    "strength",
    "printedDose",
    "confidence",
    "status",
    "medicineReferenceId",
    "uploadedAt",
    "expiresAt",
    "confirmedAt",
}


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


def _list_checks(client: TestClient, consultation_id: str, *, session_key: str | None = None):
    headers = session_headers(session_key) if session_key else session_headers()
    return client.get(f"/consultations/{consultation_id}/medicine-checks", headers=headers)


@dataclass
class _DelayedPrescriptionPhoto:
    """Thread-safe fake vision provider whose fixed delay makes serialization observable."""

    delay_seconds: float = 0.35
    calls: list[str] = field(default_factory=list)
    max_inflight: int = 0
    _inflight: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def read_photo(
        self,
        photo: bytes,
        *,
        mime_type: str,
        idempotency_key: str,
    ) -> PrescriptionPhotoResult:
        with self._lock:
            self._inflight += 1
            self.max_inflight = max(self.max_inflight, self._inflight)
            self.calls.append(idempotency_key)
        try:
            time.sleep(self.delay_seconds)
            return PrescriptionPhotoResult(medicines=(PARACETAMOL_PHOTO,))
        finally:
            with self._lock:
                self._inflight -= 1


@contextmanager
def _concurrent_app(
    tmp_path: Path, fake: _DelayedPrescriptionPhoto
) -> Iterator[tuple[FastAPI, sessionmaker[Session], FakeObjectStore]]:
    """App over a file-backed WAL SQLite pool (the shared StaticPool cannot model concurrency)."""
    engine = create_engine(
        f"sqlite:///{tmp_path / 'gate-photo.db'}",
        connect_args={"check_same_thread": False, "timeout": 30.0},
    )

    @event.listens_for(engine, "connect")
    def _prepare(dbapi_connection: object, _record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    factory: sessionmaker[Session] = sessionmaker(
        bind=engine, expire_on_commit=False, autoflush=False
    )
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=SecretStr("postgresql+psycopg://unused"),
        session_key_pepper=SecretStr("test-session-key-pepper"),
        consultation_link_signing_key=SecretStr("test-consultation-link-signing-key"),
    )
    app: FastAPI = create_app(settings)
    app.state.clock = FixedClock(NOW)
    app.state.prescription_photo_adapter = fake
    object_store = FakeObjectStore()
    app.state.object_store = object_store

    def override_db_session() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_db_session
    try:
        yield app, factory, object_store
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_gate_five_concurrent_photos_meet_nfr007(tmp_path: Path) -> None:
    """NFR-007: 5 concurrent photo checks meet the 3 s / 8 s tiers and run in parallel."""
    fake = _DelayedPrescriptionPhoto()
    with _concurrent_app(tmp_path, fake) as (app, factory, object_store):
        seeded: list[tuple[str, str]] = []
        with TestClient(app) as seed_client:
            for index in range(5):
                session_key = f"gate-photo-session-{index}"
                consultation_id = consented_consultation(
                    seed_client, factory, session_key=session_key
                )
                seed_ready_summary(factory, consultation_id)
                seeded.append((consultation_id, session_key))

        def fetch_one(item: tuple[str, str]) -> tuple[float, object]:
            consultation_id, session_key = item
            started = time.perf_counter()
            with TestClient(app) as client:
                response = upload_photo(
                    client, consultation_id, session_key=session_key
                )
            return time.perf_counter() - started, response

        wall_started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(fetch_one, seeded))
        wall_seconds = time.perf_counter() - wall_started

        durations = sorted(duration for duration, _response in results)
        median_seconds = statistics.median(durations)
        print(
            "NFR-007 gate: durations="
            + ",".join(f"{v:.3f}" for v in durations)
            + f" median={median_seconds:.3f}s max={durations[-1]:.3f}s"
            + f" wall={wall_seconds:.3f}s max_inflight={fake.max_inflight}"
            + f" calls={len(fake.calls)}"
        )
        assert len(fake.calls) == 5
        assert len(set(fake.calls)) == 5
        # NFR-007 tiers are 3 s / 8 s / 12 s for upload-to-fields-visible; the median
        # must sit in the first tier and the slowest of the five in the second.
        assert median_seconds <= 3.0, durations
        assert durations[-1] <= 8.0, durations
        # Parallelism: five 0.35 s reads serialized would take at least 1.75 s of
        # provider time alone; overlapping reads finish well inside that bound.
        assert fake.max_inflight >= 4
        assert wall_seconds < 1.5, wall_seconds

        for (consultation_id, _session_key), (_duration, response) in zip(
            seeded, results, strict=True
        ):
            assert response.status_code == 201, response.text  # type: ignore[attr-defined]
            check = response.json()["checks"][0]  # type: ignore[attr-defined]
            assert check["consultationId"] == consultation_id
            assert check["medicineName"] == "Paracetamol"
            assert check["strength"] == "500 mg"
            assert check["printedDose"] == "One tablet twice daily"
            assert check["status"] == "pending"
            assert check["belongsToConsultation"] is False
            assert check["medicineReferenceId"] == "med-paracetamol"
            assert check["expiresAt"] is not None
        assert len(object_store.objects) == 5


def test_gate_unreadable_retry_blocked_confirm_then_manual_journey(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
    object_store: FakeObjectStore,
    clock: FixedClock,
    caplog: logging.LogCaptureFixture,
) -> None:
    """FEAT-010 chained journey: nothing persists until a clear photo is confirmed (NFR-020)."""
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(session_factory, consultation_id)

    with caplog.at_level(logging.INFO):
        # Blurry photo: validation response, no MedicineCheck, no stored photo.
        photo_adapter.queue(PrescriptionPhotoResult(medicines=()))
        blurry = upload_photo(api_client, consultation_id)
        assert blurry.status_code == 422, blurry.text
        assert blurry.json()["error"]["code"] == "validation_error"
        assert stored_checks(session_factory) == []
        assert object_store.objects == {}

        # Handwritten prescription: same rejection boundary, still nothing persisted.
        photo_adapter.queue(PrescriptionPhotoResult(medicines=()))
        handwritten = upload_photo(
            api_client, consultation_id, data=PNG_BYTES, content_type="image/png"
        )
        assert handwritten.status_code == 422, handwritten.text
        assert stored_checks(session_factory) == []
        assert object_store.objects == {}

        # Provider failure: retryable 502, and the retry of the same photo succeeds.
        photo_adapter.queue(PrescriptionPhotoProviderUnavailable())
        failed = upload_photo(api_client, consultation_id)
        assert failed.status_code == 502, failed.text
        assert failed.json()["error"]["retryable"] is True
        assert stored_checks(session_factory) == []
        assert object_store.objects == {}

        photo_adapter.queue(
            PrescriptionPhotoResult(
                medicines=(_medicine("Paracetamol", dose=SECRET_MEDICINE),)
            )
        )
        clear = upload_photo(api_client, consultation_id)
        assert clear.status_code == 201, clear.text
        check_id = str(clear.json()["checks"][0]["id"])
        assert clear.json()["checks"][0]["printedDose"] == SECRET_MEDICINE

        # Another patient's medicine: confirmation without belonging is blocked and
        # the edited details are not stored; the pending row stays byte-identical.
        blocked = confirm_check(
            api_client,
            consultation_id,
            check_id,
            strength="999 mg",
            printed_dose="Half tablet daily",
            belongs=False,
        )
        assert blocked.status_code == 422, blocked.text
        stored = stored_checks(session_factory)
        assert len(stored) == 1
        assert stored[0].status == "pending"
        assert stored[0].belongs_to_consultation is False
        assert stored[0].strength == "500 mg"
        assert stored[0].printed_dose == SECRET_MEDICINE
        assert stored[0].confirmed_at is None

        # Belonging confirmed with corrected fields: confirmed through the reference,
        # photo provenance (confidence, expiry) retained.
        confirmed = confirm_check(
            api_client, consultation_id, check_id, printed_dose="One tablet twice daily"
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["status"] == "confirmed"
        assert confirmed.json()["medicineReferenceId"] == "med-paracetamol"
        assert confirmed.json()["confidence"] == 0.9
        assert confirmed.json()["expiresAt"] is not None

        # Manual entry path for the same consultation, outside the reference set.
        # Advance the fixed clock so uploadedAt ordering between the two checks is
        # deterministic (both would otherwise carry the same instant).
        clock.advance_to(NOW + timedelta(hours=1))
        manual = create_manual(api_client, consultation_id, medicine_name="Zorblaxin")
        assert manual.status_code == 201, manual.text
        assert manual.json()["status"] == "unverified"
        assert manual.json()["expiresAt"] is None

    # NFR-020: neither the extracted marker nor the manual medicine enters the logs.
    assert SECRET_MEDICINE not in caplog.text
    assert "Zorblaxin" not in caplog.text

    listing = _list_checks(api_client, consultation_id)
    assert listing.status_code == 200, listing.text
    checks = listing.json()["checks"]
    assert [c["id"] for c in checks] == [check_id, manual.json()["id"]]
    assert [c["medicineName"] for c in checks] == ["Paracetamol", "Zorblaxin"]
    assert [c["status"] for c in checks] == ["confirmed", "unverified"]
    assert SECRET_MEDICINE not in listing.text
    stored_key = stored_checks(session_factory)[0].photo_object_key
    assert stored_key is not None
    assert stored_key not in listing.text


def test_gate_multiple_medicines_confirmed_independently_with_photo_choice(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
) -> None:
    """FEAT-010: each medicine is confirmed separately; mismatch resolves via photo choice."""
    seed_medicine_reference(
        session_factory,
        reference_id="med-ibuprofen",
        generic_name="Ibuprofen",
        brand_names=["Brufen"],
        strength="400 mg",
    )
    consultation_id = consented_consultation(api_client, session_factory)
    # The visit named only Paracetamol; Panadol is its brand in the reference set.
    seed_ready_summary(session_factory, consultation_id)
    photo_adapter.queue(
        PrescriptionPhotoResult(
            medicines=(
                _medicine("Paracetamol"),
                _medicine(
                    "Ibuprofen", strength="400 mg", dose="One tablet when needed"
                ),
                _medicine("Panadol"),
            )
        )
    )

    response = upload_photo(api_client, consultation_id)
    assert response.status_code == 201, response.text
    checks = response.json()["checks"]
    assert [c["medicineName"] for c in checks] == ["Paracetamol", "Ibuprofen", "Panadol"]
    assert [c["status"] for c in checks] == ["pending", "mismatch", "pending"]
    assert [c["medicineReferenceId"] for c in checks] == [
        "med-paracetamol",
        "med-ibuprofen",
        "med-paracetamol",
    ]
    paracetamol_id, ibuprofen_id, panadol_id = (str(c["id"]) for c in checks)

    # Confirming the first medicine leaves the other two untouched.
    first = confirm_check(api_client, consultation_id, paracetamol_id)
    assert first.status_code == 200, first.text
    after_first = _list_checks(api_client, consultation_id).json()["checks"]
    assert [c["status"] for c in after_first] == ["confirmed", "mismatch", "pending"]
    assert after_first[1]["confirmedAt"] is None
    assert after_first[2]["confirmedAt"] is None

    # Mismatch resolved by choosing the photo medicine as the prescribed one.
    chosen = confirm_check(
        api_client,
        consultation_id,
        ibuprofen_id,
        medicine_name="Ibuprofen",
        strength="400 mg",
        printed_dose="One tablet when needed",
    )
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()["status"] == "confirmed"
    assert chosen.json()["medicineReferenceId"] == "med-ibuprofen"
    assert chosen.json()["medicineName"] == "Ibuprofen"

    # The brand entry keeps its printed name yet confirms through the generic match.
    brand = confirm_check(
        api_client, consultation_id, panadol_id, medicine_name="Panadol"
    )
    assert brand.status_code == 200, brand.text
    assert brand.json()["status"] == "confirmed"
    assert brand.json()["medicineName"] == "Panadol"
    assert brand.json()["medicineReferenceId"] == "med-paracetamol"

    final = _list_checks(api_client, consultation_id).json()["checks"]
    assert [c["id"] for c in final] == [paracetamol_id, ibuprofen_id, panadol_id]
    assert [c["status"] for c in final] == ["confirmed", "confirmed", "confirmed"]
    assert len(stored_checks(session_factory)) == 3


def test_gate_unverified_confirm_adds_no_dose_explanation(
    api_client: TestClient,
    session_factory: sessionmaker,
    photo_adapter: FakePrescriptionPhotoAdapter,
) -> None:
    """FEAT-010 outside-reference outcome: unverified, printed dose verbatim, no extra field."""
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(
        session_factory,
        consultation_id,
        items=[{"text": "Zorblaxin 10 mg daily", "genericName": "Zorblaxin"}],
    )
    photo_adapter.queue(
        PrescriptionPhotoResult(
            medicines=(
                _medicine(
                    "Zorblaxin",
                    strength="10 mg",
                    dose="One tablet daily as printed",
                    confidence=0.81,
                ),
            )
        )
    )

    uploaded = upload_photo(api_client, consultation_id)
    assert uploaded.status_code == 201, uploaded.text
    check = uploaded.json()["checks"][0]
    assert check["status"] == "unverified"
    assert check["medicineReferenceId"] is None
    assert set(check) == _MEDICINE_CHECK_KEYS

    confirmed = confirm_check(
        api_client,
        consultation_id,
        str(check["id"]),
        medicine_name="Zorblaxin",
        strength="10 mg",
        printed_dose="One tablet daily as printed",
    )
    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert body["status"] == "unverified"
    assert body["medicineReferenceId"] is None
    assert body["belongsToConsultation"] is True
    assert body["confirmedAt"] is not None
    # No dose explanation is added for an outside-reference medicine: the only dose
    # text anywhere is the dose printed on the pack, carried verbatim.
    assert body["printedDose"] == "One tablet daily as printed"
    assert set(body) == _MEDICINE_CHECK_KEYS
    assert "500 mg every 6 hours" not in confirmed.text


def test_gate_photo_purged_at_expiry_fields_retained_manual_kept(
    api_client: TestClient,
    session_factory: sessionmaker,
    object_store: FakeObjectStore,
) -> None:
    """NFR-037 through the real API: the photo object dies at expiresAt, fields remain."""
    consultation_id = consented_consultation(api_client, session_factory)
    seed_ready_summary(session_factory, consultation_id)

    manual = create_manual(api_client, consultation_id, medicine_name="Zorblaxin")
    assert manual.status_code == 201, manual.text

    uploaded = upload_photo(api_client, consultation_id)
    assert uploaded.status_code == 201, uploaded.text
    photo_check = uploaded.json()["checks"][0]
    stored = stored_checks(session_factory)
    photo_row = next(row for row in stored if row.id == photo_check["id"])
    photo_key = photo_row.photo_object_key
    assert photo_key is not None
    assert object_store.objects[(Bucket.PHOTO, photo_key)] == JPEG_BYTES
    assert photo_row.expires_at == NOW + timedelta(hours=24)

    # One hour before expiry the retention job deletes nothing.
    early = RetentionJob(
        session_factory=session_factory,
        object_store=object_store,
        clock=FixedClock(NOW + timedelta(hours=23)),
    ).run("gate-photo-early")
    assert early.photo_objects_deleted == 0
    assert (Bucket.PHOTO, photo_key) in object_store.objects

    # At expiresAt the photo object is purged and its key cleared; the extracted
    # fields stay as consultation content and the manual entry is untouched.
    due = RetentionJob(
        session_factory=session_factory,
        object_store=object_store,
        clock=FixedClock(NOW + timedelta(hours=24)),
    ).run("gate-photo-due")
    assert due.photo_objects_deleted == 1
    assert (Bucket.PHOTO, photo_key) not in object_store.objects
    assert object_store.deleted == [(Bucket.PHOTO, photo_key)]

    after = stored_checks(session_factory)
    photo_after = next(row for row in after if row.id == photo_check["id"])
    assert photo_after.photo_object_key is None
    assert photo_after.medicine_name == "Paracetamol"
    assert photo_after.strength == "500 mg"
    assert photo_after.printed_dose == "One tablet twice daily"
    manual_after = next(row for row in after if row.id == manual.json()["id"])
    assert manual_after.medicine_name == "Zorblaxin"
    assert manual_after.expires_at is None

    listing = _list_checks(api_client, consultation_id)
    assert listing.status_code == 200, listing.text
    listed = {c["id"]: c for c in listing.json()["checks"]}
    assert listed[photo_check["id"]]["photoObjectKey"] is None
    assert listed[photo_check["id"]]["printedDose"] == "One tablet twice daily"
    assert listed[photo_check["id"]]["expiresAt"] == photo_check["expiresAt"]
    assert listed[manual.json()["id"]]["medicineName"] == "Zorblaxin"
