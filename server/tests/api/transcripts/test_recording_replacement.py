"""C-012 enqueue and rejected-recording replacement flow for FEAT-003."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from transcript_helpers import (
    NOW,
    FakeObjectStore,
    ScriptedSpeechRecognitionAdapter,
    accepted_recording,
    grant_dual_consent,
    load_job,
    load_recording,
    load_recording_count,
    make_wav,
    session_headers,
    start_consultation,
    upload_recording,
)

from app.adapters.object_store import Bucket
from app.adapters.speech_recognition import NoUsableSpeech
from app.jobs.clock import FixedClock
from app.jobs.transcription import TranscriptionWorker
from app.models.consultation import AccessLink, Consultation
from app.models.recording import Recording, TranscriptSegment
from app.models.transcription import TranscriptionJob


def test_accepted_upload_enqueues_one_idempotent_transcription_job(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
) -> None:
    consultation_id, _token = accepted_recording(api_client)
    recording = load_recording(session_factory, consultation_id)
    assert recording is not None

    with session_factory() as session:
        jobs = list(session.scalars(select(TranscriptionJob)))
    assert len(jobs) == 1
    job = jobs[0]
    assert job.consultation_id == consultation_id
    assert job.recording_id == recording.id
    assert job.idempotency_key == f"transcription:{recording.id}"
    assert job.status == "queued"
    assert job.attempts == 0
    assert job.next_attempt_at == NOW

    refused = upload_recording(api_client, consultation_id)
    assert refused.status_code == 409
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(TranscriptionJob)) == 1
    assert len(object_store.puts) == 1


def test_rejected_upload_is_replaced_and_retention_restarts(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    consultation_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    rejected = upload_recording(
        api_client, consultation_id, data=make_wav(amplitude=0)
    )
    assert rejected.status_code == 201
    rejected_body = rejected.json()["recording"]
    assert rejected_body["status"] == "rejected"
    assert rejected_body["expiresAt"] == rejected_body["uploadedAt"]
    first = load_recording(session_factory, consultation_id)
    assert first is not None
    assert first.status == "rejected"
    assert first.expires_at == NOW
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "recording"
        assert session.scalar(select(func.count()).select_from(TranscriptionJob)) == 0

    clock.advance_to(NOW + timedelta(days=2))
    replacement = upload_recording(api_client, consultation_id)
    assert replacement.status_code == 201
    body = replacement.json()["recording"]
    assert body["status"] == "accepted"
    assert body["id"] != rejected_body["id"]

    second = load_recording(session_factory, consultation_id)
    assert second is not None
    assert second.id == body["id"]
    assert second.object_key.startswith(f"audio/{consultation_id}/")
    assert (Bucket.AUDIO, second.object_key) in object_store.objects
    assert load_recording_count(session_factory) == 1

    new_now = NOW + timedelta(days=2)
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "processing"
        assert consultation.retention_expires_at == new_now + timedelta(days=14)
        link = session.scalar(
            select(AccessLink).where(AccessLink.consultation_id == consultation_id)
        )
        assert link is not None
        assert link.expires_at == new_now + timedelta(days=14)
        job = session.scalar(select(TranscriptionJob))
        assert job is not None
        assert job.recording_id == second.id
        assert job.status == "queued"
        assert job.next_attempt_at == new_now

    audio = api_client.get(
        f"/consultations/{consultation_id}/recording/audio",
        headers=session_headers(),
    )
    assert audio.status_code == 200
    assert audio.headers["content-type"] == "audio/wav"
    transcript = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers=session_headers(),
    )
    assert transcript.status_code == 409
    assert transcript.json()["error"]["retryable"] is False


def test_no_usable_speech_is_replaced_by_new_upload_on_same_consultation(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    worker: TranscriptionWorker,
    speech_adapter: ScriptedSpeechRecognitionAdapter,
    clock: FixedClock,
) -> None:
    consultation_id, _token = accepted_recording(api_client)
    first = load_recording(session_factory, consultation_id)
    assert first is not None
    first_job = load_job(session_factory, first.id)
    assert first_job is not None
    speech_adapter.queue(NoUsableSpeech())

    outcome = worker.run(first_job.idempotency_key)
    assert outcome.outcome == "no_speech"

    after_no_speech = load_recording(session_factory, consultation_id)
    assert after_no_speech is not None
    assert after_no_speech.id == first.id
    assert after_no_speech.status == "rejected"
    assert after_no_speech.rejection_reason == "no_speech"
    assert after_no_speech.expires_at == NOW
    assert (Bucket.AUDIO, first.object_key) in object_store.deleted
    assert (Bucket.AUDIO, first.object_key) not in object_store.objects
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "recording"
        assert session.scalar(select(func.count()).select_from(TranscriptSegment)) == 0

    response = api_client.get(
        f"/consultations/{consultation_id}/transcript",
        headers={**session_headers(), "X-Correlation-ID": "corr-no-speech-get"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["retryable"] is False
    retry = api_client.post(
        f"/consultations/{consultation_id}/transcription/retry",
        headers={**session_headers(), "X-Correlation-ID": "corr-no-speech-retry"},
    )
    assert retry.status_code == 409

    clock.advance_to(NOW + timedelta(hours=1))
    replacement = upload_recording(
        api_client,
        consultation_id,
        data=make_wav(append_marker=True),
    )
    assert replacement.status_code == 201
    assert replacement.json()["recording"]["status"] == "accepted"
    second = load_recording(session_factory, consultation_id)
    assert second is not None
    assert second.id != first.id
    assert second.status == "accepted"
    assert second.rejection_reason is None
    assert load_recording_count(session_factory) == 1
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "processing"
        assert consultation.retention_expires_at == NOW + timedelta(hours=1, days=14)
        jobs = list(session.scalars(select(TranscriptionJob)))
        assert len(jobs) == 1
        assert jobs[0].recording_id == second.id
        assert jobs[0].status == "queued"
        assert session.scalar(select(func.count()).select_from(Recording)) == 1


def test_rejected_replacement_keeps_single_rejected_recording(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    consultation_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    first = upload_recording(api_client, consultation_id, data=make_wav(amplitude=0))
    assert first.status_code == 201
    second = upload_recording(api_client, consultation_id, data=make_wav(amplitude=0))
    assert second.status_code == 201
    assert second.json()["recording"]["status"] == "rejected"
    assert second.json()["recording"]["id"] != first.json()["recording"]["id"]
    assert load_recording_count(session_factory) == 1
    stored = load_recording(session_factory, consultation_id)
    assert stored is not None
    assert stored.id == second.json()["recording"]["id"]
    assert stored.expires_at == NOW
