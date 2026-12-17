"""Speech synthesis service for C-021 (FEAT-008, NFR-006, NFR-029, NFR-034).

Reads the ready Explanation for the requested language in section and position order, chunks
its statements into parts at sentence boundaries, and generates or fetches the requested part
from the pinned speech-synthesis provider. A previously generated part for the same
explanation version is returned from the process cache without calling the provider again; the
idempotency key makes a client retry of generation safe. Provider failure leaves the
explanation untouched and surfaces as a retryable 502. Logs carry only identifiers, part
metadata, and fixed error codes; no explanation text enters logs or errors.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.speech_synthesis import (
    SpeechSynthesisAdapter,
    SpeechSynthesisError,
)
from app.jobs.clock import Clock
from app.models.consultation import ConsentRecord, Consultation
from app.services.consent.access import AccessContext
from app.services.explanation.service import (
    ExplanationService,
    ExplanationServiceError,
)
from app.services.speech_synthesis.chunking import (
    AUDIO_PART_MAX_CHARACTERS,
    chunk_texts,
)

logger = logging.getLogger("medclarity.speech_synthesis")

# Voices exist only for English and Hausa (FEAT-008, C-021); every other supported
# explanation language reports audio as unavailable and the client offers English audio.
VOICE_LANGUAGES = frozenset({"en-NG", "ha"})
NO_VOICE_LANGUAGES = frozenset({"pcm", "yo", "ig"})

# Spoken pace used only when the provider reports no duration for a part.
_WORDS_PER_MINUTE = 150


class SpeechSynthesisServiceError(Exception):
    """Status-only speech-synthesis failure translated to the shared HTTP envelope (C-021)."""

    def __init__(
        self,
        status_code: int,
        *,
        message: str | None = None,
        retryable: bool = False,
        code: str | None = None,
    ) -> None:
        super().__init__(f"speech synthesis operation failed with status {status_code}")
        self.status_code = status_code
        self.message = message
        self.retryable = retryable
        self.code = code


@dataclass(frozen=True)
class ExplanationAudioPart:
    """One generated audio part with its transport metadata (C-021, FEAT-008)."""

    audio: bytes
    duration_seconds: float
    part_index: int
    part_count: int
    content_type: str = "audio/mpeg"


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("speech synthesis timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


def estimate_duration_seconds(text: str) -> float:
    """Estimate speaking time from word count when the provider reports no duration."""
    words = len(text.split())
    if words == 0:
        return 0.0
    return round(words * 60.0 / _WORDS_PER_MINUTE, 3)


def _audio_unavailable(message: str) -> SpeechSynthesisServiceError:
    return SpeechSynthesisServiceError(
        422, message=message, retryable=False, code="audio_unavailable"
    )


def _provider_failure() -> SpeechSynthesisServiceError:
    return SpeechSynthesisServiceError(
        502, message="The audio is unavailable.", retryable=True
    )


def _normalize_result(result: object) -> tuple[bytes, float | None]:
    """Accept the adapter result shape (and bare audio bytes from simple fakes)."""
    if isinstance(result, bytes):
        return result, None
    audio = getattr(result, "audio", None)
    if audio is None:
        audio = getattr(result, "data", None)
    duration = getattr(result, "duration_seconds", None)
    if not isinstance(audio, bytes):
        return b"", None
    return audio, duration if isinstance(duration, int | float) else None


class SpeechSynthesisService:
    """Generate or fetch spoken parts of a ready Explanation (C-021, FEAT-008)."""

    def __init__(
        self,
        *,
        session: Session,
        clock: Clock,
        speech_synthesis: SpeechSynthesisAdapter | None = None,
        cache: dict[str, ExplanationAudioPart] | None = None,
    ) -> None:
        self._session = session
        self._clock = clock
        self._adapter = speech_synthesis
        self._cache: dict[str, ExplanationAudioPart] = (
            cache if cache is not None else {}
        )
        self._max_part_characters = AUDIO_PART_MAX_CHARACTERS

    def _now(self) -> datetime:
        return _utc(self._clock.now())

    def _live_consultation(self, consultation_id: str) -> Consultation:
        """Return the consultation or raise the C-021 404/410 lifecycle errors."""
        consultation = self._session.get(Consultation, consultation_id)
        if consultation is None:
            raise SpeechSynthesisServiceError(404)
        consent = self._session.scalar(
            select(ConsentRecord).where(
                ConsentRecord.consultation_id == consultation_id
            )
        )
        if (
            consultation.status == "deleted"
            or (consent is not None and consent.revoked_at is not None)
            or _utc(consultation.retention_expires_at) <= self._now()
        ):
            raise SpeechSynthesisServiceError(410)
        return consultation

    @staticmethod
    def _fingerprint(
        explanation_id: str,
        updated_at: datetime,
        language: str,
        texts_key: str,
        part_index: int,
    ) -> str:
        """Cache key for one part of one explanation version."""
        material = "\n".join(
            [explanation_id, updated_at.isoformat(), language, texts_key, str(part_index)]
        )
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def _generate(
        self,
        *,
        consultation_id: str,
        explanation_id: str,
        language: str,
        part_index: int,
        part_text: str,
        idempotency_key: str,
    ) -> ExplanationAudioPart:
        """Call the pinned provider once for one part; failures become a retryable 502."""
        adapter: Any = self._adapter
        if adapter is None:
            logger.warning(
                "speech_synthesis_failed",
                extra={
                    "consultation_id": consultation_id,
                    "explanation_id": explanation_id,
                    "language": language,
                    "part_index": part_index,
                    "error_code": "provider_unavailable",
                },
            )
            raise _provider_failure()
        try:
            result = adapter.synthesize(
                part_text, language=language, idempotency_key=idempotency_key
            )
        except SpeechSynthesisError as exc:
            logger.warning(
                "speech_synthesis_failed",
                extra={
                    "consultation_id": consultation_id,
                    "explanation_id": explanation_id,
                    "language": language,
                    "part_index": part_index,
                    "error_code": exc.code,
                },
            )
            raise _provider_failure() from None
        except Exception:
            logger.warning(
                "speech_synthesis_failed",
                extra={
                    "consultation_id": consultation_id,
                    "explanation_id": explanation_id,
                    "language": language,
                    "part_index": part_index,
                    "error_code": "provider_error",
                },
            )
            raise _provider_failure() from None

        audio, duration = _normalize_result(result)
        if not audio:
            logger.warning(
                "speech_synthesis_failed",
                extra={
                    "consultation_id": consultation_id,
                    "explanation_id": explanation_id,
                    "language": language,
                    "part_index": part_index,
                    "error_code": "malformed_output",
                },
            )
            raise _provider_failure()
        if duration is None or duration <= 0:
            duration = estimate_duration_seconds(part_text)
        return ExplanationAudioPart(
            audio=audio, duration_seconds=float(duration), part_index=part_index, part_count=0
        )

    def get_explanation_audio(
        self, access: AccessContext, language: str, part: int = 0
    ) -> ExplanationAudioPart:
        """Return the requested spoken part of the ready Explanation (C-021)."""
        consultation_id = access.consultation.id
        self._live_consultation(consultation_id)
        if language not in VOICE_LANGUAGES:
            raise _audio_unavailable(
                "Audio is not available in this language."
            )
        try:
            view = ExplanationService(
                session=self._session, clock=self._clock
            ).get_explanation(access, language)
        except ExplanationServiceError as exc:
            raise SpeechSynthesisServiceError(
                exc.status_code, message=exc.message, retryable=exc.retryable
            ) from None

        explanation = view.explanation
        texts = [
            statement_with_citations.statement.text
            for statement_with_citations in view.statements
        ]
        parts = chunk_texts(texts, max_characters=self._max_part_characters)
        if not parts:
            raise _audio_unavailable("The explanation has no text to read aloud.")
        if part < 0 or part >= len(parts):
            raise _audio_unavailable("This audio part is not available.")

        texts_key = "\n".join(
            f"{item.statement.section}:{item.statement.position}:{item.statement.text}"
            for item in view.statements
        )
        cache_key = self._fingerprint(
            explanation.id, _utc(explanation.updated_at), language, texts_key, part
        )
        cached = self._cache.get(cache_key)
        if cached is not None:
            return ExplanationAudioPart(
                audio=cached.audio,
                duration_seconds=cached.duration_seconds,
                part_index=part,
                part_count=len(parts),
            )

        idempotency_key = (
            f"speech-synthesis:{explanation.id}:{language}:{part}:"
            f"{cache_key[:32]}"
        )
        generated = self._generate(
            consultation_id=consultation_id,
            explanation_id=explanation.id,
            language=language,
            part_index=part,
            part_text=parts[part],
            idempotency_key=idempotency_key,
        )
        result = ExplanationAudioPart(
            audio=generated.audio,
            duration_seconds=generated.duration_seconds,
            part_index=part,
            part_count=len(parts),
        )
        self._cache[cache_key] = result
        logger.info(
            "speech_synthesis_ready",
            extra={
                "consultation_id": consultation_id,
                "explanation_id": explanation.id,
                "language": language,
                "part_index": part,
                "part_count": len(parts),
                "duration_seconds": result.duration_seconds,
            },
        )
        return result


# Descriptive alias matching the architecture component name.
ExplanationSpeechSynthesisService = SpeechSynthesisService