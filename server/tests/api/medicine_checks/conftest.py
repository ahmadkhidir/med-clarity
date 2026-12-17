"""Fixtures for medicine-check API tests (SQLite with foreign keys enforced, FEAT-010)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from medicine_check_helpers import NOW, FakeObjectStore, FakePrescriptionPhotoAdapter
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.auth import get_db_session
from app.core.config import Settings
from app.db.base import Base
from app.jobs.clock import FixedClock
from app.main import create_app


@pytest.fixture()
def engine() -> Iterator[Engine]:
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
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@pytest.fixture()
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture()
def photo_adapter() -> FakePrescriptionPhotoAdapter:
    return FakePrescriptionPhotoAdapter()


@pytest.fixture()
def object_store() -> FakeObjectStore:
    return FakeObjectStore()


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
    clock: FixedClock,
    photo_adapter: FakePrescriptionPhotoAdapter,
    object_store: FakeObjectStore,
) -> Iterator[FastAPI]:
    app = create_app(settings)
    app.state.clock = clock
    app.state.prescription_photo_adapter = photo_adapter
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
