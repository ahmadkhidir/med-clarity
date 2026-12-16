"""C-015 transcript contract, clarity policy, state outcomes, auth, and envelopes."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from transcript_helpers import (
    NOW,
    SECOND_SESSION_KEY,
    TRANSCRIPT_MARKER,
    FakeObjectStore,
    ScriptedSpeechRecognitionAdapter,
    accepted_recording,
    assert_error_envelope,
    bearer_headers,
    grant_dual_consent,
    load_job,
    load_recording,
    load_segments,
    make_wav,
    session_headers,
    start_consultation,
    upload_recording,
)

from app.adapters.speech_recognition import (
    NoUsableSpeech,
    RecognizedSegment,
    SpeechRecognitionResult,
    SpeechRecognitionTimeout,
)
from app.jobs.clock import FixedClock
from app.jobs.transcription import TranscriptionWorker
from app.models.consultation import Consultation
from app.models.recording import Recording
from app.services.transcription import TranscriptService


def _segments_result() -> SpeechRecognitionResult:
    return SpeechRecognitionResult(
        segments=(
            RecognizedSegment(
                speaker="patient",
                start_seconds=4.0,
                end_seconds=5.5,
                text="When should I take it?",
                confidence=0.69,
            ),
            RecognizedSegment(
                speaker="clinician",
                start_seconds=0.0,
                end_seconds=2.5,
                text=TRANSCRIPT_MARKER,
                confidence=0.70,
            ),
            RecognizedSegment(
                speaker="clinician",
                start_seconds=6.0,
                end_seconds=7.0,
                text="Both spoke together",
                confidence=0.95,
                overlap=True,
            ),
            RecognizedSegment(
                speaker="patient",
                start_seconds=8.0,
                end_seconds=8.5,
                text="",
                confidence=0.90,
            ),
        )
    )


def test_get_transcript_returns_ordered_normalized_segments_and_hides_internal_fields(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    worker: TranscriptionWorker,
    speech_adapter: ScriptedSpeechRecognitionAdapter,
) -> None:
    consultation_id, token = accepted_recording(api_client)
    recording = load_recording(session_factory, consultation_id)
    assert recording is not None
    job = load_job(session_factory, recording.id)
    assert job is not None
    speech_adapter.queue(_segments_result())

    outcome = worker.run(job.idempotency_key)
    assert outcome.status == "completed"
    assert outcome.outcome == "transcribed"

    response = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-transcript-200"},
    )

    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "corr-transcript-200"
    body = response.json()
    assert set(body) == {"segments"}
    segments = body["segments"]
    assert len(segments) == 4
    assert [segment["startSeconds"] for segment in segments] == [0.0, 4.0, 6.0, 8.0]
    required = {
        "id",
        "consultationId",
        "recordingId",
        "speaker",
        "startSeconds",
        "endSeconds",
        "text",
        "confidence",
        "unclear",
        "createdAt",
    }
    assert all(set(segment) == required for segment in segments)
    assert all(segment["consultationId"] == consultation_id for segment in segments)
    assert all(segment["recordingId"] == recording.id for segment in segments)

    threshold_segment = segments[0]
    assert threshold_segment["speaker"] == "clinician"
    assert threshold_segment["text"] == TRANSCRIPT_MARKER
    assert threshold_segment["confidence"] == 0.70
    assert threshold_segment["unclear"] is False

    low_confidence = segments[1]
    assert low_confidence["speaker"] == "patient"
    assert low_confidence["text"] == "When should I take it?"
    assert low_confidence["unclear"] is True

    overlap = segments[2]
    assert overlap["speaker"] == "unclear"
    assert overlap["unclear"] is True
    assert overlap["confidence"] == 0.95
    assert overlap["text"] == "Both spoke together"

    empty = segments[3]
    assert empty["text"] == ""
    assert empty["unclear"] is False

    assert "objectKey" not in response.text
    assert recording.object_key not in response.text or not recording.object_key

    stored = load_recording(session_factory, consultation_id)
    assert stored is not None
    assert stored.status == "transcribed"
    assert stored.expires_at == NOW + timedelta(hours=24)
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "processing"

    # Re-running the completed job is idempotent and writes no duplicate segments.
    repeat = worker.run(job.idempotency_key)
    assert repeat.processed is False
    assert repeat.status == "completed"
    assert len(load_segments(session_factory, consultation_id)) == 4
    assert len(speech_adapter.requests) == 1


def test_get_transcript_session_access_returns_same_segments(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    worker: TranscriptionWorker,
    speech_adapter: ScriptedSpeechRecognitionAdapter,
) -> None:
    consultation_id, _token = accepted_recording(api_client)
    recording = load_recording(session_factory, consultation_id)
    assert recording is not None
    job = load_job(session_factory, recording.id)
    assert job is not None
    speech_adapter.queue(_segments_result())
    worker.run(job.idempotency_key)

    response = api_client.get(
        f"/consultations/{consultation_id}/transcript", headers=session_headers()
    )
    assert response.status_code == 200
    assert len(response.json()["segments"]) == 4


def test_get_transcript_409_pending_has_retryable_false(
    api_client: TestClient,
) -> None:
    consultation_id, _token = accepted_recording(api_client)

    response = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers={**session_headers(), "X-Correlation-ID": "corr-pending"},
    )

    assert response.status_code == 409
    body = response.json()
    assert_error_envelope(body, "corr-pending", "conflict")
    assert body["error"]["retryable"] is False


def test_get_transcript_409_without_recording_is_non_retryable(
    api_client: TestClient,
) -> None:
    consultation_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)

    response = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers={**session_headers(), "X-Correlation-ID": "corr-no-recording"},
    )

    assert response.status_code == 409
    body = response.json()
    assert_error_envelope(body, "corr-no-recording", "conflict")
    assert body["error"]["retryable"] is False


@pytest.mark.parametrize(
    "error",
    [
        SpeechRecognitionTimeout(),
        NoUsableSpeech(),
    ],
)
def test_get_transcript_409_retryable_only_after_provider_failure(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    worker: TranscriptionWorker,
    speech_adapter: ScriptedSpeechRecognitionAdapter,
    clock: FixedClock,
    error: Exception,
) -> None:
    consultation_id, _token = accepted_recording(api_client)
    recording = load_recording(session_factory, consultation_id)
    assert recording is not None
    job = load_job(session_factory, recording.id)
    assert job is not None
    speech_adapter.queue(error)
    worker.run(job.idempotency_key)

    response = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers={**session_headers(), "X-Correlation-ID": "corr-409"},
    )
    assert response.status_code == 409
    body = response.json()
    assert_error_envelope(body, "corr-409", "conflict")
    expected_retryable = not isinstance(error, NoUsableSpeech)
    assert body["error"]["retryable"] is expected_retryable

    if expected_retryable:
        clock.advance_to(NOW + timedelta(hours=24))
        expired = api_client.get(
            f"/consultations/{consultation_id}/transcript",
            headers={**session_headers(), "X-Correlation-ID": "corr-retry-expired"},
        )
        assert expired.status_code == 409
        assert expired.json()["error"]["retryable"] is False


def test_get_transcript_after_upload_content_rejection_is_409_non_retryable(
    api_client: TestClient,
) -> None:
    consultation_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    rejected = upload_recording(
        api_client, consultation_id, data=make_wav(amplitude=0)
    )
    assert rejected.status_code == 201
    assert rejected.json()["recording"]["status"] == "rejected"

    response = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers={**session_headers(), "X-Correlation-ID": "corr-upload-rejected"},
    )

    assert response.status_code == 409
    assert_error_envelope(response.json(), "corr-upload-rejected", "conflict")
    assert response.json()["error"]["retryable"] is False


def test_get_transcript_keeps_transcript_after_audio_retention_marks_recording_deleted(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    worker: TranscriptionWorker,
    speech_adapter: ScriptedSpeechRecognitionAdapter,
) -> None:
    consultation_id, _token = accepted_recording(api_client)
    recording = load_recording(session_factory, consultation_id)
    assert recording is not None
    job = load_job(session_factory, recording.id)
    assert job is not None
    speech_adapter.queue(_segments_result())
    worker.run(job.idempotency_key)

    with session_factory() as session:
        stored = session.get(Recording, recording.id)
        assert stored is not None
        stored.status = "deleted"
        session.commit()

    response = api_client.get(
        f"/consultations/{consultation_id}/transcript", headers=session_headers()
    )
    assert response.status_code == 200
    assert len(response.json()["segments"]) == 4


def test_get_transcript_auth_scope_and_expiry_errors(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    consultation_id, token = accepted_recording(api_client)
    other_id, other_token = start_consultation(
        api_client, session_key=SECOND_SESSION_KEY
    )

    missing = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers={"X-Correlation-ID": "corr-401"},
    )
    wrong_session = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers={**session_headers(SECOND_SESSION_KEY), "X-Correlation-ID": "corr-401"},
    )
    cross_token = api_client.get(
        f"/consultations/{other_id}/transcript",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-401"},
    )
    other_token_on_first = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers={**bearer_headers(other_token), "X-Correlation-ID": "corr-401"},
    )
    unknown = api_client.get(
        "/consultations/missing-consultation/transcript",
        headers={**session_headers(), "X-Correlation-ID": "corr-404"},
    )

    for response in (missing, wrong_session, cross_token, other_token_on_first):
        assert response.status_code == 401
        assert_error_envelope(response.json(), "corr-401", "unauthorized")
    assert unknown.status_code == 404
    assert_error_envelope(unknown.json(), "corr-404", "not_found")

    clock.advance_to(NOW + timedelta(days=14))
    expired_bearer = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-410"},
    )
    expired_session = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers={**session_headers(), "X-Correlation-ID": "corr-410"},
    )
    for response in (expired_bearer, expired_session):
        assert response.status_code == 410
        assert_error_envelope(response.json(), "corr-410", "gone")


def test_get_transcript_after_revocation_or_deletion_returns_410(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
) -> None:
    consultation_id, token = accepted_recording(api_client)
    revoked = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke", headers=session_headers()
    )
    assert revoked.status_code == 200

    with_session = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers={**session_headers(), "X-Correlation-ID": "corr-revoked"},
    )
    with_bearer = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-revoked"},
    )
    assert with_session.status_code == 410
    assert with_bearer.status_code == 410
    assert_error_envelope(with_session.json(), "corr-revoked", "gone")
    assert_error_envelope(with_bearer.json(), "corr-revoked", "gone")


def test_transcript_never_logs_content_or_object_key(
    application: FastAPI,
    session_factory: sessionmaker[Session],
    worker: TranscriptionWorker,
    speech_adapter: ScriptedSpeechRecognitionAdapter,
    object_store: FakeObjectStore,
) -> None:
    import json
    from io import StringIO

    from app.core.logging import configure_logging

    buffer = StringIO()
    configure_logging("INFO", stream=buffer)
    try:
        with TestClient(application) as client:
            consultation_id, _token = accepted_recording(client)
            recording = load_recording(session_factory, consultation_id)
            assert recording is not None
            job = load_job(session_factory, recording.id)
            assert job is not None
            speech_adapter.queue(_segments_result())
            worker.run(job.idempotency_key)
            response = client.get(
                f"/consultations/{consultation_id}/transcript",
                headers={**session_headers(), "X-Correlation-ID": "corr-log-get"},
            )
            assert response.status_code == 200
    finally:
        configure_logging("INFO")

    output = buffer.getvalue()
    for secret in (
        TRANSCRIPT_MARKER,
        recording.object_key,
        "Both spoke together",
        "When should I take it?",
        "PATIENT_AUDIO_SECRET_MARKER",
    ):
        assert secret not in output
    events = [json.loads(line) for line in output.splitlines() if line.strip()]
    completed = [event for event in events if event["event"] == "transcription_completed"]
    assert len(completed) == 1
    assert completed[0]["segment_count"] == 4
    assert completed[0]["correlation_id"]


def test_get_transcript_unhandled_error_returns_safe_500_envelope(
    application: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(self: TranscriptService, access: object) -> list[object]:
        raise RuntimeError("TRANSCRIPT_SECRET_EXCEPTION")

    monkeypatch.setattr(TranscriptService, "get_transcript", fail)
    with TestClient(application, raise_server_exceptions=False) as client:
        consultation_id, _token = accepted_recording(client)
        response = client.get(
            f"/consultations/{consultation_id}/transcript",
            headers={**session_headers(), "X-Correlation-ID": "corr-500"},
        )

    assert response.status_code == 500
    assert_error_envelope(response.json(), "corr-500", "internal_error")
    assert "TRANSCRIPT_SECRET_EXCEPTION" not in response.text
