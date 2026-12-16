"""C-016 transcription retry contract, state gates, idempotency, and auth tests."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from transcript_helpers import (
    NOW,
    SECOND_SESSION_KEY,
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


def _success_result() -> SpeechRecognitionResult:
    return SpeechRecognitionResult(
        segments=(
            RecognizedSegment(
                speaker="clinician",
                start_seconds=0.0,
                end_seconds=2.0,
                text="Retried transcript.",
                confidence=0.9,
            ),
        )
    )


def test_retry_requeues_provider_failure_then_completes_without_duplicates(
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
    speech_adapter.queue(SpeechRecognitionTimeout())
    failed = worker.run(job.idempotency_key)
    assert failed.status == "failed"

    retried = api_client.post(
        f"/consultations/{consultation_id}/transcription/retry",
        headers={**session_headers(), "X-Correlation-ID": "corr-retry-202"},
    )

    assert retried.status_code == 202
    assert retried.headers["X-Correlation-ID"] == "corr-retry-202"
    body = retried.json()
    assert set(body) == {
        "id",
        "status",
        "createdAt",
        "updatedAt",
        "followUpDate",
        "retentionExpiresAt",
    }
    assert body["id"] == consultation_id
    assert body["status"] == "processing"
    assert body["updatedAt"] == NOW.isoformat().replace("+00:00", "Z")

    with session_factory() as session:
        stored = session.get(Consultation, consultation_id)
        assert stored is not None
        assert stored.status == "processing"
    requeued = load_job(session_factory, recording.id)
    assert requeued is not None
    assert requeued.status == "queued"
    assert requeued.attempts == 0
    assert requeued.next_attempt_at == NOW
    assert requeued.lease_expires_at is None
    assert requeued.last_error_code is None

    speech_adapter.queue(_success_result())
    outcome = worker.run(job.idempotency_key)
    assert outcome.status == "completed"
    assert outcome.outcome == "transcribed"
    segments = load_segments(session_factory, consultation_id)
    assert len(segments) == 1
    assert segments[0].text == "Retried transcript."

    after_complete = api_client.post(
        f"/consultations/{consultation_id}/transcription/retry",
        headers={**session_headers(), "X-Correlation-ID": "corr-retry-complete"},
    )
    assert after_complete.status_code == 409
    assert_error_envelope(after_complete.json(), "corr-retry-complete", "conflict")


def test_retry_rejects_pending_processing_and_repeated_retry(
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

    pending = api_client.post(
        f"/consultations/{consultation_id}/transcription/retry",
        headers={**session_headers(), "X-Correlation-ID": "corr-retry-pending"},
    )
    assert pending.status_code == 409
    assert_error_envelope(pending.json(), "corr-retry-pending", "conflict")

    speech_adapter.queue(SpeechRecognitionTimeout())
    worker.run(job.idempotency_key)
    first = api_client.post(
        f"/consultations/{consultation_id}/transcription/retry",
        headers=session_headers(),
    )
    assert first.status_code == 202
    second = api_client.post(
        f"/consultations/{consultation_id}/transcription/retry",
        headers={**session_headers(), "X-Correlation-ID": "corr-retry-twice"},
    )
    assert second.status_code == 409
    assert_error_envelope(second.json(), "corr-retry-twice", "conflict")


def test_retry_refuses_no_usable_speech_and_content_rejection(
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
    speech_adapter.queue(NoUsableSpeech())
    worker.run(job.idempotency_key)

    no_speech = api_client.post(
        f"/consultations/{consultation_id}/transcription/retry",
        headers={**session_headers(), "X-Correlation-ID": "corr-retry-no-speech"},
    )
    assert no_speech.status_code == 409
    assert_error_envelope(no_speech.json(), "corr-retry-no-speech", "conflict")

    rejected_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, rejected_id)
    rejected = upload_recording(api_client, rejected_id, data=make_wav(amplitude=0))
    assert rejected.status_code == 201
    rejected_retry = api_client.post(
        f"/consultations/{rejected_id}/transcription/retry",
        headers=session_headers(),
    )
    assert rejected_retry.status_code == 409


def test_retry_refuses_once_audio_retention_window_ends(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    worker: TranscriptionWorker,
    speech_adapter: ScriptedSpeechRecognitionAdapter,
    clock: FixedClock,
) -> None:
    consultation_id, _token = accepted_recording(api_client)
    recording = load_recording(session_factory, consultation_id)
    assert recording is not None
    job = load_job(session_factory, recording.id)
    assert job is not None
    speech_adapter.queue(SpeechRecognitionTimeout())
    worker.run(job.idempotency_key)

    clock.advance_to(NOW + timedelta(hours=24))
    expired = api_client.post(
        f"/consultations/{consultation_id}/transcription/retry",
        headers={**session_headers(), "X-Correlation-ID": "corr-retry-expired"},
    )

    assert expired.status_code == 409
    assert_error_envelope(expired.json(), "corr-retry-expired", "conflict")


def test_retry_accepts_dead_lettered_provider_failure_within_window(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    worker: TranscriptionWorker,
    speech_adapter: ScriptedSpeechRecognitionAdapter,
    clock: FixedClock,
) -> None:
    consultation_id, _token = accepted_recording(api_client)
    recording = load_recording(session_factory, consultation_id)
    assert recording is not None
    job = load_job(session_factory, recording.id)
    assert job is not None
    for _ in range(3):
        speech_adapter.queue(SpeechRecognitionTimeout())
        worker.run(job.idempotency_key)
        clock.advance_to(clock.now() + timedelta(seconds=30))

    dead = load_job(session_factory, recording.id)
    assert dead is not None
    assert dead.status == "dead_letter"

    retried = api_client.post(
        f"/consultations/{consultation_id}/transcription/retry",
        headers=session_headers(),
    )
    assert retried.status_code == 202
    refreshed = load_job(session_factory, recording.id)
    assert refreshed is not None
    assert refreshed.status == "queued"
    assert refreshed.attempts == 0


def test_retry_without_recording_and_auth_scope_errors(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    worker: TranscriptionWorker,
    speech_adapter: ScriptedSpeechRecognitionAdapter,
    clock: FixedClock,
) -> None:
    no_recording_id, no_recording_token = start_consultation(api_client)
    assert (
        api_client.post(
            f"/consultations/{no_recording_id}/transcription/retry",
            headers=session_headers(),
        ).status_code
        == 409
    )

    consultation_id, token = accepted_recording(api_client)
    recording = load_recording(session_factory, consultation_id)
    assert recording is not None
    job = load_job(session_factory, recording.id)
    assert job is not None
    speech_adapter.queue(SpeechRecognitionTimeout())
    worker.run(job.idempotency_key)
    other_id, other_token = start_consultation(
        api_client, session_key=SECOND_SESSION_KEY
    )

    missing = api_client.post(
        f"/consultations/{consultation_id}/transcription/retry",
        headers={"X-Correlation-ID": "corr-retry-401"},
    )
    wrong_session = api_client.post(
        f"/consultations/{consultation_id}/transcription/retry",
        headers={**session_headers(SECOND_SESSION_KEY), "X-Correlation-ID": "corr-retry-401"},
    )
    cross_token = api_client.post(
        f"/consultations/{other_id}/transcription/retry",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-retry-401"},
    )
    other_token_on_first = api_client.post(
        f"/consultations/{consultation_id}/transcription/retry",
        headers={**bearer_headers(other_token), "X-Correlation-ID": "corr-retry-401"},
    )
    unknown = api_client.post(
        "/consultations/missing/transcription/retry",
        headers={**session_headers(), "X-Correlation-ID": "corr-retry-404"},
    )
    for response in (missing, wrong_session, cross_token, other_token_on_first):
        assert response.status_code == 401
        assert_error_envelope(response.json(), "corr-retry-401", "unauthorized")
    assert unknown.status_code == 404
    assert_error_envelope(unknown.json(), "corr-retry-404", "not_found")

    revoked_id, revoked_token = accepted_recording(api_client)
    revoked = api_client.post(
        f"/consultations/{revoked_id}/consent/revoke", headers=session_headers()
    )
    assert revoked.status_code == 200
    after_revoke = api_client.post(
        f"/consultations/{revoked_id}/transcription/retry",
        headers={**session_headers(), "X-Correlation-ID": "corr-retry-gone"},
    )
    assert after_revoke.status_code == 410
    assert_error_envelope(after_revoke.json(), "corr-retry-gone", "gone")

    clock.advance_to(clock.now() + timedelta(days=14))
    expired = api_client.post(
        f"/consultations/{no_recording_id}/transcription/retry",
        headers={**bearer_headers(no_recording_token), "X-Correlation-ID": "corr-retry-link-gone"},
    )
    assert expired.status_code == 410
    assert_error_envelope(expired.json(), "corr-retry-link-gone", "gone")
