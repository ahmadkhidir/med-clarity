"""Explanation read and retry service for C-018 and C-020 (FEAT-005)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import case, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import new_id
from app.jobs.clock import Clock
from app.models.consultation import ConsentRecord, Consultation
from app.models.explanation import (
    Explanation,
    ExplanationCitation,
    ExplanationJob,
    ExplanationStatement,
)
from app.models.recording import TranscriptSegment
from app.models.summary import SummaryItem, VisitSummary
from app.services.consent.access import AccessContext
from app.services.explanation.keys import INITIAL_LANGUAGE, explanation_idempotency_key

logger = logging.getLogger("medclarity.explanation")

_SECTION_ORDER = case(
    (ExplanationStatement.section == "condition", 0),
    (ExplanationStatement.section == "tests", 1),
    (ExplanationStatement.section == "medicines", 2),
    (ExplanationStatement.section == "follow_up", 3),
    (ExplanationStatement.section == "warning_signs", 4),
    else_=5,
)
_REFERENCE_FIELD_ORDER = {"uses": 0, "warnings": 1, "dose": 2}


class ExplanationServiceError(Exception):
    """Status-only explanation operation failure translated to the shared HTTP envelope."""

    def __init__(
        self,
        status_code: int,
        *,
        message: str | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(f"explanation operation failed with status {status_code}")
        self.status_code = status_code
        self.message = message
        self.retryable = retryable


@dataclass(frozen=True)
class ExplanationStatementWithCitations:
    """One ordered ExplanationStatement plus its supporting citation rows."""

    statement: ExplanationStatement
    citations: list[ExplanationCitation]


@dataclass(frozen=True)
class ExplanationView:
    """Ready Explanation plus ordered statements and citations for C-018."""

    explanation: Explanation
    statements: list[ExplanationStatementWithCitations]


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("explanation timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


def _citation_sort_key(citation: ExplanationCitation) -> tuple[int, float, str, str, str]:
    if citation.segment_id is not None:
        return (
            0,
            float(citation.quote_start_seconds or 0.0),
            citation.segment_id,
            "",
            "",
        )
    return (
        1,
        0.0,
        citation.medicine_reference_id or "",
        str(_REFERENCE_FIELD_ORDER.get(citation.reference_field or "", 9)),
        citation.quote,
    )


class ExplanationService:
    """Read ready grounded explanations and re-queue failed explanation generation."""

    def __init__(self, *, session: Session, clock: Clock) -> None:
        self._session = session
        self._clock = clock

    def _now(self) -> datetime:
        return _utc(self._clock.now())

    def _load_live_consultation(self, consultation_id: str) -> Consultation:
        consultation = self._session.get(Consultation, consultation_id)
        if consultation is None:
            raise ExplanationServiceError(404)
        consent = self._session.scalar(
            select(ConsentRecord).where(
                ConsentRecord.consultation_id == consultation_id
            )
        )
        if (
            consultation.status == "deleted"
            or (consent is not None and consent.revoked_at is not None)
            or _utc(consultation.retention_expires_at) <= self._now()
        ):
            raise ExplanationServiceError(410)
        return consultation

    def get_explanation(
        self, access: AccessContext, language: str = INITIAL_LANGUAGE
    ) -> ExplanationView:
        """Return a ready explanation with ordered statements and citations (C-018)."""
        consultation = self._load_live_consultation(access.consultation.id)
        explanation = self._session.scalar(
            select(Explanation).where(
                Explanation.consultation_id == consultation.id,
                Explanation.language == language,
            )
        )
        if explanation is None:
            raise ExplanationServiceError(404)
        summary = self._session.scalar(
            select(VisitSummary).where(
                VisitSummary.consultation_id == consultation.id
            )
        )
        if summary is not None and summary.status == "ready":
            has_item = (
                self._session.scalar(
                    select(SummaryItem.id)
                    .where(SummaryItem.summary_id == summary.id)
                    .limit(1)
                )
                is not None
            )
            if not has_item:
                raise ExplanationServiceError(404)
        if explanation.status == "pending":
            raise ExplanationServiceError(
                409,
                message="The explanation is still being generated.",
                retryable=False,
            )
        if explanation.status == "failed":
            raise ExplanationServiceError(
                409,
                message="The explanation is unavailable.",
                retryable=True,
            )
        if explanation.status != "ready":
            raise ExplanationServiceError(409)

        statement_rows = list(
            self._session.scalars(
                select(ExplanationStatement)
                .where(ExplanationStatement.explanation_id == explanation.id)
                .order_by(
                    _SECTION_ORDER,
                    ExplanationStatement.position.asc(),
                    ExplanationStatement.created_at.asc(),
                    ExplanationStatement.id.asc(),
                )
            )
        )
        citation_map: dict[str, list[ExplanationCitation]] = {
            statement.id: [] for statement in statement_rows
        }
        if statement_rows:
            citations = self._session.scalars(
                select(ExplanationCitation).where(
                    ExplanationCitation.statement_id.in_(
                        [statement.id for statement in statement_rows]
                    )
                )
            )
            for citation in citations:
                citation_map.setdefault(citation.statement_id, []).append(citation)
        views: list[ExplanationStatementWithCitations] = []
        for statement in statement_rows:
            statement_citations = sorted(
                citation_map.get(statement.id, []),
                key=_citation_sort_key,
            )
            views.append(
                ExplanationStatementWithCitations(
                    statement=statement,
                    citations=statement_citations,
                )
            )
        return ExplanationView(explanation=explanation, statements=views)

    def retry_explanation(self, access: AccessContext) -> Consultation:
        """Re-queue a failed explanation while the summary and transcript are retained (C-020)."""
        now = self._now()
        consultation = self._load_live_consultation(access.consultation.id)
        summary = self._session.scalar(
            select(VisitSummary).where(
                VisitSummary.consultation_id == consultation.id
            )
        )
        if summary is None or summary.status != "ready":
            raise ExplanationServiceError(409)
        item_count = self._session.scalar(
            select(SummaryItem.id)
            .where(SummaryItem.summary_id == summary.id)
            .limit(1)
        )
        if item_count is None:
            raise ExplanationServiceError(409)

        explanation = self._session.scalar(
            select(Explanation).where(
                Explanation.consultation_id == consultation.id,
                Explanation.language == INITIAL_LANGUAGE,
            )
        )
        if explanation is None:
            raise ExplanationServiceError(409)
        if explanation.status != "failed" or consultation.status != "failed":
            raise ExplanationServiceError(409)

        transcript_exists = (
            self._session.scalar(
                select(TranscriptSegment.id)
                .where(TranscriptSegment.consultation_id == consultation.id)
                .limit(1)
            )
            is not None
        )
        if not transcript_exists:
            raise ExplanationServiceError(409)

        key = explanation_idempotency_key(consultation.id, INITIAL_LANGUAGE)
        job = self._session.scalar(
            select(ExplanationJob).where(ExplanationJob.idempotency_key == key)
        )
        if job is None:
            job = ExplanationJob(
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

        statement_ids = select(ExplanationStatement.id).where(
            ExplanationStatement.explanation_id == explanation.id
        )
        self._session.execute(
            delete(ExplanationCitation).where(
                ExplanationCitation.statement_id.in_(statement_ids)
            )
        )
        self._session.execute(
            delete(ExplanationStatement).where(
                ExplanationStatement.explanation_id == explanation.id
            )
        )
        explanation.status = "pending"
        explanation.updated_at = now
        consultation.status = "processing"
        consultation.updated_at = now
        try:
            self._session.commit()
        except IntegrityError:
            self._session.rollback()
            raise ExplanationServiceError(409) from None
        except Exception:
            self._session.rollback()
            raise
        logger.info(
            "explanation_retry_queued",
            extra={
                "consultation_id": consultation.id,
                "explanation_id": explanation.id,
                "job_id": job.id,
            },
        )
        return consultation


VisitExplanationService = ExplanationService
