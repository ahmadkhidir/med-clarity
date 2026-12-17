"""Speech synthesis service package (FEAT-008, C-021)."""

from __future__ import annotations

from app.services.speech_synthesis.chunking import (
    AUDIO_PART_MAX_CHARACTERS,
    chunk_sentences,
    chunk_texts,
    sentences_for_texts,
    split_sentences,
)
from app.services.speech_synthesis.service import (
    NO_VOICE_LANGUAGES,
    VOICE_LANGUAGES,
    ExplanationAudioPart,
    ExplanationSpeechSynthesisService,
    SpeechSynthesisService,
    SpeechSynthesisServiceError,
    estimate_duration_seconds,
)

__all__ = [
    "AUDIO_PART_MAX_CHARACTERS",
    "NO_VOICE_LANGUAGES",
    "VOICE_LANGUAGES",
    "ExplanationAudioPart",
    "ExplanationSpeechSynthesisService",
    "SpeechSynthesisService",
    "SpeechSynthesisServiceError",
    "chunk_sentences",
    "chunk_texts",
    "estimate_duration_seconds",
    "sentences_for_texts",
    "split_sentences",
]