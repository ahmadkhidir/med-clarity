"""Status-only failures shared by recording validation and the recording service."""

from __future__ import annotations


class RecordingServiceError(Exception):
    """Domain or entry-point failure translated to the shared HTTP error envelope."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"recording operation failed with status {status_code}")
        self.status_code = status_code
