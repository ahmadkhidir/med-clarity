"""Follow-up request ledger and lease semantics on the shared operational job table."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api" / "messages"))

from messages_helpers import (  # noqa: E402
    NOW,
    count_rows,
    seed_visit,
)

import app.models  # noqa: E402, F401
from app.core.config import Settings  # noqa: E402
from app.db.base import (
    Base,  # noqa: E402
    new_id,  # noqa: E402
)
from app.jobs.clock import FixedClock  # noqa: E402
from app.models.consultation import AccessLink, ConsentRecord, Consultation  # noqa: E402
from app.models.conversation import Message  # noqa: E402
from app.models.explanation import ExplanationJob  # noqa: E402
from app.services.consent.access import AccessContext  # noqa: E402
from app.services.follow_up.models import (  # noqa: E402
    FOLLOW_UP_IDEMPOTENCY_PREFIX,
    FollowUpRequest,
)
from app.services.follow_up.service import (  # noqa: E402
    FollowUpService,
    FollowUpServiceError,
    _hash_request_token,
)


@pytest.fixture()
def session_factory() -> Iterator[sessionmaker[Session]]:
    engine: Engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable(dbapi_connection: object, _record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=SecretStr("postgresql+psycopg://unused"),
        session_key_pepper=SecretStr("test-session-key-pepper"),
        consultation_link_signing_key=SecretStr("test-consultation-link-signing-key"),
        follow_up_max_requests_per_minute=1,
        follow_up_max_concurrent_requests=1,
    )


def _seed_consultation(session_factory: sessionmaker[Session], consultation_id: str) -> None:
    with session_factory() as session:
        session.add(
            Consultation(
                id=consultation_id,
                status="ready",
                created_at=NOW,
                updated_at=NOW,
                follow_up_date=None,
                retention_expires_at=NOW.replace(day=31),
            )
        )
        session.flush()
        session.add(
            ConsentRecord(
                id=f"consent-{consultation_id}",
                consultation_id=consultation_id,
                patient_consented=True,
                clinician_consented=True,
                patient_consented_at=NOW,
                clinician_consented_at=NOW,
                consent_method="mixed",
                declined_at=None,
                revoked_at=None,
                created_at=NOW,
            )
        )
        session.add(
            AccessLink(
                id=f"link-{consultation_id}",
                consultation_id=consultation_id,
                token_hash="hash",
                expires_at=NOW.replace(day=31),
                revoked_at=None,
                created_at=NOW,
            )
        )
        session.commit()
    seed_visit(session_factory, consultation_id)


def test_stale_processing_request_is_reclaimed_and_other_jobs_do_not_rate_limit(
    session_factory: sessionmaker[Session],
) -> None:
    _seed_consultation(session_factory, "c-follow-up")
    token = "retry-after-crash-token"
    token_hash = _hash_request_token(token)
    with session_factory() as session:
        from datetime import timedelta

        session.add(
            FollowUpRequest(
                id=new_id(),
                consultation_id="c-follow-up",
                recording_id=None,
                idempotency_key=(
                    f"{FOLLOW_UP_IDEMPOTENCY_PREFIX}c-follow-up:{token_hash}"
                ),
                status="processing",
                attempts=1,
                next_attempt_at=NOW - timedelta(minutes=2),
                lease_expires_at=None,
                last_error_code=None,
                outcome=None,
                created_at=NOW - timedelta(minutes=2),
                updated_at=NOW - timedelta(minutes=2),
            )
        )
        # An unrelated fresh explanation job must not count toward follow-up limits.
        session.add(
            ExplanationJob(
                id="explanation-job-c-follow-up",
                consultation_id="c-follow-up",
                recording_id=None,
                idempotency_key="explanation:c-follow-up:en-NG",
                status="processing",
                attempts=1,
                next_attempt_at=NOW,
                lease_expires_at=None,
                last_error_code=None,
                outcome=None,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.commit()
        consultation = session.get(Consultation, "c-follow-up")
        link = session.scalar(
            select(AccessLink).where(AccessLink.consultation_id == "c-follow-up")
        )
        assert consultation is not None and link is not None
        access = AccessContext(consultation=consultation, method="session", access_link=link)

    with session_factory() as session:
        service = FollowUpService(
            session=session,
            clock=FixedClock(NOW),
            settings=_settings(),
            language_model=None,
        )
        exchange = service.ask_follow_up(
            access,
            text="My baby cannot breathe",
            language="en-NG",
            request_token=token,
        )
        assert exchange.reply.kind == "emergency"
        assert count_rows(session_factory, Message) == 2
        request_row = session.scalar(
            select(FollowUpRequest).where(
                FollowUpRequest.idempotency_key
                == f"{FOLLOW_UP_IDEMPOTENCY_PREFIX}c-follow-up:{token_hash}"
            )
        )
        assert request_row is not None
        assert request_row.status == "completed"
        explanation_job = session.get(ExplanationJob, "explanation-job-c-follow-up")
        assert explanation_job is not None
        assert explanation_job.status == "processing"


def test_fresh_processing_same_token_returns_concurrency_rate_limit(
    session_factory: sessionmaker[Session],
) -> None:
    _seed_consultation(session_factory, "c-active")
    token = "active-token"
    token_hash = _hash_request_token(token)
    with session_factory() as session:
        session.add(
            FollowUpRequest(
                id=new_id(),
                consultation_id="c-active",
                recording_id=None,
                idempotency_key=f"{FOLLOW_UP_IDEMPOTENCY_PREFIX}c-active:{token_hash}",
                status="processing",
                attempts=1,
                next_attempt_at=NOW,
                lease_expires_at=None,
                last_error_code=None,
                outcome=None,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.commit()
        consultation = session.get(Consultation, "c-active")
        link = session.scalar(
            select(AccessLink).where(AccessLink.consultation_id == "c-active")
        )
        assert consultation is not None and link is not None
        access = AccessContext(consultation=consultation, method="session", access_link=link)

    with session_factory() as session:
        service = FollowUpService(
            session=session,
            clock=FixedClock(NOW),
            settings=_settings(),
            language_model=None,
        )
        with pytest.raises(FollowUpServiceError) as captured:
            service.ask_follow_up(
                access,
                text="What did the clinician say?",
                language="en-NG",
                request_token=token,
            )
        assert captured.value.status_code == 429
        assert captured.value.retry_after == 1
        assert count_rows(session_factory, Message) == 0
