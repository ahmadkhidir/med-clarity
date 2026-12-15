"""Append-only audit event model (NFR-023)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, new_id
from app.db.types import UtcDateTime, utcnow


class AuditEvent(Base):
    """Personal data: one consent, access, deletion, or admin event in the audit log.

    Rows are append-only. The database trigger in the initial migration and the ORM guards in
    `app.db.audit_store` reject updates and deletes; only the controlled 90-day retention purge
    path may remove expired rows.
    """

    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint(
            "\"actorRole\" IN ('patient','clinician','system','admin')", name="actor_role_valid"
        ),
        CheckConstraint(
            "action IN "
            "('consent_captured','consent_revoked','link_access','consultation_deleted','admin_access')",
            name="action_valid",
        ),
        CheckConstraint(
            "\"targetType\" IN ('consultation','consent','transcript','photo','preference')",
            name="target_type_valid",
        ),
        CheckConstraint(
            '"targetId" IS NULL OR length("targetId") <= 128', name="target_id_max_length"
        ),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    consultation_id: Mapped[str | None] = mapped_column(
        "consultationId", String(128), nullable=True
    )
    actor_role: Mapped[str] = mapped_column("actorRole", String(16), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    target_type: Mapped[str] = mapped_column("targetType", String(16), nullable=False)
    target_id: Mapped[str] = mapped_column("targetId", String(128), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        "occurredAt", UtcDateTime, nullable=False, default=utcnow
    )
