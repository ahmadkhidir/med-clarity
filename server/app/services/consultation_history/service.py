"""Session-scoped consultation history for FEAT-011 (C-005, NFR-021)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.jobs.clock import Clock
from app.models.consultation import AccessLink, Consultation
from app.models.summary import SummaryItem, VisitSummary
from app.services.consent.access import session_link_candidate_hashes


@dataclass(frozen=True)
class ConsultationHistoryRow:
    """One visible Consultation plus its medicine names from the ready summary (C-005)."""

    consultation: Consultation
    medicines: list[str]


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("history timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


class ConsultationHistoryService:
    """List the consultations bound to one browser session key, newest first."""

    def __init__(self, *, session: Session, settings: Settings, clock: Clock) -> None:
        self._session = session
        self._settings = settings
        self._clock = clock

    def _now(self) -> datetime:
        return _utc(self._clock.now())

    def list_consultations(self, session_key: str) -> list[ConsultationHistoryRow]:
        """Return non-deleted, unexpired rows owned by `session_key` (C-005, FEAT-011).

        Ownership is proved by recomputing the session-derived access-link hash for each
        candidate row, exactly as consultation-scoped access does; a row from another session
        never matches. Medicine names come from the ready visit summary's `medicines`
        section in position order and are empty when there is no ready summary.
        """
        now = self._now()
        consultations = list(
            self._session.scalars(
                select(Consultation)
                .where(
                    Consultation.status != "deleted",
                    Consultation.retention_expires_at > now,
                )
                .order_by(Consultation.created_at.desc(), Consultation.id.desc())
            )
        )
        if not consultations:
            return []

        consultation_ids = [consultation.id for consultation in consultations]
        links_by_consultation: dict[str, list[AccessLink]] = {
            consultation_id: [] for consultation_id in consultation_ids
        }
        for link in self._session.scalars(
            select(AccessLink).where(AccessLink.consultation_id.in_(consultation_ids))
        ):
            links_by_consultation.setdefault(link.consultation_id, []).append(link)

        owned: list[Consultation] = []
        for consultation in consultations:
            candidate_hashes = session_link_candidate_hashes(
                consultation, session_key, self._settings
            )
            if any(
                link.token_hash in candidate_hashes
                and link.revoked_at is None
                and _utc(link.expires_at) > now
                for link in links_by_consultation.get(consultation.id, [])
            ):
                owned.append(consultation)
        if not owned:
            return []

        medicines_by_consultation = self._medicines_by_consultation(
            [consultation.id for consultation in owned]
        )
        return [
            ConsultationHistoryRow(
                consultation=consultation,
                medicines=medicines_by_consultation.get(consultation.id, []),
            )
            for consultation in owned
        ]

    def _medicines_by_consultation(
        self, consultation_ids: list[str]
    ) -> dict[str, list[str]]:
        """Map each consultation to its ready medicines-section item texts in position order."""
        summaries = list(
            self._session.scalars(
                select(VisitSummary).where(
                    VisitSummary.consultation_id.in_(consultation_ids),
                    VisitSummary.status == "ready",
                )
            )
        )
        if not summaries:
            return {}
        summary_by_id = {summary.id: summary for summary in summaries}
        medicines: dict[str, list[str]] = {}
        items = self._session.scalars(
            select(SummaryItem)
            .where(
                SummaryItem.summary_id.in_(list(summary_by_id)),
                SummaryItem.section == "medicines",
            )
            .order_by(
                SummaryItem.position.asc(),
                SummaryItem.created_at.asc(),
                SummaryItem.id.asc(),
            )
        )
        for item in items:
            summary = summary_by_id[item.summary_id]
            medicines.setdefault(summary.consultation_id, []).append(item.text)
        return medicines
