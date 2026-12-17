"""Fixtures for transcript API and queue-flow tests (PostgreSQL preferred, SQLite fallback)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from transcript_helpers import NOW, FakeObjectStore, ScriptedSpeechRecognitionAdapter

import app.models  # noqa: F401
import app.models.transcription  # noqa: F401
from app.adapters.audio_conversion import ConvertedAudio
from app.core.auth import get_db_session
from app.core.config import Settings
from app.db.base import Base
from app.jobs.clock import FixedClock
from app.jobs.transcription import TranscriptionRetryPolicy, TranscriptionWorker
from app.main import create_app

DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://medclarity:local-postgres-password@localhost:5432/medclarity"
)


def _base_database_url() -> str:
    return (
        os.environ.get("TEST_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
        or DEFAULT_DATABASE_URL
    )


@pytest.fixture(scope="session")
def postgres_database_url() -> Iterator[str | None]:
    base_url = make_url(_base_database_url())
    admin_url = base_url.set(database="postgres")
    admin_engine = create_engine(
        admin_url,
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 2},
    )
    database_name = ""
    try:
        try:
            with admin_engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except OperationalError:
            if os.environ.get("MEDCLARITY_REQUIRE_DB_TESTS") == "1":
                raise
            admin_engine.dispose()
            yield None
            return
        database_name = f"medclarity_transcripts_test_{uuid4().hex[:12]}"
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


@pytest.fixture()
def db_engine(postgres_database_url: str | None) -> Iterator[Engine]:
    if postgres_database_url is not None:
        engine = create_engine(postgres_database_url)
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        try:
            yield engine
        finally:
            Base.metadata.drop_all(engine)
            engine.dispose()
        return

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection: object, _record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def session_factory(db_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=db_engine, expire_on_commit=False, autoflush=False)


@pytest.fixture()
def object_store() -> FakeObjectStore:
    return FakeObjectStore()


@pytest.fixture()
def speech_adapter() -> ScriptedSpeechRecognitionAdapter:
    return ScriptedSpeechRecognitionAdapter()


@pytest.fixture()
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture()
def settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=SecretStr("postgresql+psycopg://unused"),
        session_key_pepper=SecretStr("test-session-key-pepper"),
        consultation_link_signing_key=SecretStr("test-consultation-link-signing-key"),
    )


@pytest.fixture()
def application(
    settings: Settings,
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    clock: FixedClock,
) -> Iterator[FastAPI]:
    app = create_app(settings)
    app.state.clock = clock
    app.state.object_store = object_store

    def override_db_session() -> Iterator[Session]:
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_db_session
    try:
        yield app
    finally:
        app.dependency_overrides.clear()


@pytest.fixture()
def api_client(application: FastAPI) -> Iterator[TestClient]:
    with TestClient(application) as client:
        yield client


class IdentityAudioConverter:
    """Offline converter double: keeps seeded bytes and MIME type unchanged."""

    def convert(self, audio: bytes, *, mime_type: str) -> ConvertedAudio:
        return ConvertedAudio(data=audio, mime_type=mime_type)


@pytest.fixture()
def worker(
    session_factory: sessionmaker[Session],
    object_store: FakeObjectStore,
    speech_adapter: ScriptedSpeechRecognitionAdapter,
    clock: FixedClock,
) -> TranscriptionWorker:
    return TranscriptionWorker(
        session_factory=session_factory,
        object_store=object_store,
        speech_recognition=speech_adapter,
        clock=clock,
        audio_converter=IdentityAudioConverter(),
        policy=TranscriptionRetryPolicy(
            max_attempts=3,
            base_backoff_seconds=5.0,
            max_backoff_seconds=300.0,
        ),
    )
