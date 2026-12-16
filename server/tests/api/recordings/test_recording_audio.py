"""C-014 audio streaming, byte ranges, expiry, cleanup, and access control tests."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from recording_helpers import (
    NOW,
    SECOND_SESSION_KEY,
    FakeObjectStore,
    assert_error_envelope,
    bearer_headers,
    grant_dual_consent,
    load_recording,
    make_wav,
    session_headers,
    start_consultation,
    upload_recording,
)
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.object_store import Bucket
from app.jobs.clock import FixedClock
from app.jobs.retention import RetentionJob
from app.models.recording import Recording


def _accepted_recording(
    api_client: TestClient,
    *,
    duration_seconds: int = 5,
) -> tuple[str, str, bytes]:
    consultation_id, token = start_consultation(api_client)
    grant_dual_consent(api_client, consultation_id)
    audio = make_wav(seconds=2.0, append_marker=False)
    response = upload_recording(
        api_client,
        consultation_id,
        data=audio,
        duration_seconds=duration_seconds,
    )
    assert response.status_code == 201, response.text
    assert response.json()["recording"]["status"] == "accepted"
    return consultation_id, token, audio


def test_audio_returns_404_before_upload(api_client: TestClient) -> None:
    consultation_id, _ = start_consultation(api_client)

    response = api_client.get(
        f"/consultations/{consultation_id}/recording/audio",
        headers={**session_headers(), "X-Correlation-ID": "corr-audio-404"},
    )

    assert response.status_code == 404
    assert_error_envelope(response.json(), "corr-audio-404", "not_found")


def test_audio_streams_full_bytes_with_http_headers(api_client: TestClient) -> None:
    consultation_id, token, audio = _accepted_recording(api_client)

    response = api_client.get(
        f"/consultations/{consultation_id}/recording/audio",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-audio-200"},
    )

    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "corr-audio-200"
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["content-length"] == str(len(audio))
    assert response.content == audio


@pytest.mark.parametrize(
    ("range_header", "expected_status", "expected_span"),
    [
        ("bytes=0-3", 206, (0, 3)),
        ("bytes=4-", 206, (4, None)),
        ("bytes=-4", 206, (-4, None)),
        ("bytes=0-999999", 206, (0, None)),
        ("bytes=abc", 200, None),
        ("items=0-3", 200, None),
    ],
)
def test_audio_byte_range_requests(
    api_client: TestClient,
    range_header: str,
    expected_status: int,
    expected_span: tuple[int, int | None] | None,
) -> None:
    consultation_id, _token, audio = _accepted_recording(api_client)
    total = len(audio)

    response = api_client.get(
        f"/consultations/{consultation_id}/recording/audio",
        headers={**session_headers(), "Range": range_header},
    )

    assert response.status_code == expected_status, response.text
    assert response.headers["accept-ranges"] == "bytes"
    if expected_span is None:
        assert response.content == audio
        assert response.headers["content-length"] == str(total)
        return
    start_value, end_value = expected_span
    start = total + start_value if start_value < 0 else start_value
    end = total - 1 if end_value is None else min(end_value, total - 1)
    assert response.content == audio[start : end + 1]
    assert response.headers["content-range"] == f"bytes {start}-{end}/{total}"
    assert response.headers["content-length"] == str(end - start + 1)


def test_audio_unsatisfiable_range_returns_416_with_content_range(
    api_client: TestClient,
) -> None:
    consultation_id, _token, audio = _accepted_recording(api_client)
    total = len(audio)

    for range_header in (f"bytes={total}-", "bytes=10-2", "bytes=-0"):
        response = api_client.get(
            f"/consultations/{consultation_id}/recording/audio",
            headers={**session_headers(), "Range": range_header},
        )
        assert response.status_code == 416, range_header
        assert response.headers["content-range"] == f"bytes */{total}"


def test_audio_returns_410_after_expires_at(
    api_client: TestClient, clock: FixedClock
) -> None:
    consultation_id, _token, _audio = _accepted_recording(api_client)
    clock.advance_to(NOW + timedelta(hours=24))

    response = api_client.get(
        f"/consultations/{consultation_id}/recording/audio",
        headers={**session_headers(), "X-Correlation-ID": "corr-audio-expired"},
    )

    assert response.status_code == 410
    assert_error_envelope(response.json(), "corr-audio-expired", "gone")


def test_audio_returns_410_for_rejected_or_removed_content(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
) -> None:
    rejected_id, _ = start_consultation(api_client)
    grant_dual_consent(api_client, rejected_id)
    rejected = upload_recording(
        api_client,
        rejected_id,
        data=make_wav(amplitude=0),
        duration_seconds=2,
    )
    assert rejected.status_code == 201
    assert rejected.json()["recording"]["status"] == "rejected"
    rejected_audio = api_client.get(
        f"/consultations/{rejected_id}/recording/audio",
        headers=session_headers(),
    )
    assert rejected_audio.status_code == 410

    accepted_id, _token, _audio = _accepted_recording(api_client)
    stored = load_recording(session_factory, accepted_id)
    assert stored is not None
    object_store.objects.pop((Bucket.AUDIO, stored.object_key))
    missing_object = api_client.get(
        f"/consultations/{accepted_id}/recording/audio",
        headers=session_headers(),
    )
    assert missing_object.status_code == 410


def test_audio_access_control_rejects_missing_cross_session_and_expired_link(
    api_client: TestClient, clock: FixedClock
) -> None:
    consultation_id, token = start_consultation(api_client)
    other_id, other_token = start_consultation(
        api_client, session_key=SECOND_SESSION_KEY
    )
    grant_dual_consent(api_client, consultation_id)

    missing = api_client.get(
        f"/consultations/{consultation_id}/recording/audio",
        headers={"X-Correlation-ID": "corr-audio-401"},
    )
    wrong_session = api_client.get(
        f"/consultations/{consultation_id}/recording/audio",
        headers={**session_headers(SECOND_SESSION_KEY), "X-Correlation-ID": "corr-audio-401"},
    )
    cross_token = api_client.get(
        f"/consultations/{other_id}/recording/audio",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-audio-401"},
    )
    wrong_consult = api_client.get(
        f"/consultations/{consultation_id}/recording/audio",
        headers={**bearer_headers(other_token), "X-Correlation-ID": "corr-audio-401"},
    )

    assert missing.status_code == 401
    assert_error_envelope(missing.json(), "corr-audio-401", "unauthorized")
    assert wrong_session.status_code == 401
    assert cross_token.status_code == 401
    assert wrong_consult.status_code == 401

    clock.advance_to(clock.now() + timedelta(days=14))
    expired = api_client.get(
        f"/consultations/{consultation_id}/recording/audio",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-audio-link-gone"},
    )
    assert expired.status_code == 410
    assert_error_envelope(expired.json(), "corr-audio-link-gone", "gone")


def test_retention_job_purges_uploaded_audio_at_expiry_boundary(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> None:
    consultation_id, _token, _audio = _accepted_recording(api_client)
    stored = load_recording(session_factory, consultation_id)
    assert stored is not None
    assert (Bucket.AUDIO, stored.object_key) in object_store.objects

    job = RetentionJob(
        session_factory=session_factory,
        object_store=object_store,
        clock=clock,
    )
    before = job.run("retention-before-expiry")
    assert before.audio_objects_deleted == 0
    assert (Bucket.AUDIO, stored.object_key) in object_store.objects

    clock.advance_to(NOW + timedelta(hours=24))
    at_boundary = job.run("retention-at-expiry")

    assert at_boundary.audio_objects_deleted == 1
    assert (Bucket.AUDIO, stored.object_key) in object_store.deleted
    assert object_store.objects == {}
    purged = load_recording(session_factory, consultation_id)
    assert purged is not None
    assert purged.status == "deleted"

    audio = api_client.get(
        f"/consultations/{consultation_id}/recording/audio",
        headers=session_headers(),
    )
    assert audio.status_code == 410
    status = api_client.get(
        f"/consultations/{consultation_id}/recording/status",
        headers=session_headers(),
    )
    assert status.status_code == 200
    assert status.json()["recording"]["status"] == "deleted"


def test_consent_revocation_removes_audio_and_blocks_streaming(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
) -> None:
    consultation_id, _token, _audio = _accepted_recording(api_client)
    stored = load_recording(session_factory, consultation_id)
    assert stored is not None

    revoked = api_client.post(
        f"/consultations/{consultation_id}/consent/revoke",
        headers=session_headers(),
    )

    assert revoked.status_code == 200
    assert object_store.objects == {}
    assert (Bucket.AUDIO, stored.object_key) in object_store.deleted
    audio = api_client.get(
        f"/consultations/{consultation_id}/recording/audio",
        headers=session_headers(),
    )
    assert audio.status_code == 410
    with session_factory() as session:
        row = session.get(Recording, stored.id)
        assert row is not None
        assert row.status == "deleted"
