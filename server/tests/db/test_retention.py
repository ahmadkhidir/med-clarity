"""Retention and deletion job policy boundaries with an injectable clock (NFR-023, 035-042)."""

from __future__ import annotations

from datetime import date, timedelta
from io import StringIO

import pytest
from sqlalchemy import func, select
from support import (
    NOW,
    FakeObjectStore,
    add_access_link,
    add_audit_event,
    add_consent,
    add_consultation,
    add_content,
    add_medicine_check,
    add_preference,
    add_recording,
)

from app.adapters.object_store import Bucket
from app.core.logging import configure_logging
from app.jobs.clock import FixedClock
from app.jobs.retention import RetentionJob
from app.models.audit import AuditEvent
from app.models.consultation import AccessLink, ConsentRecord, Consultation
from app.models.conversation import Message
from app.models.explanation import Explanation
from app.models.medicine import MedicineCheck
from app.models.preference import Preference
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import VisitSummary


def _job(session_factory, object_store: FakeObjectStore, now=NOW) -> RetentionJob:
    return RetentionJob(
        session_factory=session_factory,
        object_store=object_store,
        clock=FixedClock(now),
    )


def test_audio_purged_24_hours_after_transcript_at_exact_boundary(session_factory, session) -> None:
    for consultation_id in ("c-boundary", "c-past", "c-future"):
        add_consultation(session, consultation_id)
    add_recording(
        session, "c-boundary", "r-boundary", object_key="audio/boundary.webm", expires_at=NOW
    )
    add_recording(
        session,
        "c-past",
        "r-past",
        object_key="audio/past.webm",
        expires_at=NOW - timedelta(seconds=1),
    )
    add_recording(
        session,
        "c-future",
        "r-future",
        object_key="audio/future.webm",
        expires_at=NOW + timedelta(seconds=1),
    )
    session.commit()

    object_store = FakeObjectStore()
    result = _job(session_factory, object_store).run("audio-run-1")

    assert result.audio_objects_deleted == 2
    assert result.recording_rows_marked_deleted == 2
    assert set(object_store.deleted) == {
        (Bucket.AUDIO, "audio/boundary.webm"),
        (Bucket.AUDIO, "audio/past.webm"),
    }

    verify = session_factory()
    try:
        assert verify.get(Recording, "r-boundary").status == "deleted"
        assert verify.get(Recording, "r-past").status == "deleted"
        assert verify.get(Recording, "r-future").status == "transcribed"
        events = list(
            verify.scalars(
                select(AuditEvent).where(
                    AuditEvent.consultation_id.in_(["c-boundary", "c-past"]),
                    AuditEvent.action == "consultation_deleted",
                )
            )
        )
        assert len(events) == 2
        assert all(event.actor_role == "system" for event in events)
        assert all(event.occurred_at == NOW for event in events)
    finally:
        verify.close()

    rerun = _job(session_factory, object_store).run("audio-run-1")
    assert rerun.audio_objects_deleted == 0
    assert rerun.recording_rows_marked_deleted == 0
    assert len(object_store.deleted) == 2


def test_photo_purged_24_hours_after_extraction_and_manual_entry_kept(
    session_factory, session
) -> None:
    add_consultation(session, "c-photo", retention_expires_at=NOW + timedelta(days=14))
    add_medicine_check(
        session,
        "c-photo",
        "check-boundary",
        photo_object_key="photos/boundary.jpg",
        expires_at=NOW,
    )
    add_medicine_check(
        session,
        "c-photo",
        "check-future",
        photo_object_key="photos/future.jpg",
        expires_at=NOW + timedelta(seconds=1),
    )
    add_medicine_check(
        session,
        "c-photo",
        "check-manual",
        photo_object_key=None,
        expires_at=None,
    )
    session.commit()

    object_store = FakeObjectStore()
    result = _job(session_factory, object_store).run("photo-run-1")

    assert result.photo_objects_deleted == 1
    assert result.medicine_checks_cleared == 1
    assert object_store.deleted == [(Bucket.PHOTO, "photos/boundary.jpg")]

    verify = session_factory()
    try:
        cleared = verify.get(MedicineCheck, "check-boundary")
        assert cleared is not None
        assert cleared.photo_object_key is None
        assert cleared.expires_at == NOW
        assert verify.get(MedicineCheck, "check-future").photo_object_key == "photos/future.jpg"
        assert verify.get(MedicineCheck, "check-manual").photo_object_key is None
        events = list(
            verify.scalars(
                select(AuditEvent).where(
                    AuditEvent.target_type == "photo",
                    AuditEvent.target_id == "check-boundary",
                )
            )
        )
        assert len(events) == 1
        assert events[0].consultation_id == "c-photo"
    finally:
        verify.close()

    rerun = _job(session_factory, object_store).run("photo-run-1")
    assert rerun.photo_objects_deleted == 0
    assert rerun.medicine_checks_cleared == 0
    assert len(object_store.deleted) == 1


def test_consultation_content_and_links_purged_at_14_day_boundary(session_factory, session) -> None:
    add_consultation(
        session,
        "c-expired",
        retention_expires_at=NOW,
        follow_up_date=date(2026, 12, 20),
    )
    add_recording(
        session,
        "c-expired",
        "r-expired",
        object_key="audio/expired.webm",
        expires_at=NOW + timedelta(hours=24),
    )
    add_content(session, "c-expired", "r-expired")
    add_medicine_check(
        session,
        "c-expired",
        "m-expired",
        photo_object_key="photos/expired.jpg",
        expires_at=NOW + timedelta(hours=24),
    )
    add_access_link(session, "c-expired", "link-expired", expires_at=NOW)
    add_access_link(session, "c-expired", "link-still-live", expires_at=NOW + timedelta(days=5))

    add_consultation(
        session,
        "c-keep",
        retention_expires_at=NOW + timedelta(seconds=1),
        follow_up_date=date(2026, 12, 21),
    )
    add_recording(
        session,
        "c-keep",
        "r-keep",
        object_key="audio/keep.webm",
        expires_at=NOW + timedelta(hours=24),
    )
    add_content(session, "c-keep", "r-keep")
    add_access_link(session, "c-keep", "link-keep", expires_at=NOW + timedelta(days=5))
    session.commit()

    object_store = FakeObjectStore()
    result = _job(session_factory, object_store).run("consultation-run-1")

    assert result.consultations_deleted == 1
    assert set(object_store.deleted) == {
        (Bucket.AUDIO, "audio/expired.webm"),
        (Bucket.PHOTO, "photos/expired.jpg"),
    }

    verify = session_factory()
    try:
        expired = verify.get(Consultation, "c-expired")
        assert expired is not None
        assert expired.status == "deleted"
        assert expired.updated_at == NOW
        assert expired.follow_up_date is None
        for model in (
            Explanation,
            VisitSummary,
            Message,
            TranscriptSegment,
            MedicineCheck,
        ):
            assert (
                verify.scalar(
                    select(func.count())
                    .select_from(model)
                    .where(model.consultation_id == "c-expired")
                )
                == 0
            )
        assert verify.get(Recording, "r-expired").status == "deleted"
        assert verify.get(AccessLink, "link-expired") is None
        live_link = verify.get(AccessLink, "link-still-live")
        assert live_link is not None
        assert live_link.revoked_at == NOW

        keep = verify.get(Consultation, "c-keep")
        assert keep is not None
        assert keep.status == "ready"
        assert keep.follow_up_date == date(2026, 12, 21)
        assert verify.get(Recording, "r-keep").status == "transcribed"
        assert verify.get(TranscriptSegment, "seg-c-keep") is not None
        keep_link = verify.get(AccessLink, "link-keep")
        assert keep_link is not None
        assert keep_link.revoked_at is None
        assert (
            verify.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.target_id == "c-expired",
                    AuditEvent.action == "consultation_deleted",
                )
            )
            == 1
        )
    finally:
        verify.close()

    rerun = _job(session_factory, object_store).run("consultation-run-1")
    assert rerun.consultations_deleted == 0
    assert len(object_store.deleted) == 2


def test_revoked_consent_content_deleted_on_next_run_within_window(
    session_factory, session
) -> None:
    add_consultation(session, "c-revoked", retention_expires_at=NOW + timedelta(days=14))
    add_consent(session, "c-revoked", "consent-revoked", now=NOW, revoked_at=NOW)
    add_recording(session, "c-revoked", "r-revoked", object_key="audio/revoked.webm")
    add_content(session, "c-revoked", "r-revoked")
    add_access_link(session, "c-revoked", "link-revoked", expires_at=NOW + timedelta(days=10))

    add_consultation(session, "c-revoked-future", retention_expires_at=NOW + timedelta(days=14))
    add_consent(
        session,
        "c-revoked-future",
        "consent-future",
        now=NOW,
        revoked_at=NOW + timedelta(seconds=1),
    )
    add_recording(session, "c-revoked-future", "r-future", object_key="audio/revoked-future.webm")
    add_content(session, "c-revoked-future", "r-future")
    session.commit()

    object_store = FakeObjectStore()
    result = _job(session_factory, object_store).run("revoked-run-1")

    assert result.revoked_consent_consultations_deleted == 1
    assert object_store.deleted == [(Bucket.AUDIO, "audio/revoked.webm")]

    verify = session_factory()
    try:
        revoked = verify.get(Consultation, "c-revoked")
        assert revoked is not None
        assert revoked.status == "deleted"
        assert verify.get(TranscriptSegment, "seg-c-revoked") is None
        assert verify.get(Recording, "r-revoked").status == "deleted"
        assert verify.get(AccessLink, "link-revoked").revoked_at == NOW
        # Consent record is retained as a legal record until its 12-month policy expires.
        assert verify.get(ConsentRecord, "consent-revoked") is not None

        future = verify.get(Consultation, "c-revoked-future")
        assert future is not None
        assert future.status == "ready"
        assert verify.get(TranscriptSegment, "seg-c-revoked-future") is not None
        assert verify.get(Recording, "r-future").status == "transcribed"
    finally:
        verify.close()


def test_preference_purged_30_days_after_last_use_at_boundary(session_factory, session) -> None:
    add_preference(
        session, "pref-due", updated_at=NOW - timedelta(days=30), session_key="secret-session-key"
    )
    add_preference(
        session,
        "pref-keep",
        updated_at=NOW - timedelta(days=30) + timedelta(seconds=1),
    )
    session.commit()

    object_store = FakeObjectStore()
    result = _job(session_factory, object_store).run("preference-run-1")

    assert result.preferences_deleted == 1
    verify = session_factory()
    try:
        assert verify.get(Preference, "pref-due") is None
        assert verify.get(Preference, "pref-keep") is not None
        event = verify.scalar(
            select(AuditEvent).where(
                AuditEvent.target_type == "preference",
                AuditEvent.target_id == "pref-due",
            )
        )
        assert event is not None
        assert event.actor_role == "system"
    finally:
        verify.close()

    rerun = _job(session_factory, object_store).run("preference-run-1")
    assert rerun.preferences_deleted == 0


def test_consent_record_purged_12_months_after_creation_at_boundary(
    session_factory, session
) -> None:
    cutoff = NOW.replace(year=NOW.year - 1)
    add_consultation(session, "c-consent-due", retention_expires_at=NOW + timedelta(days=14))
    add_consultation(session, "c-consent-keep", retention_expires_at=NOW + timedelta(days=14))
    add_consent(session, "c-consent-due", "consent-due", created_at=cutoff)
    add_consent(
        session,
        "c-consent-keep",
        "consent-keep",
        created_at=cutoff + timedelta(seconds=1),
    )
    session.commit()

    object_store = FakeObjectStore()
    result = _job(session_factory, object_store).run("consent-run-1")

    assert result.consents_deleted == 1
    verify = session_factory()
    try:
        assert verify.get(ConsentRecord, "consent-due") is None
        assert verify.get(ConsentRecord, "consent-keep") is not None
        event = verify.scalar(
            select(AuditEvent).where(
                AuditEvent.target_type == "consent",
                AuditEvent.target_id == "consent-due",
            )
        )
        assert event is not None
        assert event.consultation_id == "c-consent-due"
    finally:
        verify.close()

    rerun = _job(session_factory, object_store).run("consent-run-1")
    assert rerun.consents_deleted == 0


def test_audit_events_purged_90_days_after_occurrence_at_boundary(session_factory, session) -> None:
    cutoff = NOW - timedelta(days=90)
    add_audit_event(session, "audit-due", occurred_at=cutoff)
    add_audit_event(session, "audit-keep", occurred_at=cutoff + timedelta(seconds=1))
    session.commit()

    object_store = FakeObjectStore()
    result = _job(session_factory, object_store).run("audit-run-1")

    assert result.audit_events_purged == 1
    verify = session_factory()
    try:
        assert verify.get(AuditEvent, "audit-due") is None
        assert verify.get(AuditEvent, "audit-keep") is not None
    finally:
        verify.close()


def test_access_links_purged_at_expiry_boundary(session_factory, session) -> None:
    add_consultation(session, "c-link", retention_expires_at=NOW + timedelta(days=14))
    add_access_link(session, "c-link", "link-due", expires_at=NOW)
    add_access_link(session, "c-link", "link-keep", expires_at=NOW + timedelta(seconds=1))
    session.commit()

    object_store = FakeObjectStore()
    result = _job(session_factory, object_store).run("link-run-1")

    assert result.access_links_purged == 1
    verify = session_factory()
    try:
        assert verify.get(AccessLink, "link-due") is None
        assert verify.get(AccessLink, "link-keep") is not None
    finally:
        verify.close()


def test_job_requires_idempotency_key(session_factory) -> None:
    job = _job(session_factory, FakeObjectStore())
    with pytest.raises(ValueError):
        job.run("   ")


def test_retention_job_logs_never_emit_patient_content(session_factory, session) -> None:
    add_consultation(session, "c-log", retention_expires_at=NOW)
    add_recording(session, "c-log", "r-log", object_key="audio/c-log.webm", expires_at=NOW)
    add_content(session, "c-log", "r-log")
    add_medicine_check(
        session,
        "c-log",
        "m-log",
        photo_object_key="photos/c-log.jpg",
        expires_at=NOW,
        medicine_name="SensitiveMedicineName",
    )
    add_preference(
        session,
        "pref-log",
        updated_at=NOW - timedelta(days=30),
        session_key="sensitive-session-key-value",
    )
    session.commit()

    buffer = StringIO()
    configure_logging("INFO", stream=buffer)
    try:
        result = _job(session_factory, FakeObjectStore()).run("log-run-1")
    finally:
        configure_logging("INFO")

    output = buffer.getvalue()
    assert "retention_job_completed" in output
    assert result.consultations_deleted == 1
    for sensitive_text in (
        "Take one tablet twice daily after food.",
        "Paracetamol",
        "SensitiveMedicineName",
        "sensitive-session-key-value",
        "audio/c-log.webm",
        "photos/c-log.jpg",
    ):
        assert sensitive_text not in output
