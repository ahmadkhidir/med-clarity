"""Explanation translation service for C-019 (FEAT-007, NFR-005, NFR-020, NFR-028).

A translation is created on request from the ready en-NG Explanation: the service validates the
target language, returns an existing ready version idempotently, snapshots the source statements,
and calls the pinned language-model adapter outside any database transaction with bounded retries.
Validated output is persisted atomically as a separate ready Explanation version with the same
sections, positions, and citation identifiers; exhausted retries persist a failed version with no
statements and leave the en-NG explanation untouched. Logs carry only identifiers, event names,
and fixed error codes; no explanation, quote, or transcript text enters logs or errors.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select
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
from app.models.explanation import (
    Explanation,
    ExplanationCitation,
    ExplanationStatement,
)
from app.services.consent.access import AccessContext
from app.services.explanation.keys import INITIAL_LANGUAGE, explanation_idempotency_key
from app.services.explanation.service import (
    ExplanationService,
    ExplanationServiceError,
    ExplanationView,
)
from app.services.translation.artifacts import get_translation_artifacts
from app.services.translation.policy import (
    PreparedStatement,
    SourceCitationSnapshot,
    SourceStatementSnapshot,
    TranslationOutputError,
    build_translated_statements,
)

logger = logging.getLogger("medclarity.translation")

TRANSLATION_TARGET_LANGUAGES = frozenset({"pcm", "ha", "yo", "ig"})
_DEFAULT_MAX_ATTEMPTS = 3
_DEFAULT_BACKOFF_BASE_SECONDS = 0.1
_MAX_BACKOFF_SECONDS = 5.0


class TranslationServiceError(Exception):
    """Status-only translation failure translated to the shared HTTP envelope (C-019)."""

    def __init__(
        self,
        status_code: int,
        *,
        message: str | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(f"translation operation failed with status {status_code}")
        self.status_code = status_code
        self.message = message
        self.retryable = retryable


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("translation timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


def _clear_statements(session: Session, explanation_id: str) -> None:
    """Delete any statements and citations of a regenerating explanation version."""
    statement_ids = select(ExplanationStatement.id).where(
        ExplanationStatement.explanation_id == explanation_id
    )
    session.execute(
        delete(ExplanationCitation).where(
            ExplanationCitation.statement_id.in_(statement_ids)
        )
    )
    session.execute(
        delete(ExplanationStatement).where(
            ExplanationStatement.explanation_id == explanation_id
        )
    )


@dataclass(frozen=True)
class _Snapshot:
    """Source statements captured before the provider call."""

    statements: tuple[SourceStatementSnapshot, ...]


class TranslationService:
    """Create or return a translated Explanation version on request (C-019, FEAT-007)."""

    def __init__(
        self,
        *,
        session: Session,
        clock: Clock,
        settings: Settings | None = None,
        language_model: LanguageModelAdapter | None = None,
        max_attempts: int | None = None,
        backoff_base_seconds: float | None = None,
    ) -> None:
        self._session = session
        self._clock = clock
        self._language_model = language_model
        if max_attempts is not None:
            resolved_attempts = max_attempts
        elif settings is not None:
            resolved_attempts = int(
                getattr(settings, "translation_max_attempts", _DEFAULT_MAX_ATTEMPTS)
            )
        else:
            resolved_attempts = _DEFAULT_MAX_ATTEMPTS
        self._max_attempts = max(1, resolved_attempts)
        if backoff_base_seconds is not None:
            resolved_backoff = backoff_base_seconds
        elif settings is not None:
            resolved_backoff = float(
                getattr(
                    settings,
                    "translation_backoff_base_seconds",
                    _DEFAULT_BACKOFF_BASE_SECONDS,
                )
            )
        else:
            resolved_backoff = _DEFAULT_BACKOFF_BASE_SECONDS
        self._backoff_base_seconds = max(0.0, resolved_backoff)

    def _now(self) -> datetime:
        return _utc(self._clock.now())

    def _live_consultation(self, consultation_id: str) -> Consultation:
        """Return the consultation or raise the C-019 404/410 lifecycle errors."""
        consultation = self._session.get(Consultation, consultation_id)
        if consultation is None:
            raise TranslationServiceError(404)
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
            raise TranslationServiceError(410)
        return consultation

    def _ready_view(self, access: AccessContext, language: str) -> ExplanationView:
        """Load a ready explanation view through the C-018 read service."""
        try:
            return ExplanationService(
                session=self._session, clock=self._clock
            ).get_explanation(access, language)
        except ExplanationServiceError as exc:
            raise TranslationServiceError(
                exc.status_code, message=exc.message, retryable=exc.retryable
            ) from None

    def _target_explanation(
        self, consultation_id: str, language: str
    ) -> Explanation | None:
        return self._session.scalar(
            select(Explanation).where(
                Explanation.consultation_id == consultation_id,
                Explanation.language == language,
            )
        )

    @staticmethod
    def _snapshot(view: ExplanationView) -> _Snapshot:
        statements: list[SourceStatementSnapshot] = []
        for statement_with_citations in view.statements:
            statement = statement_with_citations.statement
            statements.append(
                SourceStatementSnapshot(
                    id=statement.id,
                    section=statement.section,
                    text=statement.text,
                    position=statement.position,
                    citations=tuple(
                        SourceCitationSnapshot(
                            segment_id=citation.segment_id,
                            medicine_reference_id=citation.medicine_reference_id,
                            reference_field=citation.reference_field,
                            quote=citation.quote,
                            quote_language=citation.quote_language,
                            quote_start_seconds=citation.quote_start_seconds,
                        )
                        for citation in statement_with_citations.citations
                    ),
                )
            )
        return _Snapshot(statements=tuple(statements))

    @staticmethod
    def _request_data(
        snapshot: _Snapshot, target_language: str
    ) -> dict[str, object]:
        return {
            "sourceLanguage": INITIAL_LANGUAGE,
            "targetLanguage": target_language,
            "statements": [
                {
                    "sourceStatementId": statement.id,
                    "section": statement.section,
                    "position": statement.position,
                    "text": statement.text,
                    "citations": [
                        {
                            "segmentId": citation.segment_id,
                            "medicineReferenceId": citation.medicine_reference_id,
                            "referenceField": citation.reference_field,
                            "quote": citation.quote,
                            "quoteLanguage": citation.quote_language,
                            "quoteStartSeconds": citation.quote_start_seconds,
                        }
                        for citation in statement.citations
                    ],
                }
                for statement in snapshot.statements
            ],
        }

    def _generate(
        self,
        consultation_id: str,
        snapshot: _Snapshot,
        target_language: str,
    ) -> tuple[tuple[PreparedStatement, ...] | None, str]:
        """Call the pinned provider with bounded retries; return prepared rows or a safe code."""
        adapter = self._language_model
        if adapter is None:
            logger.warning(
                "translation_failed",
                extra={
                    "consultation_id": consultation_id,
                    "language": target_language,
                    "error_code": "provider_unavailable",
                    "attempt": 0,
                },
            )
            return None, "provider_unavailable"
        artifacts = get_translation_artifacts()
        request = LanguageModelRequest(
            system_prompt=artifacts.system_prompt,
            prompt_version=artifacts.prompt_version,
            schema_version=artifacts.schema_version,
            response_schema=artifacts.response_schema,
            data=self._request_data(snapshot, target_language),
            idempotency_key=explanation_idempotency_key(consultation_id, target_language),
        )
        last_error = "provider_error"
        for attempt in range(1, self._max_attempts + 1):
            try:
                raw_output = adapter.generate(request)
            except LanguageModelError as exc:
                last_error = exc.code
            except Exception:
                last_error = "provider_error"
            else:
                try:
                    prepared = build_translated_statements(
                        raw_output,
                        snapshot.statements,
                        target_language=target_language,
                    )
                    return prepared, ""
                except TranslationOutputError as exc:
                    last_error = exc.code
                except Exception:
                    last_error = "output_validation_error"
            if attempt >= self._max_attempts:
                break
            delay = self._backoff_base_seconds * (2 ** (attempt - 1))
            if delay > 0:
                time.sleep(min(delay, _MAX_BACKOFF_SECONDS))
        logger.warning(
            "translation_failed",
            extra={
                "consultation_id": consultation_id,
                "language": target_language,
                "error_code": last_error,
                "attempt": self._max_attempts,
            },
        )
        return None, last_error

    def _persist_failed(self, consultation_id: str, target_language: str) -> None:
        """Persist a failed target version with no statements, leaving en-NG untouched."""
        now = self._now()
        try:
            self._session.expire_all()
            self._live_consultation(consultation_id)
            row = self._target_explanation(consultation_id, target_language)
            if row is not None and row.status == "ready":
                return
            if row is None:
                row = Explanation(
                    id=new_id(),
                    consultation_id=consultation_id,
                    language=target_language,
                    status="failed",
                    created_at=now,
                    updated_at=now,
                )
                self._session.add(row)
            else:
                _clear_statements(self._session, row.id)
                row.status = "failed"
                row.updated_at = now
            self._session.commit()
        except TranslationServiceError:
            self._session.rollback()
            raise
        except Exception:
            self._session.rollback()
            logger.warning(
                "translation_failed_persist_failed",
                extra={
                    "consultation_id": consultation_id,
                    "language": target_language,
                    "error_code": "persistence_error",
                    "attempt": 0,
                },
            )

    def _persist_ready(
        self,
        access: AccessContext,
        consultation_id: str,
        target_language: str,
        prepared: tuple[PreparedStatement, ...],
    ) -> ExplanationView:
        """Atomically persist the ready translated version and return its C-018 view."""
        now = self._now()
        try:
            self._session.expire_all()
            self._live_consultation(consultation_id)
            row = self._target_explanation(consultation_id, target_language)
            if row is not None and row.status == "ready":
                return self._ready_view(access, target_language)
            if row is None:
                row = Explanation(
                    id=new_id(),
                    consultation_id=consultation_id,
                    language=target_language,
                    status="ready",
                    created_at=now,
                    updated_at=now,
                )
                self._session.add(row)
                self._session.flush()
            else:
                _clear_statements(self._session, row.id)
                row.status = "ready"
                row.updated_at = now
            for statement in prepared:
                statement_row = ExplanationStatement(
                    id=new_id(),
                    explanation_id=row.id,
                    section=statement.section,
                    text=statement.text,
                    position=statement.position,
                    created_at=now,
                )
                self._session.add(statement_row)
                self._session.flush()
                for citation in statement.citations:
                    self._session.add(
                        ExplanationCitation(
                            id=new_id(),
                            statement_id=statement_row.id,
                            segment_id=citation.segment_id,
                            medicine_reference_id=citation.medicine_reference_id,
                            reference_field=citation.reference_field,
                            quote=citation.quote,
                            quote_translation=citation.quote_translation,
                            quote_language=citation.quote_language,
                            created_at=now,
                            quote_start_seconds=citation.quote_start_seconds,
                        )
                    )
            explanation_id = row.id
            self._session.commit()
        except TranslationServiceError:
            self._session.rollback()
            raise
        except IntegrityError:
            self._session.rollback()
            existing = self._target_explanation(consultation_id, target_language)
            if existing is not None and existing.status == "ready":
                return self._ready_view(access, target_language)
            raise TranslationServiceError(502, retryable=True) from None
        except Exception:
            self._session.rollback()
            raise TranslationServiceError(500, retryable=True) from None
        logger.info(
            "translation_ready",
            extra={
                "consultation_id": consultation_id,
                "explanation_id": explanation_id,
                "language": target_language,
                "statement_count": len(prepared),
            },
        )
        return self._ready_view(access, target_language)

    def translate_explanation(
        self, access: AccessContext, target_language: str
    ) -> ExplanationView:
        """Create or return the Explanation version in the target language (C-019)."""
        if target_language not in TRANSLATION_TARGET_LANGUAGES:
            raise TranslationServiceError(
                422,
                message="The target language is not supported for translation.",
                retryable=False,
            )
        consultation_id = access.consultation.id
        # The source read enforces C-018 lifecycle gates: 404 when the consultation or the
        # en-NG explanation does not exist, 410 when gone, 409 while pending or failed.
        source_view = self._ready_view(access, INITIAL_LANGUAGE)
        existing = self._target_explanation(consultation_id, target_language)
        if existing is not None and existing.status == "ready":
            return self._ready_view(access, target_language)

        snapshot = self._snapshot(source_view)
        prepared, _error_code = self._generate(
            consultation_id, snapshot, target_language
        )
        if prepared is None:
            self._persist_failed(consultation_id, target_language)
            raise TranslationServiceError(
                502,
                message="The translation is unavailable.",
                retryable=True,
            )
        return self._persist_ready(
            access, consultation_id, target_language, prepared
        )


# Descriptive alias matching the architecture component name.
ExplanationTranslationService = TranslationService

