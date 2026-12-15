"""Medicine reference and medicine check models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, CheckConstraint, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, new_id
from app.db.types import UtcDateTime, utcnow


class MedicineReference(Base):
    """Public medicine reference data for one medicine, refreshed from openFDA and NEML."""

    __tablename__ = "medicine_references"
    __table_args__ = (
        CheckConstraint("source IN ('openFDA','NEML 2020')", name="source_valid"),
        CheckConstraint("uses IS NULL OR length(uses) <= 2000", name="uses_max_length"),
        CheckConstraint("dose IS NULL OR length(dose) <= 1000", name="dose_max_length"),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    generic_name: Mapped[str] = mapped_column("genericName", String(256), nullable=False)
    brand_names: Mapped[list[str]] = mapped_column("brandNames", JSON, nullable=False)
    strength: Mapped[str] = mapped_column(String(128), nullable=False)
    form: Mapped[str] = mapped_column(String(128), nullable=False)
    uses: Mapped[str] = mapped_column(String(2000), nullable=False)
    warnings: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    dose: Mapped[str] = mapped_column(String(1000), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    source_version: Mapped[str] = mapped_column("sourceVersion", String(128), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        "updatedAt", UtcDateTime, nullable=False, default=utcnow
    )


class MedicineCheck(Base):
    """Sensitive health data: a medicine check created from a photo or manual entry."""

    __tablename__ = "medicine_checks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','confirmed','mismatch','unverified')", name="status_valid"
        ),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="confidence_bounds",
        ),
        CheckConstraint(
            '"photoObjectKey" IS NULL OR length("photoObjectKey") <= 256',
            name="photo_object_key_max_length",
        ),
        CheckConstraint(
            '"medicineName" IS NULL OR length("medicineName") <= 200',
            name="medicine_name_max_length",
        ),
        CheckConstraint("strength IS NULL OR length(strength) <= 100", name="strength_max_length"),
        CheckConstraint(
            '"printedDose" IS NULL OR length("printedDose") <= 200',
            name="printed_dose_max_length",
        ),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True, default=new_id)
    consultation_id: Mapped[str] = mapped_column(
        "consultationId",
        String(128),
        ForeignKey("consultations.id", ondelete="CASCADE"),
        nullable=False,
    )
    belongs_to_consultation: Mapped[bool] = mapped_column(
        "belongsToConsultation", Boolean, nullable=False
    )
    photo_object_key: Mapped[str | None] = mapped_column(
        "photoObjectKey", String(256), nullable=True
    )
    medicine_name: Mapped[str] = mapped_column("medicineName", String(200), nullable=False)
    strength: Mapped[str] = mapped_column(String(100), nullable=False)
    printed_dose: Mapped[str] = mapped_column("printedDose", String(200), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    medicine_reference_id: Mapped[str | None] = mapped_column(
        "medicineReferenceId",
        String(128),
        ForeignKey("medicine_references.id", ondelete="SET NULL"),
        nullable=True,
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        "uploadedAt", UtcDateTime, nullable=False, default=utcnow
    )
    expires_at: Mapped[datetime | None] = mapped_column("expiresAt", UtcDateTime, nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column("confirmedAt", UtcDateTime, nullable=True)
