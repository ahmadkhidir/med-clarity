"""Enable the visit extraction queue on the shared operational job table (FEAT-004).

Revision ID: 0004_visit_extraction_queue
Revises: 0003_visit_summary_item_fields
Create Date: 2026-12-16
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_visit_extraction_queue"
down_revision: str | None = "0003_visit_summary_item_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EXTRACTION_PREDICATE = '"idempotencyKey" LIKE \'visit-extraction:%\''


def upgrade() -> None:
    # Extraction jobs are consultation-scoped and do not reference an audio recording. The row
    # remains in the shared internal queue table under its own idempotency-key namespace.
    with op.batch_alter_table("transcription_jobs") as batch_op:
        batch_op.alter_column(
            "recordingId",
            existing_type=sa.String(length=128),
            nullable=True,
        )


def downgrade() -> None:
    op.execute(f"DELETE FROM transcription_jobs WHERE {_EXTRACTION_PREDICATE}")
    with op.batch_alter_table("transcription_jobs") as batch_op:
        batch_op.alter_column(
            "recordingId",
            existing_type=sa.String(length=128),
            nullable=False,
        )
