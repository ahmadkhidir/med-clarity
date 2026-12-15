"""Health endpoint schemas derived from the C-001 contract."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    """Response body for `GET /health` (C-001)."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = Field(description="Transport-only readiness marker.")
