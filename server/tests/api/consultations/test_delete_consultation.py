"""C-007 `DELETE /consultations/{consultationId}/content` contract and deletion tests."""

from __future__ import annotations

from datetime import timedelta

import pytest
from consultation_helpers import (
    CONTENT_MARKER,
    NOW,
    SECOND_SESSION_KEY,
    assert_error_envelope,
    bearer_headers,
    session_headers,
    start_consultation,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.object_store import Bucket, ObjectStoreError
from app.models.audit import AuditEvent
from app.models.consultation import AccessLink, Consultation
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary


class FakeObjectStore:
    """Records object deletions without network access (NFR-035)."""

    def __init__(self, *, fail: bool = False) -> None:
        self.deleted: list[tuple[Bucket, str]] = []
        self.fail = fail

    def put_bytes(self, bucket: Bucket, key: str, data: bytes, content_type: str) -> None:  # noqa: ARG002
        raise AssertionError("delete test must not write objects")

    def get_bytes(self, bucket: Bucket, key: str) -> bytes:  # noqa: ARG002
        raise AssertionError("delete test must not read objects")

    def delete(self, bucket: Bucket, key: str) -> None:
        if self.fail:
            raise ObjectStoreError("AccessDenied")
        self.deleted.append((bucket, key))


def seed_content(session_factory: sessionmaker[Session], consultation_id: str) -> None:
    recording_id = f"rec-{consultation_id}"
    with session_factory() as session:
        session.add(
            Recording(
                id=recording_id,
                consultation_id=consultation_id,
                object_key=f"audio/{consultation_id}/{recording_id}",
                duration_seconds=60,
                mime_type="audio/webm",
                size_bytes=1024,
                status="transcribed",
                rejection_reason=None,
                uploaded_at=NOW,
                expires_at=NOW + timedelta(hours=24),
            )
        )
        session.flush()
        session.add(
            TranscriptSegment(
                id=f"seg-{consultation_id}",
                consultation_id=consultation_id,
                recording_id=recording_id,
                speaker="clinician",
                start_seconds=0.0,
                end_seconds=60.0,
                text=CONTENT_MARKER,
                confidence=0.92,
                unclear=False,
                created_at=NOW,
            )
        )
        session.add(
            VisitSummary(
                id=f"summary-{consultation_id}",
                consultation_id=consultation_id,
                status="ready",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.flush()
        item = SummaryItem(
            id=f"item-{consultation_id}",
            summary_id=f"summary-{consultation_id}",
            section="condition",
            text=CONTENT_MARKER,
            position=0,
            flags=[],
            generic_name=None,
            created_at=NOW,
        )
        session.add(item)
        session.flush()
        session.add(
            SummarySource(
                id=f"source-{consultation_id}",
                summary_item_id=item.id,
                segment_id=f"seg-{consultation_id}",
                quote=CONTENT_MARKER,
            )
        )
        session.commit()


def test_delete_consultation_removes_content_audio_links_and_writes_audit(
    application: FastAPI,
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    store = FakeObjectStore()
    application.state.object_store = store
    consultation_id, token, _started = start_consultation(api_client)
    seed_content(session_factory, consultation_id)

    response = api_client.delete(
        f"/consultations/{consultation_id}/content",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-delete-200"},
    )

    assert response.status_code == 200, response.text
    assert response.headers["X-Correlation-ID"] == "corr-delete-200"
    body = response.json()
    assert set(body) == {
        "id",
        "status",
        "createdAt",
        "updatedAt",
        "followUpDate",
        "retentionExpiresAt",
    }
    assert body["id"] == consultation_id
    assert body["status"] == "deleted"
    assert body["followUpDate"] is None
    assert CONTENT_MARKER not in response.text
    expected_key = f"audio/{consultation_id}/rec-{consultation_id}"
    assert store.deleted == [(Bucket.AUDIO, expected_key)]

    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "deleted"
        assert consultation.follow_up_date is None
        recording = session.scalar(
            select(Recording).where(Recording.consultation_id == consultation_id)
        )
        assert recording is not None
        assert recording.status == "deleted"
        assert (
            session.scalar(
                select(func.count())
                .select_from(TranscriptSegment)
                .where(TranscriptSegment.consultation_id == consultation_id)
            )
            == 0
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(VisitSummary)
                .where(VisitSummary.consultation_id == consultation_id)
            )
            == 0
        )
        link = session.scalar(
            select(AccessLink).where(AccessLink.consultation_id == consultation_id)
        )
        assert link is not None
        assert link.revoked_at == NOW
        event = session.scalar(
            select(AuditEvent).where(AuditEvent.consultation_id == consultation_id)
        )
        assert event is not None
        assert event.actor_role == "patient"
        assert event.action == "consultation_deleted"
        assert event.target_type == "consultation"
        assert event.target_id == consultation_id

    repeat = api_client.delete(
        f"/consultations/{consultation_id}/content",
        headers={**session_headers(), "X-Correlation-ID": "corr-delete-409"},
    )
    assert repeat.status_code == 409
    assert_error_envelope(repeat.json(), "corr-delete-409", "conflict")


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer not-a-token"},
        {"X-Session-Key": ""},
        {"X-Session-Key": "invalid key"},
    ],
)
def test_delete_consultation_rejects_missing_or_malformed_auth(
    api_client: TestClient,
    headers: dict[str, str],
) -> None:
    consultation_id, _token, _started = start_consultation(api_client)

    response = api_client.delete(
        f"/consultations/{consultation_id}/content",
        headers={**headers, "X-Correlation-ID": "corr-delete-401"},
    )

    assert response.status_code == 401
    assert_error_envelope(response.json(), "corr-delete-401", "unauthorized")


def test_delete_consultation_rejects_cross_consultation_and_missing_ids(
    api_client: TestClient,
) -> None:
    consultation_id, token, _started = start_consultation(api_client)
    other_id, other_token, _other = start_consultation(
        api_client, session_key=SECOND_SESSION_KEY
    )

    wrong_session = api_client.delete(
        f"/consultations/{consultation_id}/content",
        headers={**session_headers(SECOND_SESSION_KEY), "X-Correlation-ID": "corr-delete-cross"},
    )
    assert wrong_session.status_code == 401
    assert_error_envelope(wrong_session.json(), "corr-delete-cross", "unauthorized")

    cross_link = api_client.delete(
        f"/consultations/{consultation_id}/content",
        headers={**bearer_headers(other_token), "X-Correlation-ID": "corr-delete-cross-link"},
    )
    assert cross_link.status_code == 401
    assert_error_envelope(cross_link.json(), "corr-delete-cross-link", "unauthorized")

    missing = api_client.delete(
        "/consultations/missing-consultation/content",
        headers={**session_headers(), "X-Correlation-ID": "corr-delete-404"},
    )
    assert missing.status_code == 404
    assert_error_envelope(missing.json(), "corr-delete-404", "not_found")
    assert other_id != consultation_id
    assert token


def test_delete_consultation_returns_500_when_object_cleanup_fails(
    application: FastAPI,
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    application.state.object_store = FakeObjectStore(fail=True)
    consultation_id, token, _started = start_consultation(api_client)
    seed_content(session_factory, consultation_id)

    response = api_client.delete(
        f"/consultations/{consultation_id}/content",
        headers={**bearer_headers(token), "X-Correlation-ID": "corr-delete-500"},
    )

    assert response.status_code == 500
    assert_error_envelope(response.json(), "corr-delete-500", "internal_error")
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        assert consultation.status == "consent_pending"
