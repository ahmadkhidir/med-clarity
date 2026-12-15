"""Declarative base, naming conventions, and shared model defaults."""

from __future__ import annotations

from uuid import uuid4

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# Deterministic constraint names keep generated migrations stable across environments.
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def new_id() -> str:
    """Return a pseudonymous identifier for a new entity row."""
    return str(uuid4())


class Base(DeclarativeBase):
    """Declarative base for every schema entity in `docs/MedClarity/schema.md`."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
