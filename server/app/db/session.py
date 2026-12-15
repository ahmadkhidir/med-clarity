"""Engine and session factory wiring for the PostgreSQL session store (NFR-013, NFR-014)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings


class DatabaseConfigurationError(RuntimeError):
    """Raised when no database URL is configured for the session store."""


def database_url_from_settings(settings: Settings) -> str:
    """Return the configured PostgreSQL URL or raise without echoing credentials."""
    if settings.database_url is None or not settings.database_url.get_secret_value().strip():
        raise DatabaseConfigurationError("DATABASE_URL is required for the session store")
    return settings.database_url.get_secret_value()


def create_engine_from_url(url: str, *, echo: bool = False) -> Engine:
    """Create a pooled SQLAlchemy engine for the configured PostgreSQL URL."""
    return create_engine(url, pool_pre_ping=True, echo=echo)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a session factory bound to the given engine."""
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Open a transaction-scoped session, committing on success and rolling back on error."""
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
