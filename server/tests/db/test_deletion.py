"""Shared deletion path: object cleanup, row deletion, link revocation, audit, and retry safety."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import func, select
from support import (
    NOW,
    FakeObjectStore,
    add_access_link,
    add_consultation,
    add_content,
    add_medicine_check,
    add_recording,
)

from app.adapters.object_store import Bucket
from app.jobs.deletion import delete_consultation_content
from app.models.audit import AuditEvent
from app.models.consultation import AccessLink, Consultation
from app.models.conversation import Message
from app.models.explanation import Explanation
from app.models.medicine import MedicineCheck
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import VisitSummary


def test_shared_deletion_removes_objects_links_content_and_writes_audit(
    session_factory, session
) -> None:
    add_consultation(
        session,
        "c-del",
        now=NOW,
        retention_expires_at=NOW + timedelta(days=14),
        follow_up_date=date(2026, 12, 20),
    )
    add_recording(session, "c-del", "r-del", object_key="audio/c-del.webm", now=NOW)
    add_content(session, "c-del", "r-del")
    add_medicine_check(
        session,
        "c-del",
        "m-del",
        photo_object_key="photos/c-del.jpg",
        expires_at=NOW + timedelta(hours=24),
    )
    add_access_link(session, "c-del", "link-active", expires_at=NOW + timedelta(days=5))
    add_access_link(session, "c-del", "link-expired", expires_at=NOW)
    session.commit()

    object_store = FakeObjectStore()
    outcome = delete_consultation_content(
        session_factory=session_factory,
        object_store=object_store,
        consultation_id="c-del",
        now=NOW,
        actor_role="patient",
    )

    assert outcome.found is True
    assert outcome.already_deleted is False
    assert outcome.audio_objects_deleted == 1
    assert outcome.photo_objects_deleted == 1
    assert outcome.access_links_revoked == 1
    assert outcome.access_links_deleted == 1
    assert outcome.audit_event_id is not None
    assert object_store.deleted == [
        (Bucket.AUDIO, "audio/c-del.webm"),
        (Bucket.PHOTO, "photos/c-del.jpg"),
    ]

    verify = session_factory()
    try:
        consultation = verify.get(Consultation, "c-del")
        assert consultation is not None
        assert consultation.status == "deleted"
        assert consultation.updated_at == NOW
        assert consultation.follow_up_date is None

        for model in (
            Explanation,
            VisitSummary,
            Message,
            TranscriptSegment,
            MedicineCheck,
        ):
            assert (
                verify.scalar(
                    select(func.count()).select_from(model).where(model.consultation_id == "c-del")
                )
                == 0
            )
        recording = verify.get(Recording, "r-del")
        assert recording is not None
        assert recording.status == "deleted"

        active_link = verify.get(AccessLink, "link-active")
        assert active_link is not None
        assert active_link.revoked_at == NOW
        assert verify.get(AccessLink, "link-expired") is None

        event = verify.get(AuditEvent, outcome.audit_event_id)
        assert event is not None
        assert event.actor_role == "patient"
        assert event.action == "consultation_deleted"
        assert event.target_type == "consultation"
        assert event.target_id == "c-del"
        assert event.consultation_id == "c-del"
        assert event.occurred_at == NOW
        audit_count_after_first = verify.scalar(select(func.count()).select_from(AuditEvent))
    finally:
        verify.close()

    retry = delete_consultation_content(
        session_factory=session_factory,
        object_store=object_store,
        consultation_id="c-del",
        now=NOW + timedelta(minutes=1),
        actor_role="patient",
    )
    assert retry.found is True
    assert retry.already_deleted is True
    assert retry.audit_event_id is None
    assert retry.audio_objects_deleted == 0
    assert retry.photo_objects_deleted == 0
    assert len(object_store.deleted) == 2

    verify_after_retry = session_factory()
    try:
        assert (
            verify_after_retry.scalar(select(func.count()).select_from(AuditEvent))
            == audit_count_after_first
        )
    finally:
        verify_after_retry.close()


def test_object_store_failure_leaves_database_unchanged_and_retry_completes(
    session_factory, session
) -> None:
    add_consultation(session, "c-fail", now=NOW, retention_expires_at=NOW + timedelta(days=14))
    add_recording(session, "c-fail", "r-fail", object_key="audio/c-fail.webm", now=NOW)
    add_content(session, "c-fail", "r-fail")
    session.commit()

    object_store = FakeObjectStore()
    object_store.fail_on_key = "audio/c-fail.webm"
    with pytest.raises(RuntimeError, match="simulated object-store failure"):
        delete_consultation_content(
            session_factory=session_factory,
            object_store=object_store,
            consultation_id="c-fail",
            now=NOW,
        )

    verify = session_factory()
    try:
        consultation = verify.get(Consultation, "c-fail")
        assert consultation is not None
        assert consultation.status == "ready"
        assert verify.get(TranscriptSegment, "seg-c-fail") is not None
        assert verify.scalar(select(func.count()).select_from(AuditEvent)) == 0
    finally:
        verify.close()

    object_store.fail_on_key = None
    outcome = delete_consultation_content(
        session_factory=session_factory,
        object_store=object_store,
        consultation_id="c-fail",
        now=NOW + timedelta(minutes=1),
    )
    assert outcome.found is True
    assert outcome.already_deleted is False
    assert object_store.deleted == [(Bucket.AUDIO, "audio/c-fail.webm")]


def test_deletion_of_unknown_consultation_is_a_noop(session_factory) -> None:
    object_store = FakeObjectStore()
    outcome = delete_consultation_content(
        session_factory=session_factory,
        object_store=object_store,
        consultation_id="missing",
        now=NOW,
    )
    assert outcome.found is False
    assert outcome.already_deleted is False
    assert object_store.deleted == []
