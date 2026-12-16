"""Visit summary read and retry service for C-017 and C-028 (FEAT-004)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import case, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import new_id
from app.jobs.clock import Clock
from app.models.consultation import ConsentRecord, Consultation
from app.models.extraction import VisitExtractionJob
from app.models.recording import TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary
from app.services.consent.access import AccessContext
from app.services.extraction.keys import visit_extraction_idempotency_key

logger = logging.getLogger("medclarity.extraction")

_SECTION_ORDER = case(
    (SummaryItem.section == "condition", 0),
    (SummaryItem.section == "tests", 1),
    (SummaryItem.section == "medicines", 2),
    (SummaryItem.section == "follow_up", 3),
    (SummaryItem.section == "warning_signs", 4),
    else_=5,
)


class SummaryServiceError(Exception):
    """Status-only summary operation failure translated to the shared HTTP envelope."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"summary operation failed with status {status_code}")
        self.status_code = status_code


@dataclass(frozen=True)
class SummaryItemWithSources:
    """One ordered SummaryItem plus its supporting SummarySource rows."""

    item: SummaryItem
    sources: list[SummarySource]


@dataclass(frozen=True)
class SummaryView:
    """Ready VisitSummary plus ordered items and sources for C-017."""

    summary: VisitSummary
    items: list[SummaryItemWithSources]


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("summary timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


class SummaryService:
    """Read ready summaries and re-queue failed visit extraction."""

    def __init__(self, *, session: Session, clock: Clock) -> None:
        self._session = session
        self._clock = clock

    def _now(self) -> datetime:
        return _utc(self._clock.now())

    def _load_live_consultation(self, consultation_id: str) -> Consultation:
        consultation = self._session.get(Consultation, consultation_id)
        if consultation is None:
            raise SummaryServiceError(404)
        consent = self._session.scalar(
            select(ConsentRecord).where(ConsentRecord.consultation_id == consultation_id)
        )
        if (
            consultation.status == "deleted"
            or (consent is not None and consent.revoked_at is not None)
            or _utc(consultation.retention_expires_at) <= self._now()
        ):
            raise SummaryServiceError(410)
        return consultation

    def get_summary(self, access: AccessContext) -> SummaryView:
        """Return a ready summary with ordered items and sources, or raise 409/410 (C-017)."""
        consultation = self._load_live_consultation(access.consultation.id)
        summary = self._session.scalar(
            select(VisitSummary).where(VisitSummary.consultation_id == consultation.id)
        )
        if summary is None or summary.status != "ready":
            raise SummaryServiceError(409)

        item_rows = list(
            self._session.scalars(
                select(SummaryItem)
                .where(SummaryItem.summary_id == summary.id)
                .order_by(
                    _SECTION_ORDER,
                    SummaryItem.position.asc(),
                    SummaryItem.created_at.asc(),
                    SummaryItem.id.asc(),
                )
            )
        )
        source_map: dict[str, list[SummarySource]] = {item.id: [] for item in item_rows}
        if item_rows:
            sources = self._session.scalars(
                select(SummarySource)
                .join(
                    TranscriptSegment,
                    TranscriptSegment.id == SummarySource.segment_id,
                )
                .where(
                    SummarySource.summary_item_id.in_([item.id for item in item_rows])
                )
                .order_by(
                    TranscriptSegment.start_seconds.asc(),
                    SummarySource.id.asc(),
                )
            )
            for source in sources:
                source_map.setdefault(source.summary_item_id, []).append(source)
        return SummaryView(
            summary=summary,
            items=[
                SummaryItemWithSources(
                    item=item,
                    sources=source_map.get(item.id, []),
                )
                for item in item_rows
            ],
        )

    def retry_summary(self, access: AccessContext) -> Consultation:
        """Re-queue extraction for a failed summary while the transcript is retained (C-028)."""
        now = self._now()
        consultation = self._load_live_consultation(access.consultation.id)
        summary = self._session.scalar(
            select(VisitSummary).where(VisitSummary.consultation_id == consultation.id)
        )
        if summary is None:
            raise SummaryServiceError(409)
        if summary.status != "failed" or consultation.status != "failed":
            raise SummaryServiceError(409)

        transcript_exists = (
            self._session.scalar(
                select(TranscriptSegment.id)
                .where(TranscriptSegment.consultation_id == consultation.id)
                .limit(1)
            )
            is not None
        )
        if not transcript_exists:
            raise SummaryServiceError(409)

        key = visit_extraction_idempotency_key(consultation.id)
        job = self._session.scalar(
            select(VisitExtractionJob).where(
                VisitExtractionJob.idempotency_key == key
            )
        )
        if job is None:
            job = VisitExtractionJob(
                id=new_id(),
                consultation_id=consultation.id,
                recording_id=None,
                idempotency_key=key,
                status="queued",
                attempts=0,
                next_attempt_at=now,
                lease_expires_at=None,
                last_error_code=None,
                outcome=None,
                created_at=now,
                updated_at=now,
            )
            self._session.add(job)
        else:
            job.status = "queued"
            job.attempts = 0
            job.next_attempt_at = now
            job.lease_expires_at = None
            job.last_error_code = None
            job.outcome = None
            job.updated_at = now
        summary.status = "pending"
        summary.updated_at = now
        consultation.status = "processing"
        consultation.updated_at = now
        try:
            self._session.commit()
        except IntegrityError:
            self._session.rollback()
            raise SummaryServiceError(409) from None
        except Exception:
            self._session.rollback()
            raise
        logger.info(
            "visit_summary_retry_queued",
            extra={
                "consultation_id": consultation.id,
                "summary_id": summary.id,
                "job_id": job.id,
            },
        )
        return consultation


VisitSummaryService = SummaryService
