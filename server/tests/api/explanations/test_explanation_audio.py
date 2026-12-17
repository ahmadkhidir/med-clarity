"""C-021 explanation audio tests (FEAT-008, NFR-006, NFR-029).

The fake pinned speech-synthesis provider returns queued MP3 bytes only; no test calls a live
provider. Cases cover ordered whole-sentence parts, generate-or-fetch caching, no-voice
languages, lifecycle gates, and provider failure leaving the explanation text intact.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from io import StringIO

import pytest
from explanation_helpers import (
    NOW,
    SECOND_SESSION_KEY,
    assert_error_envelope,
    grant_dual_consent,
    seed_explanation,
    seed_transcript,
    session_headers,
    start_consultation,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.speech_synthesis import (
    SpeechSynthesisProviderUnavailable,
    SpeechSynthesisResult,
)
from app.models.consultation import ConsentRecord
from app.services.speech_synthesis.chunking import AUDIO_PART_MAX_CHARACTERS

CONDITION_TEXT = "You have a chest infection. Rest and drink water."
MEDICINE_TEXT = "Take Panadol 500 mg twice daily for 3 days."
WARNING_TEXT = "Come back if the fever continues."
SECRET_TEXT = "STATEMENT_AUDIO_SECRET_MARKER should never be logged."


@dataclass
class FakeSpeechSynthesis:
    """Deterministic TTS double recording every synthesized part text."""

    calls: list[tuple[str, str, str]] = field(default_factory=list)
    failures: list[BaseException] = field(default_factory=list)
    duration_seconds: float | None = 3.25

    def synthesize(
        self, text: str, *, language: str, idempotency_key: str
    ) -> SpeechSynthesisResult:
        self.calls.append((text, language, idempotency_key))
        if self.failures:
            raise self.failures.pop(0)
        return SpeechSynthesisResult(
            audio=b"FAKE-MP3:" + text.encode("utf-8"),
            duration_seconds=self.duration_seconds,
        )


@pytest.fixture()
def speech(application: FastAPI) -> FakeSpeechSynthesis:
    fake = FakeSpeechSynthesis()
    application.state.speech_synthesis = fake
    return fake


def _statement(section: str, text: str, position: int = 0) -> dict[str, object]:
    return {
        "section": section,
        "text": text,
        "position": position,
        "citations": [
            {
                "segmentId": "seg-audio",
                "quote": "Clinician spoken quote.",
                "quoteStartSeconds": 0.0,
            }
        ],
    }


def _seed_ready(
    client: TestClient,
    session_factory: sessionmaker[Session],
    *,
    language: str = "en-NG",
    status: str = "ready",
    statements: list[dict[str, object]] | None = None,
) -> str:
    consultation_id, _token = start_consultation(client)
    grant_dual_consent(client, consultation_id)
    segment_id = f"seg-audio-{consultation_id}"
    seed_transcript(
        session_factory,
        consultation_id,
        segments=[
            {"id": segment_id, "text": "Clinician spoken quote.", "start_seconds": 0.0}
        ],
    )
    effective_statements = statements
    if effective_statements is None:
        effective_statements = [
            _statement("warning_signs", WARNING_TEXT),
            _statement("condition", CONDITION_TEXT),
            _statement("medicines", MEDICINE_TEXT),
        ]
    for statement in effective_statements:
        for citation in statement.get("citations", []):  # type: ignore[attr-defined]
            if citation.get("segmentId") == "seg-audio":
                citation["segmentId"] = segment_id
    seed_explanation(
        session_factory,
        consultation_id,
        language=language,
        status=status,
        statements=effective_statements,
    )
    return consultation_id


def _story_texts(count: int) -> list[dict[str, object]]:
    statements: list[dict[str, object]] = []
    for index in range(count):
        section = ["condition", "medicines", "warning_signs"][index % 3]
        statements.append(
            _statement(
                section,
                f"Sentence {index} explains the treatment plan in plain words.",
                position=index // 3,
            )
        )
    return statements


def _post_audio(
    client: TestClient,
    consultation_id: str,
    *,
    language: str = "en-NG",
    part: int | None = None,
    correlation_id: str = "corr-audio",
    headers: dict[str, str] | None = None,
) -> object:
    body: dict[str, object] = {"language": language}
    if part is not None:
        body["part"] = part
    return client.post(
        f"/consultations/{consultation_id}/explanation/audio",
        headers={**(headers or session_headers()), "X-Correlation-ID": correlation_id},
        json=body,
    )


def test_audio_reads_ready_explanation_in_section_order(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    speech: FakeSpeechSynthesis,
) -> None:
    consultation_id = _seed_ready(api_client, session_factory)

    response = _post_audio(api_client, consultation_id, correlation_id="corr-audio-en")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.headers["x-audio-part-index"] == "0"
    assert response.headers["x-audio-part-count"] == "1"
    assert float(response.headers["x-audio-duration-seconds"]) == 3.25

    assert len(speech.calls) == 1
    text, language, idempotency_key = speech.calls[0]
    assert language == "en-NG"
    assert idempotency_key.startswith(
        f"speech-synthesis:exp-{consultation_id}-en-NG:en-NG:0:"
    )
    # Section order (condition, medicines, warning_signs), not seeding order.
    assert text.index(CONDITION_TEXT.split(".")[0]) < text.index(MEDICINE_TEXT.split(".")[0])
    assert text.index(MEDICINE_TEXT.split(".")[0]) < text.index(WARNING_TEXT.split(".")[0])
    assert response.content == b"FAKE-MP3:" + text.encode("utf-8")


def test_audio_supports_hausa_voice(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    speech: FakeSpeechSynthesis,
) -> None:
    consultation_id = _seed_ready(
        api_client,
        session_factory,
        language="ha",
        statements=[_statement("condition", "Kana da ciwon kirji.")],
    )

    response = _post_audio(
        api_client, consultation_id, language="ha", correlation_id="corr-audio-ha"
    )
    assert response.status_code == 200, response.text
    assert speech.calls[0][1] == "ha"
    assert "Kana da ciwon kirji." in speech.calls[0][0]


@pytest.mark.parametrize("language", ["pcm", "yo", "ig"])
def test_audio_without_voice_returns_audio_unavailable(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    speech: FakeSpeechSynthesis,
    language: str,
) -> None:
    consultation_id = _seed_ready(
        api_client,
        session_factory,
        language=language,
        statements=[_statement("condition", "A ready statement in this language.")],
    )

    response = _post_audio(
        api_client,
        consultation_id,
        language=language,
        correlation_id=f"corr-audio-{language}",
    )
    assert response.status_code == 422, response.text
    assert_error_envelope(response.json(), f"corr-audio-{language}", "audio_unavailable")
    assert speech.calls == []


def test_audio_missing_pending_and_failed_explanations(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    speech: FakeSpeechSynthesis,
) -> None:
    missing_id, _token = start_consultation(api_client)
    grant_dual_consent(api_client, missing_id)
    missing = _post_audio(
        api_client, missing_id, correlation_id="corr-audio-missing"
    )
    assert missing.status_code == 404, missing.text
    assert_error_envelope(missing.json(), "corr-audio-missing", "not_found")

    pending_id = _seed_ready(
        api_client, session_factory, status="pending", statements=[]
    )
    pending = _post_audio(
        api_client, pending_id, correlation_id="corr-audio-pending"
    )
    assert pending.status_code == 409, pending.text
    assert_error_envelope(pending.json(), "corr-audio-pending", "conflict")

    failed_id = _seed_ready(
        api_client, session_factory, status="failed", statements=[]
    )
    failed = _post_audio(api_client, failed_id, correlation_id="corr-audio-failed")
    assert failed.status_code == 409, failed.text
    assert_error_envelope(failed.json(), "corr-audio-failed", "conflict")
    assert failed.json()["error"].get("retryable") is True
    assert speech.calls == []


def test_audio_access_gates(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    speech: FakeSpeechSynthesis,
) -> None:
    consultation_id = _seed_ready(api_client, session_factory)

    no_auth = api_client.post(
        f"/consultations/{consultation_id}/explanation/audio",
        headers={"X-Correlation-ID": "corr-audio-no-auth"},
        json={"language": "en-NG"},
    )
    assert no_auth.status_code == 401, no_auth.text
    assert_error_envelope(no_auth.json(), "corr-audio-no-auth", "unauthorized")

    other_session = _post_audio(
        api_client,
        consultation_id,
        correlation_id="corr-audio-other",
        headers=session_headers(SECOND_SESSION_KEY),
    )
    assert other_session.status_code == 401, other_session.text

    missing_consultation = _post_audio(
        api_client, "no-such-consultation", correlation_id="corr-audio-no-consult"
    )
    assert missing_consultation.status_code == 404, missing_consultation.text

    with session_factory() as session:
        consent = (
            session.query(ConsentRecord)
            .filter_by(consultation_id=consultation_id)
            .one()
        )
        consent.revoked_at = NOW
        session.commit()
    revoked = _post_audio(
        api_client, consultation_id, correlation_id="corr-audio-revoked"
    )
    assert revoked.status_code == 410, revoked.text
    assert_error_envelope(revoked.json(), "corr-audio-revoked", "gone")
    assert speech.calls == []


def test_audio_long_explanation_parts_are_ordered_whole_sentences(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    speech: FakeSpeechSynthesis,
) -> None:
    # Enough sentences to exceed one part at the documented per-part character limit.
    statements = _story_texts(24)
    total_chars = sum(len(str(statement["text"])) for statement in statements)
    assert total_chars > AUDIO_PART_MAX_CHARACTERS
    consultation_id = _seed_ready(
        api_client, session_factory, statements=statements
    )

    first = _post_audio(
        api_client, consultation_id, correlation_id="corr-audio-part0"
    )
    assert first.status_code == 200, first.text
    part_count = int(first.headers["x-audio-part-count"])
    assert part_count >= 2
    assert first.headers["x-audio-part-index"] == "0"

    second = _post_audio(
        api_client, consultation_id, part=1, correlation_id="corr-audio-part1"
    )
    assert second.status_code == 200, second.text
    assert second.headers["x-audio-part-index"] == "1"
    assert int(second.headers["x-audio-part-count"]) == part_count

    assert len(speech.calls) == 2
    spoken_parts = [call[0] for call in speech.calls]
    for spoken in spoken_parts:
        assert spoken.endswith(".")
    # Every seeded sentence is spoken exactly once, in section/position order.
    ordered_sentences: list[str] = []
    for section in ("condition", "medicines", "warning_signs"):
        section_statements = [
            statement for statement in statements if statement["section"] == section
        ]
        section_statements.sort(key=lambda item: int(str(item["position"])))
        for statement in section_statements:
            ordered_sentences.append(str(statement["text"]))
    joined = " ".join(spoken_parts)
    cursor = -1
    for sentence in ordered_sentences:
        position = joined.find(sentence, cursor + 1)
        assert position > cursor
        cursor = position

    out_of_range = _post_audio(
        api_client,
        consultation_id,
        part=part_count,
        correlation_id="corr-audio-range",
    )
    assert out_of_range.status_code == 422, out_of_range.text
    assert_error_envelope(out_of_range.json(), "corr-audio-range", "audio_unavailable")
    assert len(speech.calls) == 2


def test_audio_generate_or_fetch_skips_provider_for_same_part(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    speech: FakeSpeechSynthesis,
) -> None:
    consultation_id = _seed_ready(
        api_client, session_factory, statements=_story_texts(24)
    )

    first = _post_audio(api_client, consultation_id, part=0)
    assert first.status_code == 200, first.text
    again = _post_audio(
        api_client, consultation_id, part=0, correlation_id="corr-audio-again"
    )
    assert again.status_code == 200, again.text
    assert again.content == first.content
    assert len(speech.calls) == 1

    other_part = _post_audio(
        api_client, consultation_id, part=1, correlation_id="corr-audio-p1"
    )
    assert other_part.status_code == 200, other_part.text
    assert len(speech.calls) == 2
    assert other_part.content != first.content


def test_audio_provider_failure_is_retryable_502_and_text_remains(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    speech: FakeSpeechSynthesis,
    log_buffer: StringIO,
) -> None:
    consultation_id = _seed_ready(
        api_client,
        session_factory,
        statements=[_statement("condition", SECRET_TEXT)],
    )
    speech.failures.append(SpeechSynthesisProviderUnavailable())

    failed = _post_audio(
        api_client, consultation_id, correlation_id="corr-audio-502"
    )
    assert failed.status_code == 502, failed.text
    assert_error_envelope(failed.json(), "corr-audio-502", "bad_gateway")
    assert failed.json()["error"].get("retryable") is True

    # The explanation and its text are unaffected by the audio failure.
    read_back = api_client.get(
        f"/consultations/{consultation_id}/explanation", headers=session_headers()
    )
    assert read_back.status_code == 200, read_back.text
    assert read_back.json()["statements"][0]["text"] == SECRET_TEXT

    retry = _post_audio(
        api_client, consultation_id, correlation_id="corr-audio-retry-ok"
    )
    assert retry.status_code == 200, retry.text
    assert len(speech.calls) == 2

    logged = log_buffer.getvalue()
    assert SECRET_TEXT not in logged
    assert SECRET_TEXT.split(".")[0] not in logged


def test_audio_duration_is_estimated_when_provider_reports_none(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    speech: FakeSpeechSynthesis,
) -> None:
    speech.duration_seconds = None
    consultation_id = _seed_ready(api_client, session_factory)

    response = _post_audio(
        api_client, consultation_id, correlation_id="corr-audio-estimate"
    )
    assert response.status_code == 200, response.text
    duration = float(response.headers["x-audio-duration-seconds"])
    assert duration > 0


def test_audio_rejects_invalid_request_shape(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    speech: FakeSpeechSynthesis,
) -> None:
    consultation_id = _seed_ready(api_client, session_factory)

    missing_language = api_client.post(
        f"/consultations/{consultation_id}/explanation/audio",
        headers={**session_headers(), "X-Correlation-ID": "corr-audio-shape"},
        json={"part": 0},
    )
    assert missing_language.status_code == 422, missing_language.text

    negative_part = _post_audio(
        api_client,
        consultation_id,
        part=-1,
        correlation_id="corr-audio-negative",
    )
    assert negative_part.status_code == 422, negative_part.text
    assert speech.calls == []


def test_browser_origin_audio_response_exposes_x_audio_headers(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    speech: FakeSpeechSynthesis,
) -> None:
    """A browser-origin C-021 response exposes X-Audio part headers (C-021, FEAT-008, NFR-017).

    Regression for #112: the endpoint set X-Audio-* headers, but without
    Access-Control-Expose-Headers browser fetch read them as null and the
    client showed the audio-generation error state. The loopback origin is
    allowed by the non-production fallback in the application fixture.
    """
    consultation_id = _seed_ready(api_client, session_factory)
    origin = "http://localhost:3000"

    response = _post_audio(
        api_client,
        consultation_id,
        correlation_id="corr-audio-cors",
        headers={**session_headers(), "Origin": origin},
    )

    assert response.status_code == 200, response.text
    assert response.headers["access-control-allow-origin"] == origin
    assert response.headers["x-audio-part-index"] == "0"
    assert response.headers["x-audio-part-count"] == "1"
    assert float(response.headers["x-audio-duration-seconds"]) == 3.25
    exposed_headers = {
        header.strip().lower()
        for header in response.headers["access-control-expose-headers"].split(",")
    }
    assert {
        "x-audio-duration-seconds",
        "x-audio-part-index",
        "x-audio-part-count",
    } <= exposed_headers
