"""Add SummaryItem flags and genericName fields (FEAT-004).

Revision ID: 0003_visit_summary_item_fields
Revises: 0002_transcription_queue
Create Date: 2026-12-16
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_visit_summary_item_fields"
down_revision: str | None = "0002_transcription_queue"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Default existing rows to an empty flag list, then drop the server default so the database
    # matches the model, which supplies the application-side default.
    op.add_column(
        "summary_items",
        sa.Column("flags", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
    )
    op.alter_column("summary_items", "flags", server_default=None)
    op.add_column(
        "summary_items",
        sa.Column("genericName", sa.String(length=200), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_summary_items_generic_name_max_length"),
        "summary_items",
        '"genericName" IS NULL OR length("genericName") <= 200',
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_summary_items_generic_name_max_length"),
        "summary_items",
        type_="check",
    )
    op.drop_column("summary_items", "genericName")
    op.drop_column("summary_items", "flags")
