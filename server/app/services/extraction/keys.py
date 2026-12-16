"""Stable idempotency-key helpers for visit extraction jobs (FEAT-004)."""

from __future__ import annotations

EXTRACTION_IDEMPOTENCY_PREFIX = "visit-extraction:"


def visit_extraction_idempotency_key(consultation_id: str) -> str:
    """Return the deterministic idempotency key for one consultation's extraction."""
    if not consultation_id:
        raise ValueError("invalid consultation id for visit extraction idempotency key")
    key = f"{EXTRACTION_IDEMPOTENCY_PREFIX}{consultation_id}"
    if len(key) > 256:
        raise ValueError("visit extraction idempotency key exceeds the queue limit")
    return key


extraction_idempotency_key = visit_extraction_idempotency_key
