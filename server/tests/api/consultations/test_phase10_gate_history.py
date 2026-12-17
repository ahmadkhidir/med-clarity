"""Phase 10 gate acceptance tests for History (FEAT-011, C-005, C-006, C-007, NFR-021).

Gate-only chained boundaries beyond the #134/#135 unit and contract suites: one journey
across contracts (session list newest-first with a processing row, same-session restore of
the consultation, transcript, summary, explanation with citations, and explanation
audio, another session refused on every restore and on delete, then deletion after which
the row is absent and reopening returns 410); the retention boundary where a row is
visible one second before retentionExpiresAt and absent at expiry; and a failed
object-store cleanup leaving the row listed with its medicines intact. No live provider
is called: explanation audio uses a fake synthesis adapter.
"""

from __future__ import annotations

from datetime import date, timedelta

from consultation_helpers import (
    NOW,
    SECOND_SESSION_KEY,
    SESSION_KEY,
    session_headers,
    start_consultation,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.object_store import Bucket, ObjectStoreError
from app.adapters.speech_synthesis import SpeechSynthesisResult
from app.jobs.clock import FixedClock
from app.models.consultation import Consultation
from app.models.explanation import (
    Explanation,
    ExplanationCitation,
    ExplanationStatement,
)
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary

TRANSCRIPT_TEXT = "Gate transcript: take one tablet after breakfast."
SEGMENT_ID = "seg-gate-history"


class FakeObjectStore:
    """Records deletions; optionally fails so the delete-failure journey is observable."""

    def __init__(self, *, fail: bool = False) -> None:
        self.deleted: list[tuple[Bucket, str]] = []
        self.fail = fail

    def delete(self, bucket: Bucket, key: str) -> None:
        if self.fail:
            raise ObjectStoreError("AccessDenied")
        self.deleted.append((bucket, key))


class FakeSpeechSynthesis:
    """Deterministic synthesis double for the C-021 restore leg."""

    def synthesize(
        self, text: str, *, language: str, idempotency_key: str
    ) -> SpeechSynthesisResult:
        return SpeechSynthesisResult(
            audio=b"FAKE-MP3:" + text.encode("utf-8"), duration_seconds=3.25
        )


def _grant_dual_consent(client: TestClient, consultation_id: str, session_key: str) -> None:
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


def _mutate(
    session_factory: sessionmaker[Session], consultation_id: str, **changes: object
) -> None:
    with session_factory() as session:
        consultation = session.get(Consultation, consultation_id)
        assert consultation is not None
        for field, value in changes.items():
            setattr(consultation, field, value)
        session.commit()


def _seed_ready_consultation(
    client: TestClient,
    session_factory: sessionmaker[Session],
    consultation_id: str,
) -> None:
    """Seed recording, transcript, ready summary, and a cited ready explanation."""
    _grant_dual_consent(client, consultation_id, SESSION_KEY)
    recording_id = f"rec-{consultation_id}"
    with session_factory() as session:
        session.add(
            Recording(
                id=recording_id,
                consultation_id=consultation_id,
                object_key=f"audio/{consultation_id}/{recording_id}",
                duration_seconds=372,
                mime_type="audio/webm",
                size_bytes=2048,
                status="transcribed",
                rejection_reason=None,
                uploaded_at=NOW,
                expires_at=NOW + timedelta(hours=24),
            )
        )
        session.flush()
        session.add(
            TranscriptSegment(
                id=SEGMENT_ID,
                consultation_id=consultation_id,
                recording_id=recording_id,
                speaker="clinician",
                start_seconds=42.0,
                end_seconds=55.0,
                text=TRANSCRIPT_TEXT,
                confidence=0.91,
                unclear=False,
                created_at=NOW,
            )
        )
        summary = VisitSummary(
            id=f"summary-{consultation_id}",
            consultation_id=consultation_id,
            status="ready",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(summary)
        session.flush()
        for position, text in [(1, "Metformin 500 mg"), (0, "Amlodipine 5 mg")]:
            item = SummaryItem(
                id=f"item-{consultation_id}-med-{position}",
                summary_id=summary.id,
                section="medicines",
                text=text,
                position=position,
                flags=[],
                generic_name=None,
                created_at=NOW,
            )
            session.add(item)
            session.flush()
            session.add(
                SummarySource(
                    id=f"source-{consultation_id}-med-{position}",
                    summary_item_id=item.id,
                    segment_id=SEGMENT_ID,
                    quote=TRANSCRIPT_TEXT,
                )
            )
        session.add(
            SummaryItem(
                id=f"item-{consultation_id}-condition",
                summary_id=summary.id,
                section="condition",
                text="Blood pressure is high today.",
                position=0,
                flags=[],
                generic_name=None,
                created_at=NOW,
            )
        )
        explanation = Explanation(
            id=f"exp-{consultation_id}",
            consultation_id=consultation_id,
            language="en-NG",
            status="ready",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(explanation)
        session.flush()
        statement = ExplanationStatement(
            id=f"stmt-{consultation_id}",
            explanation_id=explanation.id,
            section="medicines",
            text="Take one tablet after breakfast.",
            position=0,
            created_at=NOW,
        )
        session.add(statement)
        session.flush()
        session.add(
            ExplanationCitation(
                id=f"cit-{consultation_id}",
                statement_id=statement.id,
                segment_id=SEGMENT_ID,
                medicine_reference_id=None,
                reference_field=None,
                quote=TRANSCRIPT_TEXT,
                quote_translation=None,
                quote_language="en-NG",
                created_at=NOW,
                quote_start_seconds=42.0,
            )
        )
        session.commit()
    _mutate(
        session_factory,
        consultation_id,
        status="ready",
        follow_up_date=date(2026, 12, 28),
    )


def _list_rows(client: TestClient, session_key: str = SESSION_KEY) -> list[dict[str, object]]:
    response = client.get("/consultations", headers=session_headers(session_key))
    assert response.status_code == 200, response.text
    return list(response.json()["consultations"])


def test_gate_history_journey_restore_other_session_and_delete_cannot_reopen(
    application: FastAPI,
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    """FEAT-011 chained: list, restore, foreign session refused, delete then 410."""
    application.state.object_store = FakeObjectStore()
    application.state.speech_synthesis = FakeSpeechSynthesis()

    ready_id, _token, _started = start_consultation(api_client)
    _seed_ready_consultation(api_client, session_factory, ready_id)
    clock.advance_to(NOW + timedelta(days=1))
    processing_id, _p_token, _p_started = start_consultation(api_client)
    _mutate(session_factory, processing_id, status="processing")
    other_id, _o_token, _o_started = start_consultation(
        api_client, session_key=SECOND_SESSION_KEY
    )
    _mutate(session_factory, other_id, status="ready")

    rows = _list_rows(api_client)
    assert [row["id"] for row in rows] == [processing_id, ready_id]
    assert rows[0]["status"] == "processing"
    assert rows[0]["medicines"] == []
    assert rows[1]["medicines"] == ["Amlodipine 5 mg", "Metformin 500 mg"]
    assert rows[1]["followUpDate"] == "2026-12-28"
    expected_keys = {
        "id",
        "status",
        "createdAt",
        "followUpDate",
        "retentionExpiresAt",
        "medicines",
    }
    assert all(set(row) == expected_keys for row in rows)
    assert [row["id"] for row in _list_rows(api_client, SECOND_SESSION_KEY)] == [other_id]

    restored = api_client.get(
        f"/consultations/{ready_id}", headers=session_headers(SESSION_KEY)
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "ready"

    transcript = api_client.get(
        f"/consultations/{ready_id}/transcript", headers=session_headers(SESSION_KEY)
    )
    assert transcript.status_code == 200, transcript.text
    assert [s["text"] for s in transcript.json()["segments"]] == [TRANSCRIPT_TEXT]

    summary = api_client.get(
        f"/consultations/{ready_id}/summary", headers=session_headers(SESSION_KEY)
    )
    assert summary.status_code == 200, summary.text
    medicine_texts = [
        item["text"]
        for item in summary.json()["items"]
        if item["section"] == "medicines"
    ]
    assert medicine_texts == ["Amlodipine 5 mg", "Metformin 500 mg"]

    explanation = api_client.get(
        f"/consultations/{ready_id}/explanation?language=en-NG",
        headers=session_headers(SESSION_KEY),
    )
    assert explanation.status_code == 200, explanation.text
    statements = explanation.json()["statements"]
    assert statements[0]["text"] == "Take one tablet after breakfast."
    assert statements[0]["citations"][0]["segmentId"] == SEGMENT_ID
    assert statements[0]["citations"][0]["quote"] == TRANSCRIPT_TEXT

    audio = api_client.post(
        f"/consultations/{ready_id}/explanation/audio",
        headers=session_headers(SESSION_KEY),
        json={"language": "en-NG", "part": 0},
    )
    assert audio.status_code == 200, audio.text
    assert audio.headers["content-type"] == "audio/mpeg"
    assert audio.headers["x-audio-part-index"] == "0"

    for path in (
        f"/consultations/{ready_id}",
        f"/consultations/{ready_id}/transcript",
        f"/consultations/{ready_id}/summary",
        f"/consultations/{ready_id}/explanation?language=en-NG",
    ):
        refused = api_client.get(path, headers=session_headers(SECOND_SESSION_KEY))
        assert refused.status_code == 401, path
        assert TRANSCRIPT_TEXT not in refused.text
    refused_audio = api_client.post(
        f"/consultations/{ready_id}/explanation/audio",
        headers=session_headers(SECOND_SESSION_KEY),
        json={"language": "en-NG", "part": 0},
    )
    assert refused_audio.status_code == 401
    refused_delete = api_client.delete(
        f"/consultations/{ready_id}/content",
        headers=session_headers(SECOND_SESSION_KEY),
    )
    assert refused_delete.status_code == 401
    assert ready_id in [row["id"] for row in _list_rows(api_client)]

    deleted = api_client.delete(
        f"/consultations/{ready_id}/content",
        headers=session_headers(SESSION_KEY),
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["status"] == "deleted"
    assert [row["id"] for row in _list_rows(api_client)] == [processing_id]

    reopened = api_client.get(
        f"/consultations/{ready_id}", headers=session_headers(SESSION_KEY)
    )
    assert reopened.status_code == 410
    assert TRANSCRIPT_TEXT not in reopened.text
    assert [row["id"] for row in _list_rows(api_client, SECOND_SESSION_KEY)] == [other_id]


def test_gate_retention_boundary_visible_before_expiry_absent_at_expiry(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    clock: FixedClock,
) -> None:
    """FEAT-011 retention: present one second before expiry, absent at expiry (NFR-021)."""
    consultation_id, _token, _started = start_consultation(api_client)
    expiry = NOW + timedelta(days=2)
    _mutate(session_factory, consultation_id, retention_expires_at=expiry)

    clock.advance_to(expiry - timedelta(seconds=1))
    assert [row["id"] for row in _list_rows(api_client)] == [consultation_id]

    clock.advance_to(expiry)
    assert _list_rows(api_client) == []
    gone = api_client.get(
        f"/consultations/{consultation_id}", headers=session_headers(SESSION_KEY)
    )
    assert gone.status_code == 410


def test_gate_failed_delete_cleanup_keeps_the_row_listed(
    application: FastAPI,
    api_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    """Delete failure (C-007 500) keeps the consultation in History with its medicines."""
    application.state.object_store = FakeObjectStore(fail=True)
    consultation_id, _token, _started = start_consultation(api_client)
    _seed_ready_consultation(api_client, session_factory, consultation_id)

    failed = api_client.delete(
        f"/consultations/{consultation_id}/content",
        headers=session_headers(SESSION_KEY),
    )
    assert failed.status_code == 500, failed.text

    rows = _list_rows(api_client)
    assert [row["id"] for row in rows] == [consultation_id]
    assert rows[0]["medicines"] == ["Amlodipine 5 mg", "Metformin 500 mg"]
    reopened = api_client.get(
        f"/consultations/{consultation_id}", headers=session_headers(SESSION_KEY)
    )
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "ready"
