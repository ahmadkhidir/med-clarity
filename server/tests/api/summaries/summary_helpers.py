"""Deterministic helpers and fakes for visit summary API tests (C-017, C-028)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.language_model import LanguageModelRequest
from app.jobs.clock import Clock
from app.jobs.extraction import (
    ExtractionRetryPolicy,
    ExtractionWorker,
    visit_extraction_idempotency_key,
)
from app.models.consultation import ConsentRecord, Consultation
from app.models.extraction import VisitExtractionJob
from app.models.medicine import MedicineReference
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
SESSION_KEY = "summary-test-session-key-001"
SECOND_SESSION_KEY = "summary-test-session-key-002"
SECRET_TRANSCRIPT = "PATIENT_TRANSCRIPT_SUMMARY_SECRET_MARKER"
SECRET_QUOTE = "QUOTE_SUMMARY_SECRET_MARKER"
SECRET_ITEM_TEXT = "ITEM_SUMMARY_SECRET_MARKER"


class FakeObjectStore:
    """Minimal object-store double for revocation cleanup in API tests."""

    def __init__(self) -> None:
        self.deleted: list[tuple[object, str]] = []

    def delete(self, bucket: object, key: str) -> None:
        self.deleted.append((bucket, key))


@dataclass
class ScriptedLanguageModel:
    results: list[object] = field(default_factory=list)
    requests: list[LanguageModelRequest] = field(default_factory=list)
    on_call: object | None = None

    def queue(self, result: object) -> None:
        self.results.append(result)

    def generate(self, request: LanguageModelRequest) -> dict[str, object]:
        self.requests.append(request)
        if callable(self.on_call):
            self.on_call()
        if not self.results:
            return {"schemaVersion": "visit-extraction-v1", "items": []}
        result = self.results.pop(0)
        if isinstance(result, BaseException):
            raise result
        assert isinstance(result, dict)
        return result


def session_headers(session_key: str = SESSION_KEY) -> dict[str, str]:
    return {"X-Session-Key": session_key}


def bearer_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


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


def seed_transcript(
    session_factory: sessionmaker[Session],
    consultation_id: str,
    *,
    segments: list[dict[str, object]] | None = None,
    consultation_status: str = "ready",
) -> list[str]:
    """Seed a transcribed recording and speaker-labelled transcript segments."""
    rows = segments or [
        {
            "id": f"seg-{consultation_id}-1",
            "text": SECRET_TRANSCRIPT,
            "start_seconds": 0.0,
            "end_seconds": 2.0,
            "speaker": "clinician",
            "confidence": 0.95,
            "unclear": False,
        }
    ]
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = consultation_status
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
        for segment in rows:
            session.add(
                TranscriptSegment(
                    id=str(segment["id"]),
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
        session.commit()
    return [str(segment["id"]) for segment in rows]


def seed_summary(
    session_factory: sessionmaker[Session],
    consultation_id: str,
    *,
    status: str = "ready",
    items: list[dict[str, object]] | None = None,
) -> str:
    """Seed a VisitSummary with optional items and sources."""
    summary_id = f"sum-{consultation_id}"
    with session_factory() as session:
        summary = VisitSummary(
            id=summary_id,
            consultation_id=consultation_id,
            status=status,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(summary)
        session.flush()
        for index, item_spec in enumerate(items or []):
            item_id = str(item_spec.get("id", f"item-{consultation_id}-{index}"))
            item = SummaryItem(
                id=item_id,
                summary_id=summary_id,
                section=str(item_spec["section"]),
                text=str(item_spec["text"]),
                position=int(item_spec.get("position", 0)),
                flags=list(item_spec.get("flags", [])),
                generic_name=item_spec.get("genericName"),
                created_at=NOW,
            )
            session.add(item)
            session.flush()
            for source_index, source_spec in enumerate(item_spec.get("sources", [])):
                session.add(
                    SummarySource(
                        id=str(
                            source_spec.get(
                                "id", f"src-{item_id}-{source_index}"
                            )
                        ),
                        summary_item_id=item_id,
                        segment_id=str(source_spec["segmentId"]),
                        quote=str(source_spec["quote"]),
                    )
                )
        session.commit()
    return summary_id


def seed_failed_extraction(
    session_factory: sessionmaker[Session],
    consultation_id: str,
    *,
    job_status: str = "dead_letter",
    error_code: str = "timeout",
) -> str:
    """Seed a failed VisitSummary and its terminal extraction job."""
    summary_id = f"sum-{consultation_id}"
    key = visit_extraction_idempotency_key(consultation_id)
    with session_factory() as session:
        session.add(
            VisitSummary(
                id=summary_id,
                consultation_id=consultation_id,
                status="failed",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.flush()
        session.add(
            VisitExtractionJob(
                id=f"job-{consultation_id}",
                consultation_id=consultation_id,
                recording_id=None,
                idempotency_key=key,
                status=job_status,
                attempts=3,
                next_attempt_at=NOW,
                lease_expires_at=None,
                last_error_code=error_code,
                outcome=None,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.commit()
    return summary_id


def seed_medicine_reference(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as session:
        session.add(
            MedicineReference(
                id="med-paracetamol",
                generic_name="Paracetamol",
                brand_names=["Panadol"],
                strength="500 mg",
                form="tablet",
                uses="Pain and fever",
                warnings=["Follow the label"],
                dose="As directed",
                source="NEML 2020",
                source_version="2020",
                updated_at=NOW,
            )
        )
        session.commit()


def build_extraction_worker(
    session_factory: sessionmaker[Session],
    adapter: ScriptedLanguageModel,
    clock: Clock,
) -> ExtractionWorker:
    return ExtractionWorker(
        session_factory=session_factory,
        language_model=adapter,
        clock=clock,
        policy=ExtractionRetryPolicy(
            max_attempts=3,
            base_backoff_seconds=5.0,
            max_backoff_seconds=300.0,
        ),
    )


def load_extraction_job(
    session_factory: sessionmaker[Session], consultation_id: str
) -> VisitExtractionJob | None:
    with session_factory() as session:
        return session.scalar(
            select(VisitExtractionJob).where(
                VisitExtractionJob.idempotency_key
                == visit_extraction_idempotency_key(consultation_id)
            )
        )


def load_summary(
    session_factory: sessionmaker[Session], consultation_id: str
) -> VisitSummary | None:
    with session_factory() as session:
        return session.scalar(
            select(VisitSummary).where(VisitSummary.consultation_id == consultation_id)
        )


def count_rows(session_factory: sessionmaker[Session], model: type[object]) -> int:
    with session_factory() as session:
        return int(
            session.scalar(select(func.count()).select_from(model)) or 0
        )


def count_consent_rows(
    session_factory: sessionmaker[Session], consultation_id: str
) -> int:
    with session_factory() as session:
        return int(
            session.scalar(
                select(func.count())
                .select_from(ConsentRecord)
                .where(ConsentRecord.consultation_id == consultation_id)
            )
            or 0
        )


def assert_error_envelope(body: dict[str, object], correlation_id: str, code: str) -> None:
    error = body["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    assert set(error) <= {"code", "message", "correlationId", "retryable"}
