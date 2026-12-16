"""Request/response schemas derived from C-017 and the VisitSummary/SummaryItem schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field

from app.models.summary import SummaryItem, SummarySource, VisitSummary
from app.services.extraction.service import SummaryItemWithSources, SummaryView

SummarySection = Literal[
    "condition",
    "tests",
    "medicines",
    "follow_up",
    "warning_signs",
]
SummaryFlag = Literal[
    "unconfirmed_dose",
    "corrected_instruction",
    "result_not_in_visit",
    "similar_medicine_name",
    "unverified_medicine",
]
VisitSummaryStatus = Literal["pending", "ready", "failed"]


class VisitSummaryResponse(BaseModel):
    """`VisitSummary` entity response shape (VisitSummary.json, C-017)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    consultationId: str
    status: VisitSummaryStatus
    createdAt: datetime
    updatedAt: datetime


class SummarySourceResponse(BaseModel):
    """`SummarySource` entity response shape (SummarySource.json, C-017)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    summaryItemId: str
    segmentId: str
    quote: str = Field(max_length=2000)


class SummaryItemResponse(BaseModel):
    """`SummaryItem` response shape with its supporting sources (SummaryItem.json, C-017)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    summaryId: str
    section: SummarySection
    text: str = Field(max_length=2000)
    position: int = Field(ge=0)
    flags: list[SummaryFlag]
    genericName: str | None = Field(default=None, max_length=200)
    createdAt: datetime
    sources: list[SummarySourceResponse]


class GetVisitSummaryResponse(BaseModel):
    """Response body for `GET /consultations/{consultationId}/summary` (C-017)."""

    model_config = ConfigDict(extra="forbid")

    summary: VisitSummaryResponse
    items: list[SummaryItemResponse]


def visit_summary_response(summary: VisitSummary) -> VisitSummaryResponse:
    """Project an ORM VisitSummary row onto the frozen contract entity shape."""
    return VisitSummaryResponse(
        id=summary.id,
        consultationId=summary.consultation_id,
        status=cast(VisitSummaryStatus, summary.status),
        createdAt=summary.created_at,
        updatedAt=summary.updated_at,
    )


def summary_source_response(source: SummarySource) -> SummarySourceResponse:
    """Project an ORM SummarySource row onto the frozen contract entity shape."""
    return SummarySourceResponse(
        id=source.id,
        summaryItemId=source.summary_item_id,
        segmentId=source.segment_id,
        quote=source.quote,
    )


def summary_item_response(
    item_with_sources: SummaryItemWithSources,
) -> SummaryItemResponse:
    """Project an ORM SummaryItem row with its ordered sources onto the C-017 shape."""
    item: SummaryItem = item_with_sources.item
    return SummaryItemResponse(
        id=item.id,
        summaryId=item.summary_id,
        section=cast(SummarySection, item.section),
        text=item.text,
        position=item.position,
        flags=[cast(SummaryFlag, flag) for flag in item.flags],
        genericName=item.generic_name,
        createdAt=item.created_at,
        sources=[summary_source_response(source) for source in item_with_sources.sources],
    )


def get_visit_summary_response(view: SummaryView) -> GetVisitSummaryResponse:
    """Build the full C-017 response from the summary service view."""
    return GetVisitSummaryResponse(
        summary=visit_summary_response(view.summary),
        items=[summary_item_response(item) for item in view.items],
    )
