"""Health route implementing C-001."""

from __future__ import annotations

from fastapi import APIRouter

from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    operation_id="getHealth",
    summary="Report API gateway health.",
    response_model=HealthResponse,
    responses={429: {"description": "Request rate or concurrency limit exceeded."}},
)
async def get_health() -> HealthResponse:
    """Return the transport-only readiness marker defined by C-001 (NFR-012)."""
    return HealthResponse(status="ok")
