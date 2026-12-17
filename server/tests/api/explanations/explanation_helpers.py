"""Deterministic helpers and fakes for explanation API tests (C-018, C-020)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.language_model import LanguageModelRequest
from app.jobs.clock import Clock
from app.jobs.explanation import (
    ExplanationRetryPolicy,
    ExplanationWorker,
    explanation_idempotency_key,
)
from app.models.consultation import Consultation
from app.models.explanation import (
    Explanation,
    ExplanationCitation,
    ExplanationJob,
    ExplanationStatement,
)
from app.models.medicine import MedicineReference
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
SESSION_KEY = "explanation-test-session-key-001"
SECOND_SESSION_KEY = "explanation-test-session-key-002"
SECRET_TRANSCRIPT = "PATIENT_TRANSCRIPT_EXPLANATION_SECRET_MARKER"
SECRET_QUOTE = "QUOTE_EXPLANATION_SECRET_MARKER"
SECRET_STATEMENT = "STATEMENT_EXPLANATION_SECRET_MARKER"
SECRET_REFERENCE_QUOTE = "Pain and fever"


class FakeObjectStore:
    """Minimal object-store double for deletion cleanup."""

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
        default_factory=lambda: {"schemaVersion": "visit-explanation-v1", "statements": []}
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
    recording_duration: int = 120,
) -> list[str]:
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
            duration_seconds=recording_duration,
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


def seed_medicine_reference(
    session_factory: sessionmaker[Session],
    *,
    uses: str = SECRET_REFERENCE_QUOTE,
) -> None:
    with session_factory() as session:
        if session.get(MedicineReference, "med-paracetamol") is not None:
            return
        session.add(
            MedicineReference(
                id="med-paracetamol",
                generic_name="Paracetamol",
                brand_names=["Panadol"],
                strength="500 mg",
                form="tablet",
                uses=uses,
                warnings=["Follow the label"],
                dose="As directed",
                source="NEML 2020",
                source_version="2020",
                updated_at=NOW,
            )
        )
        session.commit()


def seed_explanation(
    session_factory: sessionmaker[Session],
    consultation_id: str,
    *,
    language: str = "en-NG",
    status: str = "ready",
    explanation_id: str | None = None,
    statements: list[dict[str, object]] | None = None,
) -> str:
    explanation_id = explanation_id or f"exp-{consultation_id}-{language}"
    with session_factory() as session:
        explanation = Explanation(
            id=explanation_id,
            consultation_id=consultation_id,
            language=language,
            status=status,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(explanation)
        session.flush()
        for statement_index, statement_spec in enumerate(statements or []):
            statement_id = str(
                statement_spec.get("id", f"stmt-{explanation_id}-{statement_index}")
            )
            session.add(
                ExplanationStatement(
                    id=statement_id,
                    explanation_id=explanation_id,
                    section=str(statement_spec["section"]),
                    text=str(statement_spec["text"]),
                    position=int(statement_spec.get("position", 0)),
                    created_at=NOW,
                )
            )
            session.flush()
            for citation_index, citation_spec in enumerate(
                statement_spec.get("citations", [])
            ):
                segment_id = citation_spec.get("segmentId")
                is_transcript = segment_id is not None
                session.add(
                    ExplanationCitation(
                        id=str(
                            citation_spec.get(
                                "id",
                                f"cit-{statement_id}-{citation_index}",
                            )
                        ),
                        statement_id=statement_id,
                        segment_id=str(segment_id) if is_transcript else None,
                        medicine_reference_id=(
                            None
                            if is_transcript
                            else str(citation_spec["medicineReferenceId"])
                        ),
                        reference_field=(
                            None
                            if is_transcript
                            else str(citation_spec["referenceField"])
                        ),
                        quote=str(citation_spec["quote"]),
                        quote_translation=(
                            str(citation_spec["quoteTranslation"])
                            if citation_spec.get("quoteTranslation") is not None
                            else None
                        ),
                        quote_language=(
                            str(
                                citation_spec.get(
                                    "quoteLanguage",
                                    "en-NG" if is_transcript else None,
                                )
                            )
                            if citation_spec.get(
                                "quoteLanguage",
                                "en-NG" if is_transcript else None,
                            )
                            is not None
                            else None
                        ),
                        created_at=NOW,
                        quote_start_seconds=(
                            float(citation_spec.get("quoteStartSeconds", 0.0))
                            if is_transcript
                            else None
                        ),
                    )
                )
        session.commit()
    return explanation_id


def seed_failed_explanation(
    session_factory: sessionmaker[Session],
    consultation_id: str,
    *,
    job_status: str = "dead_letter",
    error_code: str = "timeout",
    explanation_status: str = "failed",
    consultation_status: str = "failed",
) -> str:
    explanation_id = f"exp-{consultation_id}-en-NG"
    key = explanation_idempotency_key(consultation_id)
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        consultation.status = consultation_status
        consultation.updated_at = NOW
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
            ExplanationJob(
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
    return explanation_id


def build_explanation_worker(
    session_factory: sessionmaker[Session],
    adapter: ScriptedLanguageModel,
    clock: Clock,
) -> ExplanationWorker:
    return ExplanationWorker(
        session_factory=session_factory,
        language_model=adapter,
        clock=clock,
        policy=ExplanationRetryPolicy(
            max_attempts=3,
            base_backoff_seconds=5.0,
            max_backoff_seconds=300.0,
        ),
    )


def load_explanation(
    session_factory: sessionmaker[Session],
    consultation_id: str,
    *,
    language: str = "en-NG",
) -> Explanation | None:
    with session_factory() as session:
        return session.scalar(
            select(Explanation).where(
                Explanation.consultation_id == consultation_id,
                Explanation.language == language,
            )
        )


def load_explanation_job(
    session_factory: sessionmaker[Session],
    consultation_id: str,
) -> ExplanationJob | None:
    with session_factory() as session:
        return session.scalar(
            select(ExplanationJob).where(
                ExplanationJob.idempotency_key
                == explanation_idempotency_key(consultation_id)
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
        return int(session.scalar(select(func.count()).select_from(model)) or 0)


def assert_error_envelope(body: dict[str, object], correlation_id: str, code: str) -> None:
    error = body["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    assert set(error) <= {"code", "message", "correlationId", "retryable"}
