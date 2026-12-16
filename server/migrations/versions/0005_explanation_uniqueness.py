"""Add one explanation per consultation and language (FEAT-005).

Revision ID: 0005_explanation_uniqueness
Revises: 0004_visit_extraction_queue
Create Date: 2026-12-16
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0005_explanation_uniqueness"
down_revision: str | None = "0004_visit_extraction_queue"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_explanations_consultation_language",
        "explanations",
        ["consultationId", "language"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_explanations_consultation_language",
        "explanations",
        type_="unique",
    )
