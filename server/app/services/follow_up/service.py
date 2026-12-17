"""Follow-up conversation persistence and answer pipeline for C-022 and C-023.

The service enforces consultation lifecycle and consent gates, resolves deterministic FEAT-009
triggers before any provider call, calls the pinned language-model adapter outside database
transactions with bounded retries, validates and grounds model output through the server policy,
and atomically stores one exchange identified by the transport request token. Logs carry only
pseudonymous identifiers, event names, and fixed error codes; no question, answer, transcript, or
reference text enters logs or error responses.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.adapters.language_model import (
    LanguageModelAdapter,
    LanguageModelError,
    LanguageModelRequest,
)
from app.core.config import Settings
from app.db.base import new_id
from app.jobs.clock import Clock
from app.models.consultation import ConsentRecord, Consultation
from app.models.conversation import Message, MessageCitation
from app.models.explanation import Explanation, ExplanationStatement
from app.models.medicine import MedicineReference
from app.models.recording import TranscriptSegment
from app.models.summary import SummaryItem, SummarySource, VisitSummary
from app.services.consent.access import AccessContext
from app.services.explanation.grounding import resolve_matched_references
from app.services.explanation.policy import (
    MatchedReferenceSnapshot,
    SummaryItemSnapshot,
    SummarySourceSnapshot,
)
from app.services.follow_up.artifacts import get_follow_up_artifacts
from app.services.follow_up.models import (
    FOLLOW_UP_IDEMPOTENCY_PREFIX,
    FollowUpRequest,
)
from app.services.follow_up.policy import (
    FollowUpContext,
    FollowUpOutputError,
    MedicineItemContext,
    PreparedReply,
    ReferenceSnapshot,
    SegmentSnapshot,
    SummaryItemData,
    build_follow_up_reply,
    deterministic_reply,
)

logger = logging.getLogger("medclarity.follow_up")

SUPPORTED_LANGUAGES = frozenset({"en-NG", "pcm", "ha", "yo", "ig"})
_RATE_WINDOW = timedelta(seconds=60)
_PENDING_LEASE = timedelta(seconds=60)
_REFERENCE_FIELD_ORDER = {"uses": 0, "warnings": 1, "dose": 2}
_NAME_STOPWORDS = frozenset(
    {"medicine", "medicines", "medication", "drug", "drugs", "tablet", "tablets", "pill", "pills"}
)


class FollowUpServiceError(Exception):
    """Status-only follow-up failure translated to the shared HTTP error envelope."""

    def __init__(
        self,
        status_code: int,
        *,
        message: str | None = None,
        retryable: bool = False,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(f"follow-up operation failed with status {status_code}")
        self.status_code = status_code
        self.message = message
        self.retryable = retryable
        self.retry_after = retry_after


@dataclass(frozen=True)
class ConversationMessageWithCitations:
    """One stored Message and its ordered MessageCitation rows (C-022)."""

    message: Message
    citations: list[MessageCitation]


@dataclass(frozen=True)
class ConversationView:
    """Stored conversation ordered oldest to newest for C-022."""

    messages: list[ConversationMessageWithCitations]


@dataclass(frozen=True)
class FollowUpExchangeView:
    """Stored patient question, agent reply, and reply citations for C-023."""

    patient_message: Message
    reply: Message
    citations: list[MessageCitation]


@dataclass(frozen=True)
class _Claim:
    request_id: str
    consultation_id: str
    request_token_hash: str
    context: FollowUpContext


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("follow-up timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


def _hash_request_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _request_key(consultation_id: str, token_hash: str) -> str:
    return f"{FOLLOW_UP_IDEMPOTENCY_PREFIX}{consultation_id}:{token_hash}"


def _follow_up_message_ids(
    consultation_id: str, token_hash: str
) -> tuple[str, str]:
    namespace = uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"medclarity:follow-up:{consultation_id}:{token_hash}",
    )
    return (
        str(uuid.uuid5(namespace, "patient-question")),
        str(uuid.uuid5(namespace, "agent-reply")),
    )


def _citation_sort_key(citation: MessageCitation) -> tuple[int, float, str, int, str, str]:
    if citation.segment_id is not None:
        return (
            0,
            float(citation.quote_start_seconds or 0.0),
            citation.segment_id,
            0,
            "",
            "",
        )
    return (
        1,
        0.0,
        citation.medicine_reference_id or "",
        _REFERENCE_FIELD_ORDER.get(citation.reference_field or "", 9),
        citation.quote,
        citation.id,
    )


def _normalized_name(value: str) -> str:
    return " ".join(
        "".join(
            character if character.isalnum() or character.isspace() else " "
            for character in value.lower()
        ).split()
    )


class FollowUpService:
    """Read and append a consultation's grounded follow-up conversation (C-022, C-023)."""

    def __init__(
        self,
        *,
        session: Session,
        clock: Clock,
        settings: Settings,
        language_model: LanguageModelAdapter | None = None,
    ) -> None:
        self._session = session
        self._clock = clock
        self._settings = settings
        self._language_model = language_model

    def _now(self) -> datetime:
        return _utc(self._clock.now())

    def _live_consultation(self, consultation_id: str) -> Consultation:
        consultation = self._session.get(Consultation, consultation_id)
        if consultation is None:
            raise FollowUpServiceError(404)
        if (
            consultation.status == "deleted"
            or _utc(consultation.retention_expires_at) <= self._now()
        ):
            raise FollowUpServiceError(410)
        return consultation

    def _require_granted_consent(self, consultation_id: str) -> ConsentRecord:
        record = self._session.scalar(
            select(ConsentRecord).where(ConsentRecord.consultation_id == consultation_id)
        )
        if (
            record is None
            or not record.patient_consented
            or not record.clinician_consented
            or record.declined_at is not None
            or record.revoked_at is not None
        ):
            raise FollowUpServiceError(403)
        return record

    def _load_ready_context(
        self,
        consultation_id: str,
        *,
        question_text: str,
        language: str,
    ) -> FollowUpContext:
        summary = self._session.scalar(
            select(VisitSummary).where(VisitSummary.consultation_id == consultation_id)
        )
        if summary is None or summary.status != "ready":
            raise FollowUpServiceError(409)
        item_rows = list(
            self._session.scalars(
                select(SummaryItem).where(SummaryItem.summary_id == summary.id)
            )
        )
        if not item_rows:
            # A ready summary with zero items creates no Explanation and does not accept follow-up.
            raise FollowUpServiceError(409)

        explanations = list(
            self._session.scalars(
                select(Explanation).where(Explanation.consultation_id == consultation_id)
            )
        )
        ready_explanations = [
            explanation for explanation in explanations if explanation.status == "ready"
        ]
        if not ready_explanations:
            raise FollowUpServiceError(409)
        ready_explanations.sort(
            key=lambda explanation: (
                0 if explanation.language == "en-NG" else 1,
                0 if explanation.language == language else 1,
                explanation.language,
                explanation.id,
            )
        )
        explanation = ready_explanations[0]
        statements = list(
            self._session.scalars(
                select(ExplanationStatement)
                .where(ExplanationStatement.explanation_id == explanation.id)
                .order_by(
                    ExplanationStatement.position.asc(),
                    ExplanationStatement.created_at.asc(),
                    ExplanationStatement.id.asc(),
                )
            )
        )

        item_rows.sort(
            key=lambda item: (
                _section_rank(item.section),
                item.position,
                item.id,
            )
        )
        item_ids = [item.id for item in item_rows]
        source_map: dict[str, list[SummarySource]] = {item_id: [] for item_id in item_ids}
        if item_ids:
            sources = self._session.scalars(
                select(SummarySource).where(SummarySource.summary_item_id.in_(item_ids))
            )
            for source in sources:
                source_map.setdefault(source.summary_item_id, []).append(source)

        summary_snapshots: list[SummaryItemSnapshot] = []
        for item in item_rows:
            sources_for_item = source_map.get(item.id, [])
            summary_snapshots.append(
                SummaryItemSnapshot(
                    id=item.id,
                    section=item.section,
                    text=item.text,
                    position=item.position,
                    flags=tuple(str(flag) for flag in item.flags),
                    generic_name=item.generic_name,
                    sources=tuple(
                        SummarySourceSnapshot(
                            segment_id=source.segment_id, quote=source.quote
                        )
                        for source in sources_for_item
                    ),
                )
            )
        matched_references = resolve_matched_references(
            self._session, summary_snapshots
        )

        segment_rows = list(
            self._session.scalars(
                select(TranscriptSegment)
                .where(TranscriptSegment.consultation_id == consultation_id)
                .order_by(
                    TranscriptSegment.start_seconds.asc(),
                    TranscriptSegment.created_at.asc(),
                    TranscriptSegment.id.asc(),
                )
            )
        )
        segments = tuple(
            SegmentSnapshot(
                id=segment.id,
                speaker=segment.speaker,
                start_seconds=segment.start_seconds,
                end_seconds=segment.end_seconds,
                text=segment.text,
                confidence=segment.confidence,
                unclear=segment.unclear,
            )
            for segment in segment_rows
        )

        allowed_references: dict[str, ReferenceSnapshot] = {}
        medicine_items: list[MedicineItemContext] = []
        for item in item_rows:
            if item.section != "medicines":
                continue
            match = matched_references.get(item.id)
            reference: ReferenceSnapshot | None = None
            if match is not None:
                reference = ReferenceSnapshot(
                    id=match.reference.id,
                    generic_name=match.reference.generic_name,
                    brand_names=tuple(match.reference.brand_names),
                    uses=match.reference.uses,
                    warnings=tuple(match.reference.warnings),
                    dose=match.reference.dose,
                )
                allowed_references[reference.id] = reference
            names = self._medicine_names(item, match)
            display_name = (
                (item.generic_name or "").strip()
                or (match.matched_name if match is not None else "")
                or (names[0] if names else "")
                or item.text[:100]
            )
            medicine_items.append(
                MedicineItemContext(
                    item_id=item.id,
                    text=item.text,
                    flags=tuple(str(flag) for flag in item.flags),
                    names=names,
                    display_name=display_name,
                    reference=reference,
                    matched_name=match.matched_name if match is not None else None,
                    source_segment_ids=tuple(
                        source.segment_id for source in source_map.get(item.id, [])
                    ),
                )
            )

        return FollowUpContext(
            question_text=question_text,
            language=language,
            emergency_number=self._settings.emergency_number,
            segments=segments,
            explanation_statements=tuple(statement.text for statement in statements),
            medicine_items=tuple(medicine_items),
            allowed_references=allowed_references,
            summary_items=tuple(
                SummaryItemData(
                    item_id=item.id,
                    section=item.section,
                    text=item.text,
                    position=item.position,
                    flags=tuple(str(flag) for flag in item.flags),
                    generic_name=item.generic_name,
                )
                for item in item_rows
            ),
        )

    @staticmethod
    def _medicine_names(
        item: SummaryItem, match: MatchedReferenceSnapshot | None
    ) -> tuple[str, ...]:
        names: list[str] = []
        seen: set[str] = set()

        def _add(value: str | None) -> None:
            if not value:
                return
            stripped = value.strip()
            normalized = _normalized_name(stripped)
            if not normalized or normalized in seen or normalized in _NAME_STOPWORDS:
                return
            seen.add(normalized)
            names.append(stripped)

        _add(item.generic_name)
        if match is not None:
            _add(match.reference.generic_name)
            for brand in match.reference.brand_names:
                _add(brand)
            _add(match.matched_name)
        if not names:
            chunk = re.split(
                r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml)\b|"
                r"\b(?:mg|mcg|tablet|capsule|pill|once|twice|daily|every|take|use)\b",
                item.text,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0].strip(" ,.;:-")
            if chunk and len(chunk) <= 100:
                _add(chunk)
            tokens = item.text.split()
            if tokens:
                _add(tokens[0].strip(".,;:-"))
        return tuple(names)

    def get_conversation(self, access: AccessContext) -> ConversationView:
        """Return stored messages and citations ordered oldest to newest (C-022)."""
        consultation = self._live_consultation(access.consultation.id)
        messages = list(
            self._session.scalars(
                select(Message)
                .where(Message.consultation_id == consultation.id)
                .order_by(
                    Message.created_at.asc(),
                    case((Message.role == "patient", 0), else_=1),
                    Message.id.asc(),
                )
            )
        )
        citation_map: dict[str, list[MessageCitation]] = {
            message.id: [] for message in messages
        }
        if messages:
            citations = self._session.scalars(
                select(MessageCitation).where(
                    MessageCitation.message_id.in_([message.id for message in messages])
                )
            )
            for citation in citations:
                citation_map.setdefault(citation.message_id, []).append(citation)
        return ConversationView(
            messages=[
                ConversationMessageWithCitations(
                    message=message,
                    citations=sorted(
                        citation_map.get(message.id, []), key=_citation_sort_key
                    ),
                )
                for message in messages
            ]
        )

    def ask_follow_up(
        self,
        access: AccessContext,
        *,
        text: str,
        language: str,
        request_token: str,
    ) -> FollowUpExchangeView:
        """Classify, ground, and atomically store one follow-up exchange (C-023)."""
        question = text.strip()
        if not question or len(text) > 4000:
            raise FollowUpServiceError(422)
        if language not in SUPPORTED_LANGUAGES:
            raise FollowUpServiceError(422)
        if (
            not request_token
            or not request_token.strip()
            or len(request_token) > 128
        ):
            raise FollowUpServiceError(422)

        consultation = self._live_consultation(access.consultation.id)
        self._require_granted_consent(consultation.id)
        token_hash = _hash_request_token(request_token)
        now = self._now()

        existing = self._find_request(consultation.id, token_hash)
        if existing is not None and existing.status == "completed":
            return self._load_stored_exchange(consultation.id, token_hash)
        if (
            existing is not None
            and existing.status == "processing"
            and _utc(existing.updated_at) > now - _PENDING_LEASE
        ):
            raise FollowUpServiceError(
                429,
                retry_after=self._settings.follow_up_concurrency_retry_after_seconds,
            )

        context = self._load_ready_context(
            consultation.id, question_text=question, language=language
        )
        self._enforce_rate_limit(consultation.id, token_hash, now)
        request_id = self._claim_request(
            consultation, token_hash, existing, now
        )
        claim = _Claim(
            request_id=request_id,
            consultation_id=consultation.id,
            request_token_hash=token_hash,
            context=context,
        )

        prepared = deterministic_reply(context)
        if prepared is None:
            prepared = self._generate_model_reply(claim)
        if prepared is None:
            self._mark_request_failed(
                claim.request_id, "provider_unavailable", self._now()
            )
            raise FollowUpServiceError(502, retryable=True)
        return self._persist_exchange(claim, prepared)

    def _find_request(
        self, consultation_id: str, token_hash: str
    ) -> FollowUpRequest | None:
        return self._session.scalar(
            select(FollowUpRequest).where(
                FollowUpRequest.idempotency_key == _request_key(consultation_id, token_hash)
            )
        )

    def _enforce_rate_limit(
        self, consultation_id: str, token_hash: str, now: datetime
    ) -> None:
        window_start = now - _RATE_WINDOW
        other_request = (
            FollowUpRequest.consultation_id == consultation_id,
            FollowUpRequest.idempotency_key.like(
                f"{FOLLOW_UP_IDEMPOTENCY_PREFIX}%"
            ),
            FollowUpRequest.idempotency_key != _request_key(consultation_id, token_hash),
        )
        recent_count = int(
            self._session.scalar(
                select(func.count())
                .select_from(FollowUpRequest)
                .where(*other_request, FollowUpRequest.created_at > window_start)
            )
            or 0
        )
        if recent_count >= self._settings.follow_up_max_requests_per_minute:
            oldest = self._session.scalar(
                select(func.min(FollowUpRequest.created_at)).where(
                    *other_request,
                    FollowUpRequest.created_at > window_start,
                )
            )
            retry_after = 1
            if oldest is not None:
                remaining = (_utc(oldest) + _RATE_WINDOW - now).total_seconds()
                retry_after = max(1, math.ceil(remaining))
            raise FollowUpServiceError(429, retry_after=retry_after)
        active_cutoff = now - _PENDING_LEASE
        active_count = int(
            self._session.scalar(
                select(func.count())
                .select_from(FollowUpRequest)
                .where(
                    *other_request,
                    FollowUpRequest.status == "processing",
                    FollowUpRequest.updated_at > active_cutoff,
                )
            )
            or 0
        )
        if active_count >= self._settings.follow_up_max_concurrent_requests:
            raise FollowUpServiceError(
                429,
                retry_after=self._settings.follow_up_concurrency_retry_after_seconds,
            )

    def _claim_request(
        self,
        consultation: Consultation,
        token_hash: str,
        existing: FollowUpRequest | None,
        now: datetime,
    ) -> str:
        if existing is not None:
            if existing.status == "completed":
                return existing.id
            existing.status = "processing"
            existing.attempts = existing.attempts + 1
            existing.next_attempt_at = now
            existing.lease_expires_at = None
            existing.last_error_code = None
            existing.outcome = None
            existing.created_at = now
            existing.updated_at = now
            try:
                self._session.commit()
            except Exception:
                self._session.rollback()
                raise FollowUpServiceError(500, retryable=True) from None
            return existing.id
        request_row = FollowUpRequest(
            id=new_id(),
            consultation_id=consultation.id,
            recording_id=None,
            idempotency_key=_request_key(consultation.id, token_hash),
            status="processing",
            attempts=1,
            next_attempt_at=now,
            lease_expires_at=None,
            last_error_code=None,
            outcome=None,
            created_at=now,
            updated_at=now,
        )
        try:
            self._session.add(request_row)
            self._session.commit()
            return request_row.id
        except IntegrityError:
            self._session.rollback()
            raced = self._find_request(consultation.id, token_hash)
            if raced is not None and raced.status == "completed":
                return raced.id
            raise FollowUpServiceError(
                429,
                retry_after=self._settings.follow_up_concurrency_retry_after_seconds,
            ) from None
        except Exception:
            self._session.rollback()
            raise FollowUpServiceError(500, retryable=True) from None

    def _request_data(self, context: FollowUpContext) -> dict[str, object]:
        references = sorted(
            context.allowed_references.values(), key=lambda reference: reference.id
        )
        return {
            "language": context.language,
            "question": context.question_text,
            "explanationStatements": list(context.explanation_statements),
            "summaryItems": [
                {
                    "itemId": item.item_id,
                    "section": item.section,
                    "text": item.text,
                    "position": item.position,
                    "flags": list(item.flags),
                    "genericName": item.generic_name,
                }
                for item in context.summary_items
            ],
            "transcript": [
                {
                    "segmentId": segment.id,
                    "speaker": segment.speaker,
                    "startSeconds": segment.start_seconds,
                    "endSeconds": segment.end_seconds,
                    "text": segment.text,
                    "confidence": segment.confidence,
                    "unclear": segment.unclear,
                }
                for segment in context.segments
            ],
            "medicineItems": [
                {
                    "itemId": medicine.item_id,
                    "text": medicine.text,
                    "flags": list(medicine.flags),
                    "names": list(medicine.names),
                    "matchedReferenceId": (
                        medicine.reference.id if medicine.reference is not None else None
                    ),
                }
                for medicine in context.medicine_items
            ],
            "matchedMedicineReferences": [
                {
                    "medicineReferenceId": reference.id,
                    "genericName": reference.generic_name,
                    "brandNames": list(reference.brand_names),
                    "uses": reference.uses,
                    "warnings": list(reference.warnings),
                    "dose": reference.dose,
                }
                for reference in references
            ],
            "emergencyNumber": context.emergency_number,
        }

    def _generate_model_reply(self, claim: _Claim) -> PreparedReply | None:
        adapter = self._language_model
        if adapter is None:
            logger.warning(
                "follow_up_failed",
                extra={
                    "consultation_id": claim.consultation_id,
                    "request_id": claim.request_id,
                    "error_code": "provider_unavailable",
                    "attempt": 0,
                },
            )
            return None
        artifacts = get_follow_up_artifacts()
        request = LanguageModelRequest(
            system_prompt=artifacts.system_prompt,
            prompt_version=artifacts.prompt_version,
            schema_version=artifacts.schema_version,
            response_schema=artifacts.response_schema,
            data=self._request_data(claim.context),
            idempotency_key=(
                f"follow-up:{claim.consultation_id}:{claim.request_token_hash}"
            ),
        )
        deadline = time.monotonic() + self._settings.follow_up_latency_budget_seconds
        last_error = "provider_error"
        max_attempts = self._settings.follow_up_max_attempts
        for attempt in range(1, max_attempts + 1):
            try:
                raw_output = adapter.generate(request)
            except LanguageModelError as exc:
                last_error = exc.code
            except Exception:
                last_error = "provider_error"
            else:
                try:
                    return build_follow_up_reply(raw_output, claim.context)
                except FollowUpOutputError as exc:
                    last_error = exc.code
                except Exception:
                    last_error = "output_validation_error"
            if attempt >= max_attempts or time.monotonic() >= deadline:
                break
            delay = self._settings.follow_up_backoff_base_seconds * (2 ** (attempt - 1))
            if delay > 0:
                time.sleep(min(delay, 5.0))
        self._mark_request_failed(claim.request_id, last_error, self._now())
        logger.warning(
            "follow_up_failed",
            extra={
                "consultation_id": claim.consultation_id,
                "request_id": claim.request_id,
                "error_code": last_error,
                "attempt": max_attempts,
            },
        )
        return None

    def _mark_request_failed(
        self, request_id: str, error_code: str, now: datetime
    ) -> None:
        try:
            request_row = self._session.get(FollowUpRequest, request_id)
            if request_row is not None and request_row.status == "processing":
                request_row.status = "failed"
                request_row.last_error_code = error_code[:64]
                request_row.lease_expires_at = None
                request_row.updated_at = now
                self._session.commit()
        except Exception:
            self._session.rollback()

    def _persist_exchange(
        self, claim: _Claim, prepared: PreparedReply
    ) -> FollowUpExchangeView:
        now = self._now()
        try:
            request_row = self._session.scalar(
                select(FollowUpRequest).where(FollowUpRequest.id == claim.request_id)
            )
            if request_row is None:
                raise FollowUpServiceError(410)
            if request_row.status == "completed":
                return self._load_stored_exchange(
                    claim.consultation_id, claim.request_token_hash
                )
            if request_row.status != "processing":
                raise FollowUpServiceError(409)
            consultation = self._session.get(Consultation, claim.consultation_id)
            if (
                consultation is None
                or consultation.status == "deleted"
                or _utc(consultation.retention_expires_at) <= now
            ):
                raise FollowUpServiceError(410)
            consent = self._session.scalar(
                select(ConsentRecord).where(
                    ConsentRecord.consultation_id == claim.consultation_id
                )
            )
            if (
                consent is None
                or not consent.patient_consented
                or not consent.clinician_consented
                or consent.declined_at is not None
                or consent.revoked_at is not None
            ):
                raise FollowUpServiceError(403)
            self._validate_current_sources(consultation.id, prepared)

            latest_created = self._session.scalar(
                select(func.max(Message.created_at)).where(
                    Message.consultation_id == consultation.id
                )
            )
            if latest_created is None:
                patient_created = now
            else:
                latest_utc = _utc(latest_created)
                patient_created = max(now, latest_utc + timedelta(microseconds=1))
            reply_created = patient_created + timedelta(microseconds=1)

            patient_message_id, reply_message_id = _follow_up_message_ids(
                consultation.id, claim.request_token_hash
            )
            patient_message = Message(
                id=patient_message_id,
                consultation_id=consultation.id,
                role="patient",
                kind="question",
                text=claim.context.question_text,
                language=claim.context.language,
                classification=None,
                reason=None,
                next_step=None,
                created_at=patient_created,
            )
            reply_message = Message(
                id=reply_message_id,
                consultation_id=consultation.id,
                role="agent",
                kind=prepared.kind,
                text=prepared.text,
                language=claim.context.language,
                classification=prepared.classification,
                reason=prepared.reason,
                next_step=prepared.next_step,
                created_at=reply_created,
            )
            self._session.add(patient_message)
            self._session.add(reply_message)
            self._session.flush()
            citations: list[MessageCitation] = []
            for prepared_citation in prepared.citations:
                citation = MessageCitation(
                    id=new_id(),
                    message_id=reply_message.id,
                    segment_id=prepared_citation.segment_id,
                    medicine_reference_id=prepared_citation.medicine_reference_id,
                    reference_field=prepared_citation.reference_field,
                    quote=prepared_citation.quote,
                    quote_translation=prepared_citation.quote_translation,
                    quote_language=prepared_citation.quote_language,
                    created_at=reply_created,
                    quote_start_seconds=prepared_citation.quote_start_seconds,
                )
                self._session.add(citation)
                citations.append(citation)
            request_row.status = "completed"
            request_row.last_error_code = None
            request_row.outcome = None
            request_row.lease_expires_at = None
            request_row.updated_at = now
            self._session.commit()
            logger.info(
                "follow_up_answered",
                extra={
                    "consultation_id": consultation.id,
                    "request_id": request_row.id,
                    "message_id": reply_message.id,
                    "classification": prepared.classification,
                    "kind": prepared.kind,
                    "citation_count": len(citations),
                },
            )
            return FollowUpExchangeView(
                patient_message=patient_message,
                reply=reply_message,
                citations=sorted(citations, key=_citation_sort_key),
            )
        except FollowUpServiceError as exc:
            self._session.rollback()
            self._mark_request_failed(
                claim.request_id, f"status_{exc.status_code}", self._now()
            )
            raise
        except IntegrityError:
            self._session.rollback()
            raced = self._session.get(FollowUpRequest, claim.request_id)
            if raced is not None and raced.status == "completed":
                try:
                    return self._load_stored_exchange(
                        claim.consultation_id, claim.request_token_hash
                    )
                except FollowUpServiceError:
                    pass
            self._mark_request_failed(claim.request_id, "persistence_error", self._now())
            raise FollowUpServiceError(500, retryable=True) from None
        except Exception:
            self._session.rollback()
            self._mark_request_failed(claim.request_id, "persistence_error", self._now())
            raise FollowUpServiceError(500, retryable=True) from None

    def _validate_current_sources(
        self, consultation_id: str, prepared: PreparedReply
    ) -> None:
        segment_ids = {
            citation.segment_id
            for citation in prepared.citations
            if citation.segment_id is not None
        }
        if segment_ids:
            current_segments = {
                segment.id: segment
                for segment in self._session.scalars(
                    select(TranscriptSegment).where(
                        TranscriptSegment.consultation_id == consultation_id,
                        TranscriptSegment.id.in_(segment_ids),
                    )
                )
            }
            if set(current_segments) != segment_ids:
                raise FollowUpServiceError(409)
            for citation in prepared.citations:
                if citation.segment_id is None:
                    continue
                segment = current_segments[citation.segment_id]
                if segment.text != citation.quote or segment.unclear:
                    raise FollowUpServiceError(409)
        reference_ids = {
            citation.medicine_reference_id
            for citation in prepared.citations
            if citation.medicine_reference_id is not None
        }
        if reference_ids:
            current_references = {
                reference.id
                for reference in self._session.scalars(
                    select(MedicineReference).where(
                        MedicineReference.id.in_(reference_ids)
                    )
                )
            }
            if current_references != reference_ids:
                raise FollowUpServiceError(409)

    def _load_stored_exchange(
        self, consultation_id: str, token_hash: str
    ) -> FollowUpExchangeView:
        patient_message_id, reply_message_id = _follow_up_message_ids(
            consultation_id, token_hash
        )
        patient_message = self._session.get(Message, patient_message_id)
        reply_message = self._session.get(Message, reply_message_id)
        if patient_message is None or reply_message is None:
            raise FollowUpServiceError(410)
        citations = sorted(
            self._session.scalars(
                select(MessageCitation).where(
                    MessageCitation.message_id == reply_message.id
                )
            ),
            key=_citation_sort_key,
        )
        return FollowUpExchangeView(
            patient_message=patient_message,
            reply=reply_message,
            citations=list(citations),
        )

def _section_rank(section: str) -> int:
    order = {
        "condition": 0,
        "tests": 1,
        "medicines": 2,
        "follow_up": 3,
        "warning_signs": 4,
    }
    return order.get(section, 5)
