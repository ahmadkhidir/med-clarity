"""Stable idempotency-key helpers for explanation jobs (FEAT-005)."""

from __future__ import annotations

EXPLANATION_IDEMPOTENCY_PREFIX = "explanation:"
SUPPORTED_LANGUAGES = frozenset({"en-NG", "pcm", "ha", "yo", "ig"})
INITIAL_LANGUAGE = "en-NG"


def explanation_idempotency_key(consultation_id: str, language: str = INITIAL_LANGUAGE) -> str:
    """Return the deterministic idempotency key for one consultation/language explanation."""
    if not consultation_id:
        raise ValueError("invalid consultation id for explanation idempotency key")
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError("unsupported language for explanation idempotency key")
    key = f"{EXPLANATION_IDEMPOTENCY_PREFIX}{consultation_id}:{language}"
    if len(key) > 256:
        raise ValueError("explanation idempotency key exceeds the queue limit")
    return key


visit_explanation_idempotency_key = explanation_idempotency_key


def explanation_key_language(idempotency_key: str) -> str:
    """Return the language encoded in an explanation idempotency key."""
    if not idempotency_key.startswith(EXPLANATION_IDEMPOTENCY_PREFIX):
        raise ValueError("not an explanation idempotency key")
    _, separator, language = idempotency_key.rpartition(":")
    if not separator or language not in SUPPORTED_LANGUAGES:
        raise ValueError("invalid explanation idempotency key")
    return language
