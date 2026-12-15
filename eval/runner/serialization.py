"""Canonical JSON serialization and hashing helpers."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    """Render a value as deterministic, compact JSON for hashing and reports."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def sha256_hex(value: Any) -> str:
    """Hash a JSON-compatible value using its canonical representation."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
