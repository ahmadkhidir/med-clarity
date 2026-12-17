"""Status-only failures shared by prescription-photo parsing and the medicine-check service."""

from __future__ import annotations


class PrescriptionPhotoServiceError(Exception):
    """Domain or entry-point failure translated to the shared HTTP error envelope."""

    def __init__(
        self,
        status_code: int,
        *,
        message: str | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(f"medicine check operation failed with status {status_code}")
        self.status_code = status_code
        self.message = message
        self.retryable = retryable
