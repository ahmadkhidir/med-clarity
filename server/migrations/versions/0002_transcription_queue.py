"""Add the internal PostgreSQL-backed transcription queue (FEAT-003, NFR-001, NFR-035).

Revision ID: 0002_transcription_queue
Revises: 0001_initial_schema
Create Date: 2026-12-16
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.types

# Importing the internal queue model registers its table on Base.metadata so alembic check
# compares the upgraded schema against the full metadata.
import app.models.transcription  # noqa: F401

revision: str = "0002_transcription_queue"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "transcription_jobs",
        sa.Column("id", sa.String(length=128), nullable=False),
        sa.Column("consultationId", sa.String(length=128), nullable=False),
        sa.Column("recordingId", sa.String(length=128), nullable=False),
        sa.Column("idempotencyKey", sa.String(length=256), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column(
            "nextAttemptAt", app.db.types.UtcDateTime(timezone=True), nullable=False
        ),
        sa.Column("leaseExpiresAt", app.db.types.UtcDateTime(timezone=True), nullable=True),
        sa.Column("lastErrorCode", sa.String(length=64), nullable=True),
        sa.Column("outcome", sa.String(length=32), nullable=True),
        sa.Column("createdAt", app.db.types.UtcDateTime(timezone=True), nullable=False),
        sa.Column("updatedAt", app.db.types.UtcDateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "attempts >= 0", name=op.f("ck_transcription_jobs_attempts_non_negative")
        ),
        sa.CheckConstraint(
            '"idempotencyKey" IS NULL OR length("idempotencyKey") <= 256',
            name=op.f("ck_transcription_jobs_idempotency_key_max_length"),
        ),
        sa.CheckConstraint(
            '"lastErrorCode" IS NULL OR length("lastErrorCode") <= 64',
            name=op.f("ck_transcription_jobs_last_error_code_max_length"),
        ),
        sa.CheckConstraint(
            "outcome IS NULL OR outcome IN ('transcribed','no_speech','cancelled')",
            name=op.f("ck_transcription_jobs_outcome_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('queued','processing','completed','failed','dead_letter','cancelled')",
            name=op.f("ck_transcription_jobs_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["consultationId"],
            ["consultations.id"],
            name=op.f("fk_transcription_jobs_consultationId_consultations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["recordingId"],
            ["recordings.id"],
            name=op.f("fk_transcription_jobs_recordingId_recordings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transcription_jobs")),
        sa.UniqueConstraint("idempotencyKey", name="uq_transcription_jobs_idempotencyKey"),
    )
    op.create_index(
        "ix_transcription_jobs_status_next_attempt",
        "transcription_jobs",
        ["status", "nextAttemptAt"],
    )
    op.create_index(
        "ix_transcription_jobs_consultation_id",
        "transcription_jobs",
        ["consultationId"],
    )
    op.create_index(
        "ix_transcription_jobs_recording_id",
        "transcription_jobs",
        ["recordingId"],
    )


def downgrade() -> None:
    op.drop_index("ix_transcription_jobs_recording_id", table_name="transcription_jobs")
    op.drop_index("ix_transcription_jobs_consultation_id", table_name="transcription_jobs")
    op.drop_index(
        "ix_transcription_jobs_status_next_attempt", table_name="transcription_jobs"
    )
    op.drop_table("transcription_jobs")
