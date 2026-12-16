"""C-012 upload gate, transport, content-rejection, storage, cleanup, and access tests."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from recording_helpers import (
    AUDIO_MARKER,
    EXPIRY_ISO,
    NOW,
    NOW_ISO,
    SECOND_SESSION_KEY,
    SESSION_KEY,
    FakeObjectStore,
    assert_error_envelope,
    bearer_headers,
    grant_dual_consent,
    load_recording,
    load_recording_count,
    make_wav,
    session_headers,
    start_consultation,
    upload_recording,
)
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.object_store import Bucket
from app.jobs.clock import FixedClock
from app.models.consultation import Consultation
from app.models.recording import Recording
from app.services.recordings.service import build_object_key


def test_upload_requires_both_patient_and_clinician_consent(
    api_client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    consultation_id, _ = start_consultation(api_client)

    no_consent = upload_recording(
        api_client, consultation_id, correlation_id="corr-no-consent"
    )
    assert no_consent.status_code == 403
    assert no_consent.headers["X-Correlation-ID"] == "corr-no-consent"
    assert_error_envelope(no_consent.json(), "corr-no-consent", "forbidden")
    assert load_recording_count(session_factory) == 0

    patient = api_client.post(
        f"/consultations/{consultation_id}/consent/patient", headers=session_headers()
    )
    assert patient.status_code == 200
    patient_only = upload_recording(api_client, consultation_id)
    assert patient_only.status_code == 403
    assert load_recording_count(session_factory) == 0

    other_id, _ = start_consultation(api_client)
    assert (
        api_client.post(
            f"/consultations/{other_id}/consent/patient", headers=session_headers()
        ).status_code
        == 200
    )
    declined = api_client.post(
        f"/consultations/{other_id}/consent/clinician",
        headers=session_headers(),
        json={"approved": False, "method": "screen"},
    )
    assert declined.status_code == 200
    declined_upload = upload_recording(api_client, other_id)
    assert declined_upload.status_code == 403
    assert load_recording_count(session_factory) == 0


@pytest.mark.parametrize("status", ["processing", "ready", "failed"])
def test_upload_rejected_for_non_recordable_state(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    status: str,
) -> None:
    consultation_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = status
        session.commit()

    response = upload_recording(api_client, consultation_id, correlation_id="corr-state")

    assert response.status_code == 409
    assert_error_envelope(response.json(), "corr-state", "conflict")
    assert load_recording_count(session_factory) == 0
    assert object_store.objects == {}


def test_upload_allows_second_only_for_recording_state_and_rejects_duplicate(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
) -> None:
    consultation_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = "recording"
        session.commit()

    first = upload_recording(api_client, consultation_id)
    assert first.status_code == 201
    assert first.json()["recording"]["status"] == "accepted"
    second = upload_recording(api_client, consultation_id)

    assert second.status_code == 409
    assert_error_envelope(
        second.json(), second.headers["X-Correlation-ID"], "conflict"
    )
    assert load_recording_count(session_factory) == 1
    assert len(object_store.puts) == 1


def test_upload_accepts_bearer_link_and_exact_response_shape(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
) -> None:
    consultation_id, token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    audio = make_wav(seconds=3.5, append_marker=True)

    response = upload_recording(
        api_client,
        consultation_id,
        data=audio,
        duration_seconds=42,
        mime_type="audio/wav",
        headers=bearer_headers(token),
        correlation_id="corr-accepted",
    )

    assert response.status_code == 201, response.text
    assert response.headers["X-Correlation-ID"] == "corr-accepted"
    body = response.json()
    assert set(body) == {"recording"}
    recording = body["recording"]
    assert set(recording) == {
        "id",
        "status",
        "durationSeconds",
        "mimeType",
        "sizeBytes",
        "rejectionReason",
        "uploadedAt",
        "expiresAt",
    }
    assert recording["id"]
    assert recording["status"] == "accepted"
    assert recording["durationSeconds"] == 42
    assert recording["mimeType"] == "audio/wav"
    assert recording["sizeBytes"] == len(audio)
    assert recording["rejectionReason"] is None
    assert recording["uploadedAt"] == NOW_ISO
    assert recording["expiresAt"] == EXPIRY_ISO

    stored = load_recording(session_factory, consultation_id)
    assert stored is not None
    assert stored.id == recording["id"]
    assert stored.object_key == build_object_key(consultation_id, stored.id)
    assert stored.status == "accepted"
    assert stored.duration_seconds == 42
    assert stored.size_bytes == len(audio)
    assert stored.uploaded_at == NOW
    assert stored.expires_at == NOW + timedelta(hours=24)

    assert len(object_store.puts) == 1
    bucket, key, content_type = object_store.puts[0]
    assert bucket == Bucket.AUDIO
    assert key == stored.object_key
    assert content_type == "audio/wav"
    assert object_store.objects[(Bucket.AUDIO, key)] == audio

    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "processing"
        assert consultation.updated_at == NOW


def test_upload_rejects_oversized_file_with_413_before_recording(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
) -> None:
    consultation_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    oversized = b"\x1a\x45\xdf\xa3" + b"\x01" * 26214400

    response = upload_recording(
        api_client,
        consultation_id,
        data=oversized,
        mime_type="audio/webm",
        correlation_id="corr-413",
    )

    assert response.status_code == 413
    assert_error_envelope(response.json(), "corr-413", "payload_too_large")
    assert load_recording_count(session_factory) == 0
    assert object_store.objects == {}
    assert object_store.puts == []


def test_upload_rejects_unsupported_mime_type_with_415_before_recording(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
) -> None:
    consultation_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)

    response = upload_recording(
        api_client,
        consultation_id,
        mime_type="audio/ogg",
        correlation_id="corr-415",
    )

    assert response.status_code == 415
    assert_error_envelope(response.json(), "corr-415", "unsupported_media_type")
    assert "audio/ogg" not in response.text
    assert load_recording_count(session_factory) == 0
    assert object_store.objects == {}


def test_upload_rejects_malformed_or_missing_fields_with_422(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
) -> None:
    consultation_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    url = f"/consultations/{consultation_id}/recording"
    headers = {**session_headers(), "X-Correlation-ID": "corr-422"}
    wav = make_wav()

    responses = [
        api_client.post(url, headers=headers, json={"durationSeconds": 2}),
        api_client.post(
            url,
            headers=headers,
            data={"durationSeconds": "2", "mimeType": "audio/wav"},
            files={"file": ("a.wav", wav, "audio/wav"), "extra": (None, "value")},
        ),
        api_client.post(
            url,
            headers=headers,
            data={"mimeType": "audio/wav"},
            files={"file": ("a.wav", wav, "audio/wav")},
        ),
        api_client.post(
            url,
            headers=headers,
            data={"durationSeconds": "2"},
            files={"file": ("a.wav", wav, "audio/wav")},
        ),
        api_client.post(
            url,
            headers=headers,
            data={"durationSeconds": "two", "mimeType": "audio/wav"},
            files={"file": ("a.wav", wav, "audio/wav")},
        ),
        api_client.post(
            url,
            headers=headers,
            data={"durationSeconds": "-1", "mimeType": "audio/wav"},
            files={"file": ("a.wav", wav, "audio/wav")},
        ),
        api_client.post(
            url,
            headers={**headers, "Content-Type": "multipart/form-data; boundary=B"},
            content=b"--B\r\nmalformed part\r\n--B--\r\n",
        ),
    ]

    for response in responses:
        assert response.status_code == 422, response.text
        assert_error_envelope(response.json(), "corr-422", "validation_error")
    assert load_recording_count(session_factory) == 0
    assert object_store.objects == {}
    assert object_store.puts == []


@pytest.mark.parametrize(
    ("case", "duration_seconds", "audio", "mime_type", "expected_reason", "expected_duration"),
    [
        ("too_long_field", 601, make_wav(), "audio/wav", "too_long", 600),
        (
            "too_long_actual",
            10,
            make_wav(seconds=601, sample_rate=1),
            "audio/wav",
            "too_long",
            600,
        ),
        ("unsupported_mismatch", 2, make_wav(), "audio/webm", "unsupported_format", 2),
        ("unsupported_garbage", 2, b"not-an-audio-container", "audio/wav", "unsupported_format", 2),
        ("no_speech_silence", 2, make_wav(amplitude=0), "audio/wav", "no_speech", 2),
        (
            "no_speech_compressed_silence",
            2,
            b"\x1a\x45\xdf\xa3" + b"\x00" * 64,
            "audio/webm",
            "no_speech",
            2,
        ),
    ],
)
def test_content_validation_rejections_return_201_rejected_without_storing_bytes(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    case: str,
    duration_seconds: int,
    audio: bytes,
    mime_type: str,
    expected_reason: str,
    expected_duration: int,
) -> None:
    consultation_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)

    response = upload_recording(
        api_client,
        consultation_id,
        data=audio,
        duration_seconds=duration_seconds,
        mime_type=mime_type,
    )

    assert response.status_code == 201, (case, response.text)
    recording = response.json()["recording"]
    assert recording["status"] == "rejected"
    assert recording["rejectionReason"] == expected_reason
    assert recording["durationSeconds"] == expected_duration
    assert recording["mimeType"] == mime_type
    assert recording["sizeBytes"] == len(audio)
    assert recording["uploadedAt"] == NOW_ISO
    assert recording["expiresAt"] == NOW_ISO
    assert "objectKey" not in recording

    stored = load_recording(session_factory, consultation_id)
    assert stored is not None
    assert stored.status == "rejected"
    assert stored.rejection_reason == expected_reason
    assert stored.duration_seconds == expected_duration
    assert stored.object_key.startswith(f"audio/{consultation_id}/")
    assert object_store.puts == []
    assert object_store.objects == {}

    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "recording"


def test_rejected_recording_is_replaced_by_a_second_upload(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    consultation_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    first = upload_recording(
        api_client, consultation_id, data=make_wav(amplitude=0)
    )
    assert first.status_code == 201
    assert first.json()["recording"]["status"] == "rejected"

    second = upload_recording(api_client, consultation_id)

    assert second.status_code == 201
    assert second.json()["recording"]["status"] == "accepted"
    assert second.json()["recording"]["id"] != first.json()["recording"]["id"]
    assert load_recording_count(session_factory) == 1
    stored = load_recording(session_factory, consultation_id)
    assert stored is not None
    assert stored.id == second.json()["recording"]["id"]
    assert stored.status == "accepted"


def test_upload_cleans_up_stored_object_when_commit_fails(
    application: FastAPI,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TestClient(application, raise_server_exceptions=False) as client:
        consultation_id, _ = start_consultation(client)
        grant_dual_consent(client, consultation_id)

        def fail_commit(self: Session) -> None:
            self.flush()
            raise RuntimeError("simulated commit failure")

        monkeypatch.setattr(Session, "commit", fail_commit)
        response = upload_recording(client, consultation_id)

    assert response.status_code == 500
    assert object_store.deleted and object_store.deleted[0][0] == Bucket.AUDIO
    assert object_store.deleted[0][1].startswith(f"audio/{consultation_id}/")
    assert object_store.objects == {}
    monkeypatch.undo()
    assert load_recording_count(session_factory) == 0


def test_upload_object_store_failure_creates_no_recording(
    application: FastAPI,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
) -> None:
    with TestClient(application, raise_server_exceptions=False) as client:
        consultation_id, _ = start_consultation(client)
        grant_dual_consent(client, consultation_id)
        object_store.fail_on_put = "AccessDenied"

        response = upload_recording(client, consultation_id, correlation_id="corr-store-fail")

    assert response.status_code == 500
    assert_error_envelope(response.json(), "corr-store-fail", "internal_error")
    assert "AccessDenied" not in response.text
    assert load_recording_count(session_factory) == 0
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "consent_pending"


@pytest.mark.parametrize(
    ("headers", "expected_status", "expected_code"),
    [
        ({}, 401, "unauthorized"),
        ({"X-Session-Key": ""}, 401, "unauthorized"),
        ({"Authorization": "Bearer invalid"}, 401, "unauthorized"),
        ({"X-Session-Key": SECOND_SESSION_KEY}, 401, "unauthorized"),
    ],
)
def test_upload_access_control_rejects_missing_or_cross_session_credentials(
    api_client: TestClient,
    headers: dict[str, str],
    expected_status: int,
    expected_code: str,
) -> None:
    consultation_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)

    response = upload_recording(
        api_client,
        consultation_id,
        headers=headers,
        correlation_id="corr-upload-auth",
    )

    assert response.status_code == expected_status
    assert_error_envelope(response.json(), "corr-upload-auth", expected_code)


def test_upload_access_control_rejects_unknown_and_expired_consultation(
    api_client: TestClient, clock: FixedClock
) -> None:
    unknown = upload_recording(api_client, "missing-consultation")
    assert unknown.status_code == 404

    consultation_id, _ = start_consultation(api_client)
    clock.advance_to(NOW + timedelta(days=14))
    expired = upload_recording(api_client, consultation_id)
    assert expired.status_code == 410
    assert_error_envelope(
        expired.json(), expired.headers["X-Correlation-ID"], "gone"
    )


def test_upload_after_consent_revocation_returns_410_and_cleans_objects(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
) -> None:
    consultation_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    first = upload_recording(api_client, consultation_id)
    assert first.status_code == 201
    stored = load_recording(session_factory, consultation_id)
    assert stored is not None
    assert (Bucket.AUDIO, stored.object_key) in object_store.objects

    revoked = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke", headers=session_headers()
    )
    assert revoked.status_code == 200
    assert object_store.objects == {}
    assert (Bucket.AUDIO, stored.object_key) in object_store.deleted

    after_revoke = upload_recording(api_client, consultation_id)
    assert after_revoke.status_code == 410
    with session_factory() as session:
        assert session.scalar(select(Recording)) is not None
        assert session.scalar(select(Recording)).status == "deleted"


def test_upload_log_hygiene_never_logs_audio_bytes_keys_or_tokens(
    application: FastAPI,
    session_factory: sessionmaker[Session],
) -> None:
    import json
    from io import StringIO

    from app.core.logging import configure_logging

    buffer = StringIO()
    configure_logging("INFO", stream=buffer)
    try:
        with TestClient(application) as client:
            consultation_id, token = start_consultation(client)
            grant_dual_consent(client, consultation_id)
            upload = upload_recording(
                client,
                consultation_id,
                data=make_wav(seconds=2.0, append_marker=True),
                correlation_id="corr-rec-log",
                filename="PATIENT_AUDIO_SECRET_MARKER.wav",
            )
            assert upload.status_code == 201
            status = client.get(
                f"/consultations/{consultation_id}/recording/status",
                headers={
                    **session_headers(),
                    "X-Correlation-ID": "corr-rec-status-log",
                },
            )
            assert status.status_code == 200
    finally:
        configure_logging("INFO")

    stored = load_recording(session_factory, consultation_id)
    assert stored is not None
    output = buffer.getvalue()
    for secret in (
        AUDIO_MARKER.decode("ascii"),
        SESSION_KEY,
        token,
        stored.object_key,
        "Bearer",
    ):
        assert secret not in output
    events = [json.loads(line) for line in output.splitlines() if line.strip()]
    upload_events = [
        event for event in events if event["event"] == "recording_upload_completed"
    ]
    assert len(upload_events) == 1
    assert upload_events[0]["correlation_id"] == "corr-rec-log"
    assert upload_events[0]["recording_status"] == "accepted"
    request_events = [event for event in events if event["event"] == "http_request"]
    assert {event["correlation_id"] for event in request_events} >= {
        "corr-rec-log",
        "corr-rec-status-log",
    }
