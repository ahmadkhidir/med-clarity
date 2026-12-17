"""Index the shared operational job table for follow-up rate-limit queries (FEAT-006).

Follow-up requests share the internal `transcription_jobs` table under the `follow-up:`
idempotency-key namespace; no entity table changes. This migration adds the composite index used
to count and find a consultation's follow-up requests inside the request rate window.

Revision ID: 0007_follow_up_queue
Revises: 0006_message_citation_language
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0007_follow_up_queue"
down_revision: str | None = "0006_message_citation_language"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEX_NAME = "ix_transcription_jobs_consultation_created"


def upgrade() -> None:
    op.create_index(
        _INDEX_NAME,
        "transcription_jobs",
        ["consultationId", "createdAt"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(_INDEX_NAME, table_name="transcription_jobs")
