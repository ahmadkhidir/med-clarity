"""Shared FastAPI authentication and persistence dependencies (NFR-015, NFR-021)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.object_store import ObjectStore, S3ObjectStore
from app.core.config import Settings, get_settings
from app.db.session import (
    create_engine_from_url,
    create_session_factory,
    database_url_from_settings,
)
from app.jobs.clock import Clock, SystemClock
from app.services.consent.access import AccessContext, AccessError, resolve_consultation_access
from app.services.consent.tokens import InvalidSessionKeyError, validate_session_key

SESSION_KEY_HEADER = "X-Session-Key"


def get_app_settings(request: Request) -> Settings:
    """Return the settings bound to the running application."""
    settings = getattr(request.app.state, "settings", None)
    if isinstance(settings, Settings):
        return settings
    return get_settings()


def get_session_factory(request: Request) -> sessionmaker[Session]:
    """Return the application's session factory, creating its engine lazily once."""
    existing = getattr(request.app.state, "session_factory", None)
    if existing is not None:
        return cast(sessionmaker[Session], existing)
    settings = get_app_settings(request)
    engine = create_engine_from_url(database_url_from_settings(settings))
    factory = create_session_factory(engine)
    request.app.state.engine = engine
    request.app.state.session_factory = factory
    return factory


def get_db_session(request: Request) -> Iterator[Session]:
    """Yield one request-scoped SQLAlchemy session and always close it."""
    session = get_session_factory(request)()
    try:
        yield session
    finally:
        session.close()


def get_clock(request: Request) -> Clock:
    """Return the injectable UTC clock, defaulting to the system clock."""
    clock = getattr(request.app.state, "clock", None)
    if clock is not None:
        return cast(Clock, clock)
    return SystemClock()


def get_object_store(request: Request) -> ObjectStore | None:
    """Return the configured object-store adapter, or None when no credentials are configured."""
    existing = getattr(request.app.state, "object_store", None)
    if existing is not None:
        return cast(ObjectStore, existing)
    settings = get_app_settings(request)
    if settings.object_storage_access_key is None or settings.object_storage_secret_key is None:
        return None
    store = S3ObjectStore.from_settings(settings)
    request.app.state.object_store = store
    return store


def require_session_key(request: Request) -> str:
    """Validate the browser-generated `X-Session-Key` header for session-scoped routes."""
    try:
        return validate_session_key(request.headers.get(SESSION_KEY_HEADER))
    except InvalidSessionKeyError:
        raise HTTPException(status_code=401) from None


def require_consultation_access(
    consultationId: str,
    request: Request,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> AccessContext:
    """Resolve signed-link or owning-session access for one consultation path parameter."""
    try:
        return resolve_consultation_access(
            session=session,
            consultation_id=consultationId,
            authorization=request.headers.get("authorization"),
            session_key=request.headers.get(SESSION_KEY_HEADER),
            settings=settings,
            now=clock.now(),
        )
    except AccessError as exc:
        raise HTTPException(status_code=exc.status_code) from None
