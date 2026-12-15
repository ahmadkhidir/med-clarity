"""Fixture builders and deterministic fakes shared by the database test modules."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy.orm import Session

from app.adapters.object_store import Bucket
from app.models.audit import AuditEvent
from app.models.consultation import AccessLink, ConsentRecord, Consultation
from app.models.conversation import Message, MessageCitation
from app.models.explanation import Explanation, ExplanationCitation, ExplanationStatement
from app.models.medicine import MedicineCheck, MedicineReference
from app.models.preference import Preference
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


class FakeObjectStore:
    """Deterministic in-memory object-store double that records deletes and can fail once."""

    def __init__(self) -> None:
        self.deleted: list[tuple[Bucket, str]] = []
        self.fail_on_key: str | None = None

    def presigned_put_url(
        self,
        bucket: Bucket,
        key: str,
        content_type: str,
        expires_in: int = 900,
    ) -> str:
        return f"put://{bucket.value}/{key}?expires={expires_in}&type={content_type}"

    def presigned_get_url(self, bucket: Bucket, key: str, expires_in: int = 900) -> str:
        return f"get://{bucket.value}/{key}?expires={expires_in}"

    def put_bytes(self, bucket: Bucket, key: str, data: bytes, content_type: str) -> None:
        _ = (bucket, key, data, content_type)

    def get_bytes(self, bucket: Bucket, key: str) -> bytes:
        _ = (bucket, key)
        return b""

    def delete(self, bucket: Bucket, key: str) -> None:
        if self.fail_on_key == key:
            raise RuntimeError("simulated object-store failure")
        self.deleted.append((bucket, key))


def add_consultation(
    session: Session,
    consultation_id: str,
    *,
    now: datetime = NOW,
    retention_expires_at: datetime | None = None,
    status: str = "ready",
    follow_up_date: date | None = None,
) -> Consultation:
    consultation = Consultation(
        id=consultation_id,
        status=status,
        created_at=now,
        updated_at=now,
        follow_up_date=follow_up_date,
        retention_expires_at=retention_expires_at or now + timedelta(days=14),
    )
    session.add(consultation)
    session.flush()
    return consultation


def add_consent(
    session: Session,
    consultation_id: str,
    consent_id: str,
    *,
    now: datetime = NOW,
    created_at: datetime | None = None,
    revoked_at: datetime | None = None,
) -> ConsentRecord:
    record = ConsentRecord(
        id=consent_id,
        consultation_id=consultation_id,
        patient_consented=True,
        clinician_consented=True,
        patient_consented_at=created_at or now,
        clinician_consented_at=created_at or now,
        consent_method="screen",
        declined_at=None,
        revoked_at=revoked_at,
        created_at=created_at or now,
    )
    session.add(record)
    session.flush()
    return record


def add_access_link(
    session: Session,
    consultation_id: str,
    link_id: str,
    *,
    expires_at: datetime | None = None,
    revoked_at: datetime | None = None,
    now: datetime = NOW,
) -> AccessLink:
    link = AccessLink(
        id=link_id,
        consultation_id=consultation_id,
        token_hash="hash-" + link_id,
        expires_at=expires_at or now + timedelta(days=14),
        revoked_at=revoked_at,
        created_at=now,
    )
    session.add(link)
    session.flush()
    return link


def add_recording(
    session: Session,
    consultation_id: str,
    recording_id: str,
    *,
    object_key: str = "audio/consultation.webm",
    expires_at: datetime | None = None,
    status: str = "transcribed",
    now: datetime = NOW,
) -> Recording:
    recording = Recording(
        id=recording_id,
        consultation_id=consultation_id,
        object_key=object_key,
        duration_seconds=120,
        mime_type="audio/webm",
        size_bytes=2048,
        status=status,
        rejection_reason=None,
        uploaded_at=now,
        expires_at=expires_at or now + timedelta(hours=24),
    )
    session.add(recording)
    session.flush()
    return recording


def add_medicine_reference(session: Session, reference_id: str = "med-1") -> MedicineReference:
    reference = MedicineReference(
        id=reference_id,
        generic_name="Paracetamol",
        brand_names=["Panadol"],
        strength="500 mg",
        form="tablet",
        uses="Pain and fever",
        warnings=["Do not exceed stated dose"],
        dose="1 tablet every 6 hours",
        source="NEML 2020",
        source_version="2020",
        updated_at=NOW,
    )
    session.add(reference)
    session.flush()
    return reference


def add_medicine_check(
    session: Session,
    consultation_id: str,
    check_id: str,
    *,
    photo_object_key: str | None = "photos/prescription.jpg",
    expires_at: datetime | None = None,
    status: str = "pending",
    medicine_name: str = "Paracetamol",
    now: datetime = NOW,
) -> MedicineCheck:
    check = MedicineCheck(
        id=check_id,
        consultation_id=consultation_id,
        belongs_to_consultation=True,
        photo_object_key=photo_object_key,
        medicine_name=medicine_name,
        strength="500 mg",
        printed_dose="1 tablet twice daily",
        confidence=0.9 if photo_object_key else None,
        status=status,
        medicine_reference_id=None,
        uploaded_at=now,
        expires_at=expires_at
        if expires_at is not None
        else (now + timedelta(hours=24) if photo_object_key else None),
        confirmed_at=None,
    )
    session.add(check)
    session.flush()
    return check


def add_content(session: Session, consultation_id: str, recording_id: str) -> None:
    """Insert transcript, summary, explanation, and conversation rows with citations."""
    segment = TranscriptSegment(
        id=f"seg-{consultation_id}",
        consultation_id=consultation_id,
        recording_id=recording_id,
        speaker="clinician",
        start_seconds=0.0,
        end_seconds=42.0,
        text="Take one tablet twice daily after food.",
        confidence=0.94,
        unclear=False,
        created_at=NOW,
    )
    summary = VisitSummary(
        id=f"sum-{consultation_id}",
        consultation_id=consultation_id,
        status="ready",
        created_at=NOW,
        updated_at=NOW,
    )
    explanation = Explanation(
        id=f"exp-{consultation_id}",
        consultation_id=consultation_id,
        language="en-NG",
        status="ready",
        created_at=NOW,
        updated_at=NOW,
    )
    message = Message(
        id=f"msg-{consultation_id}",
        consultation_id=consultation_id,
        role="agent",
        kind="answer",
        text="Take the medicine after food.",
        language="en-NG",
        classification="answerable",
        reason="Grounded in the visit instructions.",
        next_step="Follow the dose on the summary.",
        created_at=NOW,
    )
    session.add_all([segment, summary, explanation, message])
    session.flush()

    item = SummaryItem(
        id=f"item-{consultation_id}",
        summary_id=summary.id,
        section="medicines",
        text="Paracetamol 500 mg twice daily",
        position=0,
        created_at=NOW,
    )
    statement = ExplanationStatement(
        id=f"stmt-{consultation_id}",
        explanation_id=explanation.id,
        section="medicines",
        text="The doctor asked you to take paracetamol twice a day.",
        position=0,
        created_at=NOW,
    )
    session.add_all([item, statement])
    session.flush()

    source = SummarySource(
        id=f"src-{consultation_id}",
        summary_item_id=item.id,
        segment_id=segment.id,
        quote="Take one tablet twice daily after food.",
    )
    exp_citation = ExplanationCitation(
        id=f"expc-{consultation_id}",
        statement_id=statement.id,
        segment_id=segment.id,
        medicine_reference_id=None,
        reference_field=None,
        quote="Take one tablet twice daily after food.",
        quote_translation=None,
        quote_language="en-NG",
        created_at=NOW,
        quote_start_seconds=0.0,
    )
    message_citation = MessageCitation(
        id=f"msgc-{consultation_id}",
        message_id=message.id,
        segment_id=segment.id,
        medicine_reference_id=None,
        reference_field=None,
        quote="Take one tablet twice daily after food.",
        created_at=NOW,
        quote_start_seconds=0.0,
    )
    session.add_all([source, exp_citation, message_citation])
    session.flush()


def add_preference(
    session: Session,
    preference_id: str,
    *,
    updated_at: datetime = NOW,
    session_key: str = "browser-session-key",
) -> Preference:
    preference = Preference(
        id=preference_id,
        session_key=session_key,
        language="en-NG",
        text_size="default",
        high_contrast=False,
        autoplay=False,
        reduce_motion=False,
        updated_at=updated_at,
    )
    session.add(preference)
    session.flush()
    return preference


def add_audit_event(
    session: Session,
    event_id: str,
    *,
    occurred_at: datetime = NOW,
    consultation_id: str | None = None,
    actor_role: str = "system",
    action: str = "consultation_deleted",
    target_type: str = "consultation",
    target_id: str = "target-1",
) -> AuditEvent:
    event = AuditEvent(
        id=event_id,
        consultation_id=consultation_id,
        actor_role=actor_role,
        action=action,
        target_type=target_type,
        target_id=target_id,
        occurred_at=occurred_at,
    )
    session.add(event)
    session.flush()
    return event
