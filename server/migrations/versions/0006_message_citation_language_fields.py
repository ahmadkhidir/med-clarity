"""Add MessageCitation quote language and translation fields (FEAT-006).

Revision ID: 0006_message_citation_language
Revises: 0005_explanation_uniqueness
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_message_citation_language"
down_revision: str | None = "0005_explanation_uniqueness"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_QUOTE_LANGUAGE_VALUES = "'en-NG','pcm','ha','yo','ig'"


def upgrade() -> None:
    op.add_column(
        "message_citations",
        sa.Column("quoteTranslation", sa.String(length=2000), nullable=True),
    )
    op.add_column(
        "message_citations",
        sa.Column("quoteLanguage", sa.String(length=16), nullable=True),
    )
    # Existing transcript citations predate stored quote languages; backfill from the
    # message language while leaving reference-field citations null.
    op.execute(
        """
        UPDATE message_citations AS citation
        SET "quoteLanguage" = message.language
        FROM messages AS message
        WHERE citation."messageId" = message.id
          AND citation."segmentId" IS NOT NULL
          AND citation."quoteLanguage" IS NULL
        """
    )
    op.create_check_constraint(
        op.f("ck_message_citations_quote_language_valid"),
        "message_citations",
        f'"quoteLanguage" IN ({_QUOTE_LANGUAGE_VALUES})',
    )
    op.create_check_constraint(
        op.f("ck_message_citations_quote_translation_max_length"),
        "message_citations",
        '"quoteTranslation" IS NULL OR length("quoteTranslation") <= 2000',
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_message_citations_quote_translation_max_length"),
        "message_citations",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_message_citations_quote_language_valid"),
        "message_citations",
        type_="check",
    )
    op.drop_column("message_citations", "quoteLanguage")
    op.drop_column("message_citations", "quoteTranslation")
