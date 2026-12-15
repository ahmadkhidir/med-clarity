"""PostgreSQL 17 migration up/down, schema drift, and audit-trigger integration tests."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, func, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session
from support import (
    NOW,
    add_access_link,
    add_audit_event,
    add_consent,
    add_consultation,
    add_content,
    add_medicine_check,
    add_medicine_reference,
    add_preference,
    add_recording,
)

from app.db.audit_store import AuditStore, purge_expired_audit_events
from app.models import (
    AccessLink,
    AuditEvent,
    ConsentRecord,
    Consultation,
    Explanation,
    ExplanationCitation,
    ExplanationStatement,
    MedicineCheck,
    MedicineReference,
    Message,
    MessageCitation,
    Preference,
    Recording,
    SummaryItem,
    SummarySource,
    TranscriptSegment,
    VisitSummary,
)

SERVER_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = SERVER_ROOT / "alembic.ini"
DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://medclarity:local-postgres-password@localhost:5432/medclarity"
)

EXPECTED_TABLES = {
    "access_links",
    "audit_events",
    "consent_records",
    "consultations",
    "explanations",
    "explanation_citations",
    "explanation_statements",
    "medicine_checks",
    "medicine_references",
    "messages",
    "message_citations",
    "preferences",
    "recordings",
    "summary_items",
    "summary_sources",
    "transcript_segments",
    "visit_summaries",
}


def _base_database_url() -> str:
    return (
        os.environ.get("TEST_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
        or DEFAULT_DATABASE_URL
    )


def _alembic_config(database_url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(SERVER_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


@pytest.fixture()
def temporary_database_url() -> Iterator[str]:
    base_url = make_url(_base_database_url())
    admin_url = base_url.set(database="postgres")
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    database_name = ""
    try:
        try:
            with admin_engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except OperationalError:
            if os.environ.get("MEDCLARITY_REQUIRE_DB_TESTS") == "1":
                raise
            admin_engine.dispose()
            pytest.skip(
                f"PostgreSQL test database is unreachable at {admin_url.render_as_string()}; "
                "start `docker compose -f infra/compose.yaml up` or set TEST_DATABASE_URL"
            )
        database_name = f"medclarity_test_{uuid4().hex[:12]}"
        with admin_engine.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{database_name}"'))
        yield base_url.set(database=database_name).render_as_string(hide_password=False)
    finally:
        if database_name:
            try:
                with admin_engine.connect() as connection:
                    connection.execute(
                        text(
                            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                            "WHERE datname = :name AND pid <> pg_backend_pid()"
                        ),
                        {"name": database_name},
                    )
                    connection.execute(text(f'DROP DATABASE IF EXISTS "{database_name}"'))
            except Exception:
                pass
        admin_engine.dispose()


def _insert_all_entity_fixtures(engine: Engine) -> None:
    with Session(engine) as session:
        add_consultation(session, "c-migrate")
        add_consent(session, "c-migrate", "consent-migrate")
        add_access_link(session, "c-migrate", "link-migrate")
        add_recording(session, "c-migrate", "recording-migrate")
        add_content(session, "c-migrate", "recording-migrate")
        add_medicine_reference(session, "med-migrate")
        add_medicine_check(
            session,
            "c-migrate",
            "check-migrate",
            photo_object_key="photos/migrate.jpg",
        )
        add_preference(session, "pref-migrate")
        add_audit_event(
            session,
            "audit-migrate",
            consultation_id="c-migrate",
            target_type="consultation",
            target_id="c-migrate",
        )
        session.commit()


def test_initial_migration_upgrades_downgrades_cleanly_with_fixture_data(
    temporary_database_url: str,
) -> None:
    config = _alembic_config(temporary_database_url)
    engine = create_engine(temporary_database_url)
    try:
        command.upgrade(config, "head")
        tables = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES <= tables
        assert "alembic_version" in tables
        assert len(EXPECTED_TABLES) == 17
        command.check(config)

        _insert_all_entity_fixtures(engine)
        with Session(engine) as session:
            assert session.scalar(select(func.count()).select_from(Consultation)) == 1
            assert session.scalar(select(func.count()).select_from(ExplanationCitation)) == 1
            assert session.scalar(select(func.count()).select_from(MessageCitation)) == 1
            assert session.scalar(select(func.count()).select_from(AuditEvent)) == 1

        # Re-running upgrade at head is a no-op.
        command.upgrade(config, "head")

        command.downgrade(config, "base")
        downgraded_tables = set(inspect(engine).get_table_names())
        assert not (EXPECTED_TABLES & downgraded_tables)
        with engine.connect() as connection:
            function_count = connection.execute(
                text(
                    "SELECT count(*) FROM pg_proc WHERE proname = "
                    "'medclarity_audit_events_append_only'"
                )
            ).scalar_one()
            assert function_count == 0

        command.upgrade(config, "head")
        assert EXPECTED_TABLES <= set(inspect(engine).get_table_names())
        with Session(engine) as session:
            for model in (
                AccessLink,
                AuditEvent,
                ConsentRecord,
                Consultation,
                Explanation,
                ExplanationCitation,
                ExplanationStatement,
                MedicineCheck,
                MedicineReference,
                Message,
                MessageCitation,
                Preference,
                Recording,
                SummaryItem,
                SummarySource,
                TranscriptSegment,
                VisitSummary,
            ):
                assert session.scalar(select(func.count()).select_from(model)) == 0
        command.check(config)
    finally:
        engine.dispose()


def test_postgres_audit_trigger_rejects_update_and_delete_until_controlled_purge(
    temporary_database_url: str,
) -> None:
    config = _alembic_config(temporary_database_url)
    engine = create_engine(temporary_database_url)
    try:
        command.upgrade(config, "head")
        with engine.begin() as connection:
            connection.execute(
                text(
                    'INSERT INTO audit_events (id, "consultationId", "actorRole", action, '
                    '"targetType", "targetId", "occurredAt") '
                    "VALUES (:id, NULL, 'system', 'link_access', 'consultation', :target, :at)"
                ),
                {"id": "audit-db-1", "target": "c-1", "at": NOW},
            )

        with pytest.raises(DBAPIError, match="append-only"):
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE audit_events SET \"targetId\" = 'tampered' WHERE id = 'audit-db-1'"
                    )
                )
        with pytest.raises(DBAPIError, match="append-only"):
            with engine.begin() as connection:
                connection.execute(text("DELETE FROM audit_events WHERE id = 'audit-db-1'"))

        with engine.connect() as connection:
            target = connection.execute(
                text('SELECT "targetId" FROM audit_events WHERE id = :id'),
                {"id": "audit-db-1"},
            ).scalar_one()
            assert target == "c-1"

        # The retention purge path succeeds through the transaction-local trigger unlock.
        with Session(engine) as session:
            add_audit_event(
                session,
                "audit-old",
                occurred_at=NOW - timedelta(days=91),
            )
            AuditStore(session).append(
                actor_role="system",
                action="link_access",
                target_type="consultation",
                target_id="c-2",
                occurred_at=NOW,
                event_id="audit-recent",
            )
            session.commit()
            cutoff = NOW - timedelta(days=90)
            removed = purge_expired_audit_events(session, cutoff)
            session.commit()
            assert removed == 1
            assert session.get(AuditEvent, "audit-old") is None
            assert session.get(AuditEvent, "audit-recent") is not None
            assert session.get(AuditEvent, "audit-db-1") is not None

        with pytest.raises(DBAPIError, match="append-only"):
            with engine.begin() as connection:
                connection.execute(text("DELETE FROM audit_events WHERE id = 'audit-recent'"))
    finally:
        engine.dispose()
