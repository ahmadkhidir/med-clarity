"""Append-only audit store interface and immutability guards (NFR-023).

Writes append one `AuditEvent` carrying actor role, action, target, and time without patient
content. Updates and deletes are rejected at the ORM layer and, on PostgreSQL, by the trigger
installed in the initial migration. The scheduled retention job removes audit rows older than the
90-day retention window through `purge_expired_audit_events`, the only controlled exception.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from sqlalchemy import Delete, Table, Update, delete, event, text
from sqlalchemy.orm import ORMExecuteState, Session

from app.db.base import new_id
from app.db.types import utcnow
from app.models.audit import AuditEvent

ActorRole = Literal["patient", "clinician", "system", "admin"]
AuditAction = Literal[
    "consent_captured",
    "consent_revoked",
    "link_access",
    "consultation_deleted",
    "admin_access",
]
TargetType = Literal["consultation", "consent", "transcript", "photo", "preference"]

_ACTOR_ROLES = frozenset({"patient", "clinician", "system", "admin"})
_ACTIONS = frozenset(
    {"consent_captured", "consent_revoked", "link_access", "consultation_deleted", "admin_access"}
)
_TARGET_TYPES = frozenset({"consultation", "consent", "transcript", "photo", "preference"})
_RETENTION_PURGE_FLAG = "audit_retention_purge"
_POSTGRES_RETENTION_SETTING = "medclarity.audit_retention_purge"


class AuditImmutableError(RuntimeError):
    """Raised when code attempts to mutate or delete an append-only audit row."""


class AuditValidationError(ValueError):
    """Raised when an audit append does not match the AuditEvent schema enum values."""


class AuditStore:
    """Append-only writer for `AuditEvent` rows within the caller's transaction."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def append(
        self,
        *,
        actor_role: ActorRole,
        action: AuditAction,
        target_type: TargetType,
        target_id: str,
        consultation_id: str | None = None,
        occurred_at: datetime | None = None,
        event_id: str | None = None,
    ) -> AuditEvent:
        """Append one audit event; the caller owns the surrounding transaction boundary."""
        if actor_role not in _ACTOR_ROLES:
            raise AuditValidationError("invalid audit actor role")
        if action not in _ACTIONS:
            raise AuditValidationError("invalid audit action")
        if target_type not in _TARGET_TYPES:
            raise AuditValidationError("invalid audit target type")
        if not target_id or len(target_id) > 128:
            raise AuditValidationError("audit target identifier is required and bounded")
        if consultation_id is not None and len(consultation_id) > 128:
            raise AuditValidationError("audit consultation identifier is bounded")

        record = AuditEvent(
            id=event_id or new_id(),
            consultation_id=consultation_id,
            actor_role=actor_role,
            action=action,
            target_type=target_type,
            target_id=target_id,
            occurred_at=occurred_at or utcnow(),
        )
        self._session.add(record)
        self._session.flush()
        return record


@event.listens_for(AuditEvent, "before_update")
def _reject_audit_update(_mapper: object, _connection: object, _target: AuditEvent) -> None:
    raise AuditImmutableError("audit_events rows are append-only and cannot be updated")


@event.listens_for(AuditEvent, "before_delete")
def _reject_audit_delete(_mapper: object, _connection: object, _target: AuditEvent) -> None:
    raise AuditImmutableError("audit_events rows are append-only and cannot be deleted")


@event.listens_for(Session, "do_orm_execute")
def _reject_bulk_audit_mutation(state: ORMExecuteState) -> None:
    statement = state.statement
    if not isinstance(statement, (Update, Delete)):
        return
    target = statement.table
    if not isinstance(target, Table) or target.name != AuditEvent.__tablename__:
        return
    if isinstance(statement, Delete) and state.session.info.get(_RETENTION_PURGE_FLAG) is True:
        return
    raise AuditImmutableError("audit_events rows are append-only and cannot be mutated")


def purge_expired_audit_events(session: Session, cutoff: datetime) -> int:
    """Delete audit rows at or before `cutoff` as the single controlled retention purge path.

    The caller must own the transaction. On PostgreSQL the transaction-local setting unlocks the
    database trigger for this statement only; otherwise triggers reject deletes.
    """
    if cutoff.tzinfo is None:
        raise ValueError("cutoff must be timezone-aware UTC")
    session.info[_RETENTION_PURGE_FLAG] = True
    try:
        if session.bind is not None and session.bind.dialect.name == "postgresql":
            session.execute(
                text("SELECT set_config(:setting, 'on', true)"),
                {"setting": _POSTGRES_RETENTION_SETTING},
            )
        result = session.execute(delete(AuditEvent).where(AuditEvent.occurred_at <= cutoff))
        return int(getattr(result, "rowcount", 0) or 0)
    finally:
        session.info.pop(_RETENTION_PURGE_FLAG, None)
