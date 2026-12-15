"""Deterministic helpers and fakes for the consent/access API tests."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.object_store import Bucket
from app.models.consultation import AccessLink, ConsentRecord, Consultation
from app.models.conversation import Message, MessageCitation
from app.models.explanation import Explanation, ExplanationCitation, ExplanationStatement
from app.models.medicine import MedicineCheck
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
SESSION_KEY = "browser-session-key-001"
SECOND_SESSION_KEY = "browser-session-key-002"
CONTENT_MARKER = "PATIENT_TRANSCRIPT_SECRET_MARKER"
PHOTO_MARKER = "PRESCRIPTION_PHOTO_SECRET_MARKER"


class FakeObjectStore:
    """In-memory object-store double recording idempotent deletes and optional failures."""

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


def session_headers(session_key: str = SESSION_KEY) -> dict[str, str]:
    return {"X-Session-Key": session_key}


def bearer_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def start_consultation(
    client: TestClient,
    *,
    session_key: str = SESSION_KEY,
    correlation_id: str | None = None,
) -> tuple[str, str]:
    headers = session_headers(session_key)
    if correlation_id is not None:
        headers["X-Correlation-ID"] = correlation_id
    response = client.post("/consultations/start", headers=headers)
    assert response.status_code == 201, response.text
    body = response.json()
    return str(body["consultation"]["id"]), str(body["accessToken"])


def grant_dual_consent(
    client: TestClient,
    consultation_id: str,
    *,
    session_key: str = SESSION_KEY,
    method: str = "screen",
) -> dict[str, object]:
    headers = session_headers(session_key)
    patient = client.post(
        f"/consultations/{consultation_id}/consent/patient", headers=headers
    )
    assert patient.status_code == 200, patient.text
    clinician = client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=headers,
        json={"approved": True, "method": method},
    )
    assert clinician.status_code == 200, clinician.text
    return dict(clinician.json())


def seed_recorded_content(
    session_factory: sessionmaker[Session],
    consultation_id: str,
    *,
    consultation_status: str = "ready",
    audio_key: str | None = "audio/consultation-secret.webm",
    photo_key: str | None = "photos/prescription-secret.jpg",
) -> None:
    """Attach recording, transcript, summary, explanation, message, and photo rows."""
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = consultation_status
        consultation.updated_at = NOW
        recording: Recording | None = None
        if audio_key is not None:
            recording = Recording(
                id=f"rec-{consultation_id}",
                consultation_id=consultation_id,
                object_key=audio_key,
                duration_seconds=120,
                mime_type="audio/webm",
                size_bytes=2048,
                status="transcribed",
                rejection_reason=None,
                uploaded_at=NOW,
                expires_at=NOW.replace(hour=23),
            )
            session.add(recording)
            session.flush()
        if recording is not None:
            segment = TranscriptSegment(
                id=f"seg-{consultation_id}",
                consultation_id=consultation_id,
                recording_id=recording.id,
                speaker="clinician",
                start_seconds=0.0,
                end_seconds=42.0,
                text=CONTENT_MARKER,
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
                text=CONTENT_MARKER,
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
                text=CONTENT_MARKER,
                position=0,
                created_at=NOW,
            )
            statement = ExplanationStatement(
                id=f"stmt-{consultation_id}",
                explanation_id=explanation.id,
                section="medicines",
                text=CONTENT_MARKER,
                position=0,
                created_at=NOW,
            )
            session.add_all([item, statement])
            session.flush()

            session.add_all(
                [
                    SummarySource(
                        id=f"src-{consultation_id}",
                        summary_item_id=item.id,
                        segment_id=segment.id,
                        quote=CONTENT_MARKER,
                    ),
                    ExplanationCitation(
                        id=f"expc-{consultation_id}",
                        statement_id=statement.id,
                        segment_id=segment.id,
                        medicine_reference_id=None,
                        reference_field=None,
                        quote=CONTENT_MARKER,
                        quote_translation=None,
                        quote_language="en-NG",
                        created_at=NOW,
                        quote_start_seconds=0.0,
                    ),
                    MessageCitation(
                        id=f"msgc-{consultation_id}",
                        message_id=message.id,
                        segment_id=segment.id,
                        medicine_reference_id=None,
                        reference_field=None,
                        quote=CONTENT_MARKER,
                        created_at=NOW,
                        quote_start_seconds=0.0,
                    ),
                ]
            )
        if photo_key is not None:
            session.add(
                MedicineCheck(
                    id=f"check-{consultation_id}",
                    consultation_id=consultation_id,
                    belongs_to_consultation=True,
                    photo_object_key=photo_key,
                    medicine_name="Paracetamol",
                    strength="500 mg",
                    printed_dose="1 tablet twice daily",
                    confidence=0.9,
                    status="pending",
                    medicine_reference_id=None,
                    uploaded_at=NOW,
                    expires_at=NOW.replace(hour=23),
                    confirmed_at=None,
                )
            )
        session.commit()


def load_link(session: Session, consultation_id: str) -> AccessLink:
    link = session.scalar(
        select(AccessLink).where(AccessLink.consultation_id == consultation_id)
    )
    assert link is not None
    return link


def load_consent(session: Session, consultation_id: str) -> ConsentRecord | None:
    return session.scalar(
        select(ConsentRecord).where(ConsentRecord.consultation_id == consultation_id)
    )
