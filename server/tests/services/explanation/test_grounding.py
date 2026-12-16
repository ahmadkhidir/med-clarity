"""Medicine-reference matching tests for explanation grounding (FEAT-005)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import session_scope
from app.models.medicine import MedicineReference
from app.services.explanation.grounding import resolve_matched_references
from app.services.explanation.policy import (
    SummaryItemSnapshot,
    SummarySourceSnapshot,
)

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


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


def _medicine(
    reference_id: str,
    *,
    generic_name: str,
    brand_names: list[str],
) -> MedicineReference:
    return MedicineReference(
        id=reference_id,
        generic_name=generic_name,
        brand_names=brand_names,
        strength="500 mg",
        form="tablet",
        uses="Pain and fever",
        warnings=["Follow the label"],
        dose="As directed",
        source="NEML 2020",
        source_version="2020",
        updated_at=NOW,
    )


def _item(text: str, generic_name: str | None = None) -> SummaryItemSnapshot:
    return SummaryItemSnapshot(
        id="item-med",
        section="medicines",
        text=text,
        position=0,
        flags=(),
        generic_name=generic_name,
        sources=(
            SummarySourceSnapshot(segment_id="seg-1", quote=text),
        ),
    )


def test_resolves_unique_brand_and_generic_matches(
    session_factory: sessionmaker[Session],
) -> None:
    with session_scope(session_factory) as session:
        session.add(
            _medicine(
                "med-paracetamol",
                generic_name="Paracetamol",
                brand_names=["Panadol"],
            )
        )
    with session_scope(session_factory) as session:
        brand_matches = resolve_matched_references(
            session,
            [_item("Take Panadol 500 mg twice daily", "Paracetamol")],
        )
        generic_matches = resolve_matched_references(
            session,
            [_item("Take Paracetamol twice daily", "Paracetamol")],
        )
    assert brand_matches["item-med"].reference.id == "med-paracetamol"
    assert brand_matches["item-med"].matched_as == "brand"
    assert brand_matches["item-med"].matched_name == "Panadol"
    assert generic_matches["item-med"].matched_as == "generic"
    assert generic_matches["item-med"].matched_name == "Paracetamol"


def test_returns_no_match_when_reference_is_missing_or_ambiguous(
    session_factory: sessionmaker[Session],
) -> None:
    with session_scope(session_factory) as session:
        session.add(
            _medicine(
                "med-1",
                generic_name="Paracetamol",
                brand_names=["Panadol"],
            )
        )
        session.add(
            _medicine(
                "med-2",
                generic_name="Paracetamol",
                brand_names=["Calpol"],
            )
        )
    with session_scope(session_factory) as session:
        unmatched = resolve_matched_references(
            session,
            [_item("Take Ibuprofen twice daily", None)],
        )
        ambiguous = resolve_matched_references(
            session,
            [_item("Take Paracetamol twice daily", "Paracetamol")],
        )
        narrowed = resolve_matched_references(
            session,
            [_item("Take Calpol twice daily", "Paracetamol")],
        )
    assert unmatched == {}
    assert ambiguous == {}
    assert narrowed["item-med"].reference.id == "med-2"
    assert narrowed["item-med"].matched_as == "brand"
