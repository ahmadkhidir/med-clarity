"""Loading and validation of the pinned release manifest."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from runner.errors import ManifestPinError
from runner.schema import ReleaseManifest


def load_manifest(path: Path) -> ReleaseManifest:
    """Load a release manifest and fail before scoring if any pin is missing or unpinned."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ManifestPinError(f"unable to read release manifest at {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ManifestPinError(f"release manifest at {path} is not valid JSON: {exc}") from exc
    try:
        return ReleaseManifest.model_validate(payload)
    except ValidationError as exc:
        raise ManifestPinError(f"release manifest at {path} failed pin validation: {exc}") from exc
