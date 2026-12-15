"""Hourly retention and deletion runner for deployed environments (NFR-023, NFR-035..NFR-042).

The retention periods are owned by the application job in ``app.jobs.retention`` and the
specification; this wrapper only supplies deployed runtime wiring and an hourly idempotency key.
Each eligible purge writes its audit event through the shared job path with no patient content in
logs.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime

from app.adapters.object_store import S3ObjectStore
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import (
    create_engine_from_url,
    create_session_factory,
    database_url_from_settings,
)
from app.jobs.clock import SystemClock
from app.jobs.retention import RetentionJob


def main() -> int:
    """Run one hourly retention/deletion pass and return a process exit code."""
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine_from_url(database_url_from_settings(settings))
    try:
        job = RetentionJob(
            session_factory=create_session_factory(engine),
            object_store=S3ObjectStore.from_settings(settings),
            clock=SystemClock(),
        )
        # One key per hourly window keeps retries within the same scheduled window idempotent.
        idempotency_key = f"retention-{datetime.now(UTC).strftime('%Y%m%dT%H')}"
        job.run(idempotency_key)
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
