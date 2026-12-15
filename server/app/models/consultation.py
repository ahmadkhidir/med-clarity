"""Consultation lifecycle, consent, and signed access-link models."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, new_id
from app.db.types import UtcDateTime, utcnow


class Consultation(Base):
    """Sensitive health data: one consultation and its lifecycle state."""

    __tablename__ = "consultations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('consent_pending','recording','processing','ready','failed','deleted')",
            name="status_valid",
        ),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt", UtcDateTime, nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        "updatedAt", UtcDateTime, nullable=False, default=utcnow
    )
    follow_up_date: Mapped[date | None] = mapped_column("followUpDate", Date, nullable=True)
    retention_expires_at: Mapped[datetime] = mapped_column(
        "retentionExpiresAt", UtcDateTime, nullable=False
    )


class ConsentRecord(Base):
    """Personal data: patient and clinician consent captured for one consultation."""

    __tablename__ = "consent_records"
    __table_args__ = (
        CheckConstraint("\"consentMethod\" IN ('screen','spoken','mixed')", name="method_valid"),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    consultation_id: Mapped[str] = mapped_column(
        "consultationId",
        String(128),
        ForeignKey("consultations.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    patient_consented: Mapped[bool] = mapped_column("patientConsented", Boolean, nullable=False)
    clinician_consented: Mapped[bool] = mapped_column("clinicianConsented", Boolean, nullable=False)
    patient_consented_at: Mapped[datetime | None] = mapped_column(
        "patientConsentedAt", UtcDateTime, nullable=True
    )
    clinician_consented_at: Mapped[datetime | None] = mapped_column(
        "clinicianConsentedAt", UtcDateTime, nullable=True
    )
    consent_method: Mapped[str] = mapped_column("consentMethod", String(16), nullable=False)
    declined_at: Mapped[datetime | None] = mapped_column("declinedAt", UtcDateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column("revokedAt", UtcDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt", UtcDateTime, nullable=False, default=utcnow
    )


class AccessLink(Base):
    """Personal data: a signed link that grants access to one consultation."""

    __tablename__ = "access_links"
    __table_args__ = (
        CheckConstraint(
            '"tokenHash" IS NULL OR length("tokenHash") <= 128', name="token_hash_max_length"
        ),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    consultation_id: Mapped[str] = mapped_column(
        "consultationId",
        String(128),
        ForeignKey("consultations.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column("tokenHash", String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column("expiresAt", UtcDateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column("revokedAt", UtcDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt", UtcDateTime, nullable=False, default=utcnow
    )
