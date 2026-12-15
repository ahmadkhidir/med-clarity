"""Append-only audit store behavior and immutability guards (NFR-023)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from support import NOW, add_audit_event, add_consultation

from app.db.audit_store import (
    AuditImmutableError,
    AuditStore,
    AuditValidationError,
    purge_expired_audit_events,
)
from app.models.audit import AuditEvent
from app.models.consultation import Consultation


def test_append_records_actor_action_target_and_time(session: Session) -> None:
    store = AuditStore(session)
    event = store.append(
        actor_role="patient",
        action="consent_captured",
        target_type="consent",
        target_id="consent-1",
        consultation_id="consultation-1",
        occurred_at=NOW,
        event_id="audit-1",
    )
    session.commit()

    stored = session.get(AuditEvent, "audit-1")
    assert stored is not None
    assert stored.id == event.id
    assert stored.actor_role == "patient"
    assert stored.action == "consent_captured"
    assert stored.target_type == "consent"
    assert stored.target_id == "consent-1"
    assert stored.consultation_id == "consultation-1"
    assert stored.occurred_at == NOW


@pytest.mark.parametrize(
    "kwargs",
    [
        {"actor_role": "robot", "action": "link_access", "target_type": "consultation"},
        {"actor_role": "system", "action": "deleted", "target_type": "consultation"},
        {"actor_role": "system", "action": "link_access", "target_type": "audio"},
        {
            "actor_role": "system",
            "action": "link_access",
            "target_type": "consultation",
            "target_id": "",
        },
        {
            "actor_role": "system",
            "action": "link_access",
            "target_type": "consultation",
            "target_id": "x" * 129,
        },
    ],
)
def test_append_rejects_invalid_audit_enums_and_targets(
    session: Session, kwargs: dict[str, str]
) -> None:
    values = {"target_id": "target-1", **kwargs}
    with pytest.raises(AuditValidationError):
        AuditStore(session).append(**values)  # type: ignore[arg-type]


def test_update_of_audit_row_is_rejected(session: Session) -> None:
    session.add(
        AuditEvent(
            id="audit-immutable",
            consultation_id="c-1",
            actor_role="system",
            action="consultation_deleted",
            target_type="consultation",
            target_id="c-1",
            occurred_at=NOW,
        )
    )
    session.commit()

    stored = session.get(AuditEvent, "audit-immutable")
    assert stored is not None
    stored.target_id = "tampered"
    with pytest.raises(AuditImmutableError):
        session.flush()
    session.rollback()

    reloaded = session.get(AuditEvent, "audit-immutable")
    assert reloaded is not None
    assert reloaded.target_id == "c-1"


def test_delete_of_audit_row_is_rejected(session: Session) -> None:
    session.add(
        AuditEvent(
            id="audit-nodelete",
            consultation_id="c-1",
            actor_role="system",
            action="consultation_deleted",
            target_type="consultation",
            target_id="c-1",
            occurred_at=NOW,
        )
    )
    session.commit()

    stored = session.get(AuditEvent, "audit-nodelete")
    assert stored is not None
    session.delete(stored)
    with pytest.raises(AuditImmutableError):
        session.flush()
    session.rollback()
    assert session.get(AuditEvent, "audit-nodelete") is not None


def test_bulk_orm_update_and_delete_are_rejected(session: Session) -> None:
    session.add(
        AuditEvent(
            id="audit-bulk",
            consultation_id="c-1",
            actor_role="system",
            action="link_access",
            target_type="consultation",
            target_id="c-1",
            occurred_at=NOW,
        )
    )
    session.commit()

    with pytest.raises(AuditImmutableError):
        session.execute(
            update(AuditEvent).where(AuditEvent.id == "audit-bulk").values(target_id="changed")
        )
    session.rollback()

    with pytest.raises(AuditImmutableError):
        session.execute(delete(AuditEvent))
    session.rollback()
    assert session.get(AuditEvent, "audit-bulk") is not None


def test_controlled_retention_purge_removes_only_expired_audit_rows(session: Session) -> None:
    cutoff = NOW - timedelta(days=90)
    add_audit_event(session, "audit-timeout", occurred_at=cutoff)
    add_audit_event(session, "audit-recent", occurred_at=cutoff + timedelta(seconds=1))
    session.commit()

    deleted = purge_expired_audit_events(session, cutoff)
    session.commit()

    assert deleted == 1
    assert session.get(AuditEvent, "audit-timeout") is None
    assert session.get(AuditEvent, "audit-recent") is not None
    # Normal deletes are rejected again after the controlled purge path returns.
    with pytest.raises(AuditImmutableError):
        session.execute(delete(AuditEvent))
    session.rollback()


def test_db_constraint_also_rejects_invalid_audit_rows(session: Session) -> None:
    session.add(
        AuditEvent(
            id="audit-db-invalid",
            consultation_id=None,
            actor_role="system",
            action="invalid_action",
            target_type="consultation",
            target_id="target",
            occurred_at=NOW,
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_audit_event_survives_consultation_deletion(session: Session) -> None:
    add_consultation(session, "c-audit")
    AuditStore(session).append(
        actor_role="system",
        action="consultation_deleted",
        target_type="consultation",
        target_id="c-audit",
        consultation_id="c-audit",
        occurred_at=NOW,
    )
    session.commit()

    consultation = session.get(Consultation, "c-audit")
    assert consultation is not None
    session.delete(consultation)
    session.commit()

    assert session.get(Consultation, "c-audit") is None
    count = session.scalar(select(func.count()).select_from(AuditEvent))
    assert count == 1
