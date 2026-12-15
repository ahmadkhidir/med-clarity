"""Shared error response envelope derived from OpenAPI components (`ErrorResponse`)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ErrorDetail(BaseModel):
    """Inner error object matching `ErrorResponse.properties.error`."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(description="Machine-readable snake_case error code.")
    message: str = Field(
        description=(
            "Human-readable message containing no consultation audio, transcript, photo, "
            "or explanation text."
        )
    )
    correlationId: str = Field(
        min_length=1,
        max_length=128,
        description="Transport-only correlation identifier for support and log lookup.",
    )
    retryable: bool | None = Field(
        default=None,
        description="Transport-only hint that the same request may be retried with backoff.",
    )


class ErrorResponse(BaseModel):
    """Base error envelope shared by every API error response (`C-001` and OpenAPI components)."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail
