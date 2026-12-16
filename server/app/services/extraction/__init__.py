"""Visit extraction schemas, policy, prompt artifacts, and summary service (FEAT-004)."""

from __future__ import annotations

from app.services.extraction.artifacts import (
    EXTRACTION_PROMPT_VERSION,
    EXTRACTION_SYSTEM_PROMPT,
    ExtractionArtifacts,
    get_extraction_artifacts,
)
from app.services.extraction.policy import (
    ExtractionOutputError,
    PreparedItem,
    PreparedSource,
    TranscriptSegmentSnapshot,
    build_prepared_items,
)
from app.services.extraction.schema import (
    EXTRACTION_SCHEMA_VERSION,
    ExtractedItem,
    ExtractedSource,
    ExtractionOutput,
    extraction_response_schema,
)
from app.services.extraction.service import (
    SummaryItemWithSources,
    SummaryService,
    SummaryServiceError,
    SummaryView,
    VisitSummaryService,
)

__all__ = [
    "EXTRACTION_PROMPT_VERSION",
    "EXTRACTION_SCHEMA_VERSION",
    "EXTRACTION_SYSTEM_PROMPT",
    "ExtractedItem",
    "ExtractedSource",
    "ExtractionArtifacts",
    "ExtractionOutput",
    "ExtractionOutputError",
    "PreparedItem",
    "PreparedSource",
    "SummaryItemWithSources",
    "SummaryService",
    "SummaryServiceError",
    "SummaryView",
    "TranscriptSegmentSnapshot",
    "VisitSummaryService",
    "build_prepared_items",
    "extraction_response_schema",
    "get_extraction_artifacts",
]
