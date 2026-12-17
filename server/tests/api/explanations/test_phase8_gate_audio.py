"""Phase 8 gate acceptance tests for explanation audio (FEAT-008, C-021, NFR-006).

Gate-only boundaries not covered by the #106 unit/API suite: NFR-006 latency and parallelism
under 10 concurrent audio requests (fake provider, file-backed pooled SQLite standing in for
pooled PostgreSQL), identical audio for concurrent requests for the same part, provider failure
on a later part leaving the text and the cached earlier part intact, a single sentence longer
than one part staying whole with decimal doses unsplit at the API level, empty provider audio,
and a ready explanation with no text. The fake provider never calls a live service; NFR-029
listener intelligibility stays the Product-owned review (10 clips, 5 listeners).
"""

from __future__ import annotations

import statistics
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path

from explanation_helpers import (
    NOW,
    assert_error_envelope,
    grant_dual_consent,
    seed_explanation,
    seed_transcript,
    session_headers,
    start_consultation,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.adapters.speech_synthesis import (
    SpeechSynthesisProviderUnavailable,
    SpeechSynthesisResult,
)
from app.core.auth import get_db_session
from app.core.config import Settings
from app.db.base import Base
from app.jobs.clock import FixedClock
from app.main import create_app
from app.services.speech_synthesis.chunking import AUDIO_PART_MAX_CHARACTERS

SECRET_MARKER = "SECRET_GATE_AUDIO_MARKER"


def _statement(
    section: str, text: str, position: int = 0, segment_id: str = "seg-audio"
) -> dict[str, object]:
    return {
        "section": section,
        "text": text,
        "position": position,
        "citations": [
            {
                "segmentId": segment_id,
                "quote": "Clinician spoken quote.",
                "quoteStartSeconds": 0.0,
            }
        ],
    }


def _seeded(
    client: TestClient,
    session_factory: sessionmaker[Session],
    *,
    suffix: str,
    statements: list[dict[str, object]],
    language: str = "en-NG",
) -> str:
    consultation_id, _token = start_consultation(client)
    grant_dual_consent(client, consultation_id)
    segment_id = f"seg-gate-{suffix}-{consultation_id}"
    seed_transcript(
        session_factory,
        consultation_id,
        segments=[{"id": segment_id, "text": "Clinician spoken quote.", "start_seconds": 0.0}],
    )
    for statement in statements:
        for citation in statement.get("citations", []):  # type: ignore[attr-defined]
            if citation.get("segmentId") == "seg-audio":
                citation["segmentId"] = segment_id
    seed_explanation(
        session_factory, consultation_id, language=language, status="ready", statements=statements
    )
    return consultation_id


def _post_audio(
    client: TestClient,
    consultation_id: str,
    *,
    language: str = "en-NG",
    part: int | None = None,
    correlation_id: str = "corr-gate-audio",
) -> object:
    body: dict[str, object] = {"language": language}
    if part is not None:
        body["part"] = part
    return client.post(
        f"/consultations/{consultation_id}/explanation/audio",
        headers={**session_headers(), "X-Correlation-ID": correlation_id},
        json=body,
    )


@dataclass
class _DelayedSpeechSynthesis:
    """Thread-safe fake provider with a fixed delay so serialization is observable."""

    delay_seconds: float = 0.25
    calls: list[tuple[str, str, str]] = field(default_factory=list)
    max_inflight: int = 0
    _inflight: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def synthesize(
        self, text: str, *, language: str, idempotency_key: str
    ) -> SpeechSynthesisResult:
        with self._lock:
            self._inflight += 1
            self.max_inflight = max(self.max_inflight, self._inflight)
            self.calls.append((text, language, idempotency_key))
        try:
            time.sleep(self.delay_seconds)
            return SpeechSynthesisResult(
                audio=b"FAKE-MP3:" + text.encode("utf-8"), duration_seconds=3.25
            )
        finally:
            with self._lock:
                self._inflight -= 1


@contextmanager
def _concurrent_app(
    tmp_path: Path, fake: _DelayedSpeechSynthesis
) -> Iterator[tuple[FastAPI, sessionmaker[Session]]]:
    """App over a file-backed WAL SQLite pool (the shared StaticPool cannot model concurrency)."""
    engine = create_engine(
        f"sqlite:///{tmp_path / 'gate-audio.db'}",
        connect_args={"check_same_thread": False, "timeout": 30.0},
    )

    @event.listens_for(engine, "connect")
    def _prepare(dbapi_connection: object, _record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    factory: sessionmaker[Session] = sessionmaker(
        bind=engine, expire_on_commit=False, autoflush=False
    )
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=SecretStr("postgresql+psycopg://unused"),
        session_key_pepper=SecretStr("test-session-key-pepper"),
        consultation_link_signing_key=SecretStr("test-consultation-link-signing-key"),
    )
    app: FastAPI = create_app(settings)
    app.state.clock = FixedClock(NOW)
    app.state.speech_synthesis = fake

    def override_db_session() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_db_session
    try:
        yield app, factory
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_gate_ten_concurrent_audio_requests_meet_nfr006(tmp_path: Path) -> None:
    """NFR-006: 10 concurrent audio generations meet budgets and run in parallel."""
    fake = _DelayedSpeechSynthesis()
    with _concurrent_app(tmp_path, fake) as (app, factory):
        consultation_ids: list[str] = []
        with TestClient(app) as seed_client:
            for index in range(10):
                consultation_ids.append(
                    _seeded(
                        seed_client,
                        factory,
                        suffix=f"c{index}",
                        statements=[
                            _statement(
                                "condition",
                                f"Patient {index} has a chest infection. Rest and drink water.",
                            )
                        ],
                    )
                )

        def fetch_one(consultation_id: str) -> tuple[float, object]:
            started = time.perf_counter()
            with TestClient(app) as client:
                response = _post_audio(
                    client, consultation_id, correlation_id="corr-gate-concurrent"
                )
            return time.perf_counter() - started, response

        wall_started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(fetch_one, consultation_ids))
        wall_seconds = time.perf_counter() - wall_started

        durations = sorted(duration for duration, _response in results)
        median_seconds = statistics.median(durations)
        print(
            "NFR-006 gate: durations="
            + ",".join(f"{v:.3f}" for v in durations)
            + f" median={median_seconds:.3f}s max={durations[-1]:.3f}s"
            + f" wall={wall_seconds:.3f}s max_inflight={fake.max_inflight} calls={len(fake.calls)}"
        )
        assert len(fake.calls) == 10
        # One provider synthesis per explanation, each under its own idempotency key.
        assert len({call[2] for call in fake.calls}) == 10
        # NFR-006 targets: 4 s p50 / 10 s p95 over 10 concurrent audio requests.
        assert median_seconds <= 4.0, durations
        assert durations[-1] <= 10.0, durations
        # Parallelism: generations overlap instead of serializing (10 x 0.25 s sequential = 2.5 s).
        assert fake.max_inflight >= 5
        assert wall_seconds < 2.0, wall_seconds

        for _duration, response in results:
            assert response.status_code == 200, response.text  # type: ignore[attr-defined]
            assert response.headers["content-type"] == "audio/mpeg"  # type: ignore[attr-defined]
            assert response.headers["x-audio-part-index"] == "0"  # type: ignore[attr-defined]
            assert response.headers["x-audio-part-count"] == "1"  # type: ignore[attr-defined]
            assert float(response.headers["x-audio-duration-seconds"]) == 3.25  # type: ignore[attr-defined]

        with TestClient(app) as client:
            for consultation_id in (consultation_ids[0], consultation_ids[-1]):
                read_back = client.get(
                    f"/consultations/{consultation_id}/explanation", headers=session_headers()
                )
                assert read_back.status_code == 200, read_back.text
                assert "chest infection" in read_back.json()["statements"][0]["text"]


def test_gate_concurrent_same_part_requests_are_identical_and_share_one_idempotency_key(
    tmp_path: Path,
) -> None:
    """C-021 generate-or-fetch under concurrency: every response is the same generated part.

    The client requests all carry one idempotency key, so the pinned provider deduplicates any
    overlapping generation; the cache serves every request after the first generation.
    """
    fake = _DelayedSpeechSynthesis()
    with _concurrent_app(tmp_path, fake) as (app, factory):
        with TestClient(app) as seed_client:
            consultation_id = _seeded(
                seed_client,
                factory,
                suffix="same",
                statements=[
                    _statement("condition", "You have a chest infection. Rest and drink water.")
                ],
            )

        def fetch_one(_index: int) -> object:
            with TestClient(app) as client:
                return _post_audio(client, consultation_id, correlation_id="corr-gate-same-part")

        with ThreadPoolExecutor(max_workers=10) as pool:
            responses = list(pool.map(fetch_one, range(10)))

        print(f"C-021 same-part gate: provider calls={len(fake.calls)}")
        for response in responses:
            assert response.status_code == 200, response.text  # type: ignore[attr-defined]
            assert response.headers["x-audio-part-index"] == "0"  # type: ignore[attr-defined]
            assert response.headers["x-audio-part-count"] == "1"  # type: ignore[attr-defined]
        assert len({response.content for response in responses}) == 1  # type: ignore[attr-defined]
        assert len({call[2] for call in fake.calls}) == 1
        # A sequential request after the concurrent burst is served from the cache.
        calls_after_burst = len(fake.calls)
        with TestClient(app) as client:
            again = _post_audio(client, consultation_id, correlation_id="corr-gate-same-part-again")
        assert again.status_code == 200, again.text  # type: ignore[attr-defined]
        assert again.content == responses[0].content  # type: ignore[attr-defined]
        assert len(fake.calls) == calls_after_burst


@dataclass
class _ScriptedSpeechSynthesis:
    """Sequential fake provider driven by a queue of ok / fail / empty behaviours."""

    behaviours: list[str] = field(default_factory=list)
    calls: list[tuple[str, str, str]] = field(default_factory=list)

    def synthesize(
        self, text: str, *, language: str, idempotency_key: str
    ) -> SpeechSynthesisResult:
        self.calls.append((text, language, idempotency_key))
        behaviour = self.behaviours.pop(0) if self.behaviours else "ok"
        if behaviour == "fail":
            raise SpeechSynthesisProviderUnavailable()
        if behaviour == "empty":
            return SpeechSynthesisResult(audio=b"", duration_seconds=1.0)
        return SpeechSynthesisResult(
            audio=b"FAKE-MP3:" + text.encode("utf-8"), duration_seconds=2.5
        )


def _long_statements() -> list[dict[str, object]]:
    statements: list[dict[str, object]] = []
    for index in range(24):
        section = ["condition", "medicines", "warning_signs"][index % 3]
        text = f"Sentence {index} explains the treatment plan in plain words."
        if index == 13:
            text = f"{SECRET_MARKER} keep taking the tablets exactly as directed."
        statements.append(_statement(section, text, position=index // 3))
    return statements


def test_gate_failure_on_later_part_keeps_text_and_cached_first_part(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    application: FastAPI,
    log_buffer: StringIO,
) -> None:
    """FEAT-008: a failed later part retries without losing text or regenerating part 0."""
    fake = _ScriptedSpeechSynthesis(behaviours=["ok", "fail", "ok"])
    application.state.speech_synthesis = fake
    consultation_id = _seeded(
        api_client, session_factory, suffix="later", statements=_long_statements()
    )

    part0 = _post_audio(api_client, consultation_id, part=0, correlation_id="corr-gate-p0")
    assert part0.status_code == 200, part0.text
    part_count = int(part0.headers["x-audio-part-count"])
    assert part_count >= 2

    failed = _post_audio(api_client, consultation_id, part=1, correlation_id="corr-gate-p1-fail")
    assert failed.status_code == 502, failed.text
    assert_error_envelope(failed.json(), "corr-gate-p1-fail", "bad_gateway")
    assert failed.json()["error"].get("retryable") is True

    read_back = api_client.get(
        f"/consultations/{consultation_id}/explanation", headers=session_headers()
    )
    assert read_back.status_code == 200, read_back.text
    assert read_back.json()["statements"]

    cached = _post_audio(api_client, consultation_id, part=0, correlation_id="corr-gate-p0-again")
    assert cached.status_code == 200, cached.text
    assert cached.content == part0.content
    assert len(fake.calls) == 2

    retried = _post_audio(api_client, consultation_id, part=1, correlation_id="corr-gate-p1-ok")
    assert retried.status_code == 200, retried.text
    assert retried.headers["x-audio-part-index"] == "1"
    assert len(fake.calls) == 3
    assert SECRET_MARKER not in log_buffer.getvalue()


def test_gate_empty_provider_audio_is_retryable_502_and_not_cached(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    application: FastAPI,
) -> None:
    """C-021: unusable (empty) provider audio surfaces as retryable 502; a retry regenerates."""
    fake = _ScriptedSpeechSynthesis(behaviours=["empty", "ok"])
    application.state.speech_synthesis = fake
    consultation_id = _seeded(
        api_client,
        session_factory,
        suffix="emptyaudio",
        statements=[_statement("condition", "You have a chest infection. Rest and drink water.")],
    )

    failed = _post_audio(api_client, consultation_id, correlation_id="corr-gate-empty-fail")
    assert failed.status_code == 502, failed.text
    assert failed.json()["error"].get("retryable") is True

    retried = _post_audio(api_client, consultation_id, correlation_id="corr-gate-empty-ok")
    assert retried.status_code == 200, retried.text
    assert retried.content
    assert len(fake.calls) == 2


def test_gate_long_single_sentence_stays_whole_and_decimal_dose_is_never_split(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    application: FastAPI,
) -> None:
    """FEAT-008/C-021 at the real part limit: whole sentences only, decimals intact per part."""
    clause = "rest quietly at home with your feet raised and drink clean water little by little "
    long_sentence = (
        "Please " + clause * 14 + "until the clinic reviews you again tomorrow."
    ).strip()
    assert len(long_sentence) > AUDIO_PART_MAX_CHARACTERS
    decimal_sentence = "Take 2.5 mg twice daily for 10 days."
    follow_sentence = "Drink water after each dose."
    fake = _ScriptedSpeechSynthesis()
    application.state.speech_synthesis = fake
    consultation_id = _seeded(
        api_client,
        session_factory,
        suffix="longsentence",
        statements=[
            _statement("condition", long_sentence),
            _statement("medicines", f"{decimal_sentence} {follow_sentence}"),
        ],
    )

    spoken_parts: list[str] = []
    part_count: int | None = None
    for part in range(6):
        response = _post_audio(
            api_client, consultation_id, part=part, correlation_id=f"corr-gate-part{part}"
        )
        if response.status_code == 422:
            assert_error_envelope(response.json(), f"corr-gate-part{part}", "audio_unavailable")
            break
        assert response.status_code == 200, response.text
        part_count = int(response.headers["x-audio-part-count"])
        assert int(response.headers["x-audio-part-index"]) == part
        spoken_parts.append(fake.calls[-1][0])
    else:  # pragma: no cover - the loop must terminate via the out-of-range 422
        raise AssertionError("audio parts did not terminate within 6 parts")

    assert part_count is not None and part_count >= 2
    assert len(spoken_parts) == part_count
    # The over-limit sentence forms exactly one part on its own, never split.
    assert long_sentence in spoken_parts
    # The decimal sentence reaches the provider intact inside a single part.
    assert any(decimal_sentence in part for part in spoken_parts)
    assert any(follow_sentence in part for part in spoken_parts)
    for part_text in spoken_parts:
        assert not part_text.endswith("2.")
        assert not part_text.startswith("5 mg")


def test_gate_ready_explanation_without_text_reports_audio_unavailable(
    api_client: TestClient,
    session_factory: sessionmaker[Session],
    application: FastAPI,
) -> None:
    """C-021: a ready explanation with no readable sentences has no audio to generate."""
    fake = _ScriptedSpeechSynthesis()
    application.state.speech_synthesis = fake
    consultation_id = _seeded(api_client, session_factory, suffix="notext", statements=[])

    response = _post_audio(api_client, consultation_id, correlation_id="corr-gate-notext")
    assert response.status_code == 422, response.text
    assert_error_envelope(response.json(), "corr-gate-notext", "audio_unavailable")
    assert fake.calls == []
