"""Deterministic helpers and fakes for follow-up API tests (C-022, C-023)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.language_model import LanguageModelRequest
from app.models.consultation import Consultation
from app.models.conversation import Message, MessageCitation
from app.models.explanation import (
    Explanation,
    ExplanationStatement,
)
from app.models.medicine import MedicineReference
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
SESSION_KEY = "followup-test-session-key-001"
SECRET_QUESTION = "QUESTION_FOLLOWUP_SECRET_MARKER"
SECRET_ANSWER = "ANSWER_FOLLOWUP_SECRET_MARKER"
SECRET_TRANSCRIPT = "CLINICIAN_SAID_TAKE_PARACETAMOL_TWICE_DAILY"
SECRET_REFERENCE_USES = "Pain and fever"


class FakeObjectStore:
    """Minimal object-store double for consent withdrawal cleanup."""

    def __init__(self) -> None:
        self.deleted: list[tuple[object, str]] = []

    def delete(self, bucket: object, key: str) -> None:
        self.deleted.append((bucket, key))


@dataclass
class ScriptedLanguageModel:
    results: list[object] = field(default_factory=list)
    requests: list[LanguageModelRequest] = field(default_factory=list)
    on_call: object | None = None
    default_output: dict[str, object] = field(
        default_factory=lambda: {
            "schemaVersion": "follow-up-answer-v1",
            "classification": "unclear",
            "text": "",
            "escalationCategory": "not_in_visit",
            "citations": [],
        }
    )

    def queue(self, result: object) -> None:
        self.results.append(result)

    def generate(self, request: LanguageModelRequest) -> dict[str, object]:
        self.requests.append(request)
        if callable(self.on_call):
            self.on_call()
        if not self.results:
            return dict(self.default_output)
        result = self.results.pop(0)
        if isinstance(result, BaseException):
            raise result
        assert isinstance(result, dict)
        return result


def session_headers(session_key: str = SESSION_KEY) -> dict[str, str]:
    return {"X-Session-Key": session_key}


def bearer_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def ask_headers(
    request_token: str = "req-token-1",
    *,
    session_key: str = SESSION_KEY,
) -> dict[str, str]:
    headers = session_headers(session_key)
    headers["X-Request-Token"] = request_token
    return headers


def bearer_ask_headers(
    token: str, request_token: str = "req-token-1"
) -> dict[str, str]:
    headers = bearer_headers(token)
    headers["X-Request-Token"] = request_token
    return headers


def start_consultation(
    client: TestClient,
    *,
    session_key: str = SESSION_KEY,
) -> tuple[str, str]:
    response = client.post(
        "/consultations/start", headers=session_headers(session_key)
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return str(body["consultation"]["id"]), str(body["accessToken"])


def grant_dual_consent(
    client: TestClient,
    consultation_id: str,
    *,
    session_key: str = SESSION_KEY,
) -> None:
    headers = session_headers(session_key)
    patient = client.post(
        f"/consultations/{consultation_id}/consent/patient", headers=headers
    )
    assert patient.status_code == 200, patient.text
    clinician = client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=headers,
        json={"approved": True, "method": "screen"},
    )
    assert clinician.status_code == 200, clinician.text


def seed_medicine_reference(
    session_factory: sessionmaker[Session],
    *,
    reference_id: str = "med-paracetamol",
    generic_name: str = "Paracetamol",
    brand_names: list[str] | None = None,
    uses: str = SECRET_REFERENCE_USES,
    warnings: list[str] | None = None,
    dose: str = "500 mg every 6 hours",
) -> None:
    with session_factory() as session:
        if session.get(MedicineReference, reference_id) is not None:
            return
        session.add(
            MedicineReference(
                id=reference_id,
                generic_name=generic_name,
                brand_names=brand_names or ["Panadol"],
                strength="500 mg",
                form="tablet",
                uses=uses,
                warnings=warnings or ["Follow the label"],
                dose=dose,
                source="NEML 2020",
                source_version="2020",
                updated_at=NOW,
            )
        )
        session.commit()


def seed_visit(
    session_factory: sessionmaker[Session],
    consultation_id: str,
    *,
    segments: list[dict[str, object]] | None = None,
    summary_status: str = "ready",
    summary_items: list[dict[str, object]] | None = None,
    include_summary: bool = True,
    explanation_status: str = "ready",
    include_explanation: bool = True,
    medicine_reference: bool = True,
) -> dict[str, object]:
    """Seed a consultation visit with transcript, summary, explanation, and reference data."""
    if medicine_reference:
        seed_medicine_reference(session_factory)
    segment_specs = segments or [
        {
            "id": f"seg-{consultation_id}-1",
            "text": SECRET_TRANSCRIPT,
            "start_seconds": 4.0,
            "end_seconds": 8.0,
            "speaker": "clinician",
            "confidence": 0.95,
            "unclear": False,
        }
    ]
    item_specs = summary_items
    if item_specs is None:
        item_specs = [
            {
                "id": f"item-{consultation_id}-med",
                "section": "medicines",
                "text": "Paracetamol 500 mg twice daily",
                "flags": [],
                "genericName": "Paracetamol",
                "sources": [
                    {"segmentId": segment_specs[0]["id"], "quote": segment_specs[0]["text"]}
                ],
            }
        ]
    segment_ids: list[str] = []
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = "ready"
        consultation.updated_at = NOW
        recording = Recording(
            id=f"rec-{consultation_id}",
            consultation_id=consultation_id,
            object_key=f"audio/{consultation_id}/recording.webm",
            duration_seconds=120,
            mime_type="audio/webm",
            size_bytes=2048,
            status="transcribed",
            rejection_reason=None,
            uploaded_at=NOW,
            expires_at=NOW + timedelta(hours=24),
        )
        session.add(recording)
        session.flush()
        for segment in segment_specs:
            segment_id = str(segment["id"])
            segment_ids.append(segment_id)
            session.add(
                TranscriptSegment(
                    id=segment_id,
                    consultation_id=consultation_id,
                    recording_id=recording.id,
                    speaker=str(segment.get("speaker", "clinician")),
                    start_seconds=float(segment.get("start_seconds", 0.0)),
                    end_seconds=float(segment.get("end_seconds", 2.0)),
                    text=str(segment["text"]),
                    confidence=float(segment.get("confidence", 0.95)),
                    unclear=bool(segment.get("unclear", False)),
                    created_at=NOW,
                )
            )
        summary_id = f"sum-{consultation_id}"
        if include_summary:
            session.add(
                VisitSummary(
                    id=summary_id,
                    consultation_id=consultation_id,
                    status=summary_status,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            session.flush()
            for index, item_spec in enumerate(item_specs):
                item_id = str(item_spec.get("id", f"item-{consultation_id}-{index}"))
                session.add(
                    SummaryItem(
                        id=item_id,
                        summary_id=summary_id,
                        section=str(item_spec["section"]),
                        text=str(item_spec["text"]),
                        position=int(item_spec.get("position", index)),
                        flags=list(item_spec.get("flags", [])),
                        generic_name=item_spec.get("genericName"),
                        created_at=NOW,
                    )
                )
                session.flush()
                for source_index, source_spec in enumerate(item_spec.get("sources", [])):
                    session.add(
                        SummarySource(
                            id=f"src-{item_id}-{source_index}",
                            summary_item_id=item_id,
                            segment_id=str(source_spec["segmentId"]),
                            quote=str(source_spec["quote"]),
                        )
                    )
            explanation_id = f"exp-{consultation_id}-en-NG"
            if include_explanation:
                session.add(
                    Explanation(
                        id=explanation_id,
                        consultation_id=consultation_id,
                        language="en-NG",
                        status=explanation_status,
                        created_at=NOW,
                        updated_at=NOW,
                    )
                )
                session.flush()
                session.add(
                    ExplanationStatement(
                        id=f"stmt-{consultation_id}-1",
                        explanation_id=explanation_id,
                        section="medicines",
                        text="Take Paracetamol 500 mg twice daily.",
                        position=0,
                        created_at=NOW,
                    )
                )
        session.commit()
    return {
        "segment_ids": segment_ids,
        "summary_id": f"sum-{consultation_id}",
        "item_ids": [
            str(item.get("id", f"item-{consultation_id}-{index}"))
            for index, item in enumerate(item_specs)
        ],
    }


def seed_message(
    session_factory: sessionmaker[Session],
    consultation_id: str,
    *,
    message_id: str,
    role: str,
    kind: str,
    text: str,
    created_at: datetime,
    classification: str | None = None,
    reason: str | None = None,
    next_step: str | None = None,
    citations: list[dict[str, object]] | None = None,
) -> None:
    with session_factory() as session:
        session.add(
            Message(
                id=message_id,
                consultation_id=consultation_id,
                role=role,
                kind=kind,
                text=text,
                language="en-NG",
                classification=classification,
                reason=reason,
                next_step=next_step,
                created_at=created_at,
            )
        )
        session.flush()
        for index, citation_spec in enumerate(citations or []):
            segment_id = citation_spec.get("segmentId")
            is_transcript = segment_id is not None
            session.add(
                MessageCitation(
                    id=f"cit-{message_id}-{index}",
                    message_id=message_id,
                    segment_id=str(segment_id) if is_transcript else None,
                    medicine_reference_id=(
                        None
                        if is_transcript
                        else str(citation_spec["medicineReferenceId"])
                    ),
                    reference_field=(
                        None if is_transcript else str(citation_spec["referenceField"])
                    ),
                    quote=str(citation_spec["quote"]),
                    quote_translation=citation_spec.get("quoteTranslation"),
                    quote_language="en-NG" if is_transcript else None,
                    created_at=created_at,
                    quote_start_seconds=(
                        float(citation_spec.get("quoteStartSeconds", 0.0))
                        if is_transcript
                        else None
                    ),
                )
            )
        session.commit()


def count_rows(session_factory: sessionmaker[Session], model: type[object]) -> int:
    with session_factory() as session:
        return int(session.scalar(select(func.count()).select_from(model)) or 0)


def load_messages(
    session_factory: sessionmaker[Session], consultation_id: str
) -> list[Message]:
    with session_factory() as session:
        return list(
            session.scalars(
                select(Message)
                .where(Message.consultation_id == consultation_id)
                .order_by(Message.created_at.asc(), Message.id.asc())
            )
        )


def assert_error_envelope(body: dict[str, object], correlation_id: str) -> None:
    error = body["error"]
    assert isinstance(error, dict)
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error["code"], str) and error["code"]
    assert set(error) <= {"code", "message", "correlationId", "retryable"}
