"""S3-compatible object storage adapter for short-lived audio and prescription photos.

Implements signed read/write URLs, server-side write/read helpers, and idempotent delete for the
`audio` and `photos` buckets configured from the environment (NFR-018, NFR-035, NFR-037). Audio
and photo bytes never enter logs.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Protocol

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import ClientError  # type: ignore[import-untyped]

from app.core.config import Settings

_MAX_PRESIGN_SECONDS = 604800
_DEFAULT_PRESIGN_SECONDS = 900
_SERVER_SIDE_ENCRYPTION = "AES256"


class Bucket(StrEnum):
    """Logical buckets named by the specification's data architecture."""

    AUDIO = "audio"
    PHOTO = "photos"


class ObjectStoreError(RuntimeError):
    """Raised when the object store rejects an operation; carries only the provider error code."""

    def __init__(self, code: str) -> None:
        super().__init__(f"object store operation failed: {code}")
        self.code = code


class ObjectStoreConfigurationError(RuntimeError):
    """Raised when required object-store settings are absent; never echoes credential values."""


class ObjectStore(Protocol):
    """Interface for signed read/write access and deletion of stored objects."""

    def presigned_put_url(
        self,
        bucket: Bucket,
        key: str,
        content_type: str,
        expires_in: int = _DEFAULT_PRESIGN_SECONDS,
    ) -> str:
        """Return a signed URL that permits one PUT for the given object and content type."""

    def presigned_get_url(
        self, bucket: Bucket, key: str, expires_in: int = _DEFAULT_PRESIGN_SECONDS
    ) -> str:
        """Return a signed URL that permits a read of the given object."""

    def put_bytes(self, bucket: Bucket, key: str, data: bytes, content_type: str) -> None:
        """Write an object once with AES-256 server-side encryption."""

    def get_bytes(self, bucket: Bucket, key: str) -> bytes:
        """Read an object's bytes."""

    def delete(self, bucket: Bucket, key: str) -> None:
        """Delete an object idempotently."""


def _validate_key(key: str) -> str:
    if not key or len(key) > 256:
        raise ValueError("object key must be non-empty and at most 256 characters")
    return key


def _validate_expiry(expires_in: int) -> int:
    if expires_in < 1 or expires_in > _MAX_PRESIGN_SECONDS:
        raise ValueError("signed URL expiry must be between 1 and 604800 seconds")
    return expires_in


def _error_code(exc: ClientError) -> str:
    error = exc.response.get("Error", {})
    code = error.get("Code") if isinstance(error, dict) else None
    return str(code) if code else "unknown"


class S3ObjectStore:
    """Boto3 implementation of the object-store adapter for S3 and local MinIO/Silo."""

    def __init__(self, *, client: Any, bucket_audio: str, bucket_photos: str) -> None:
        if not bucket_audio or not bucket_photos:
            raise ObjectStoreConfigurationError("object storage bucket names are required")
        self._client = client
        self._buckets = {Bucket.AUDIO: bucket_audio, Bucket.PHOTO: bucket_photos}

    @classmethod
    def from_settings(cls, settings: Settings) -> S3ObjectStore:
        """Build an adapter from environment-backed settings."""
        if settings.object_storage_access_key is None or settings.object_storage_secret_key is None:
            raise ObjectStoreConfigurationError(
                "object storage access and secret keys are required"
            )
        if not settings.object_storage_endpoint or not settings.object_storage_region:
            raise ObjectStoreConfigurationError("object storage endpoint and region are required")
        client = boto3.client(
            "s3",
            endpoint_url=settings.object_storage_endpoint,
            region_name=settings.object_storage_region,
            aws_access_key_id=settings.object_storage_access_key.get_secret_value(),
            aws_secret_access_key=settings.object_storage_secret_key.get_secret_value(),
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )
        return cls(
            client=client,
            bucket_audio=settings.object_storage_bucket_audio,
            bucket_photos=settings.object_storage_bucket_photos,
        )

    def _bucket_name(self, bucket: Bucket) -> str:
        try:
            name = self._buckets[bucket]
        except KeyError as exc:
            raise ValueError("unknown object storage bucket") from exc
        if not name:
            raise ObjectStoreConfigurationError("object storage bucket name is required")
        return name

    def presigned_put_url(
        self,
        bucket: Bucket,
        key: str,
        content_type: str,
        expires_in: int = _DEFAULT_PRESIGN_SECONDS,
    ) -> str:
        """Return a signed URL that permits one PUT for the object with AES-256 encryption."""
        validate_key = _validate_key(key)
        if not content_type:
            raise ValueError("content_type is required")
        validate_expiry = _validate_expiry(expires_in)
        url: str = self._client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self._bucket_name(bucket),
                "Key": validate_key,
                "ContentType": content_type,
                "ServerSideEncryption": _SERVER_SIDE_ENCRYPTION,
            },
            ExpiresIn=validate_expiry,
            HttpMethod="PUT",
        )
        return url

    def presigned_get_url(
        self, bucket: Bucket, key: str, expires_in: int = _DEFAULT_PRESIGN_SECONDS
    ) -> str:
        """Return a signed URL that permits a read of the object."""
        validate_key = _validate_key(key)
        validate_expiry = _validate_expiry(expires_in)
        url: str = self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket_name(bucket), "Key": validate_key},
            ExpiresIn=validate_expiry,
            HttpMethod="GET",
        )
        return url

    def put_bytes(self, bucket: Bucket, key: str, data: bytes, content_type: str) -> None:
        """Write an object with AES-256 server-side encryption."""
        validate_key = _validate_key(key)
        if not content_type:
            raise ValueError("content_type is required")
        try:
            self._client.put_object(
                Bucket=self._bucket_name(bucket),
                Key=validate_key,
                Body=data,
                ContentType=content_type,
                ServerSideEncryption=_SERVER_SIDE_ENCRYPTION,
            )
        except ClientError as exc:
            raise ObjectStoreError(_error_code(exc)) from None

    def get_bytes(self, bucket: Bucket, key: str) -> bytes:
        """Read an object's bytes."""
        validate_key = _validate_key(key)
        try:
            response = self._client.get_object(Bucket=self._bucket_name(bucket), Key=validate_key)
        except ClientError as exc:
            raise ObjectStoreError(_error_code(exc)) from None
        body = response["Body"]
        data: bytes = bytes(body.read())
        close = getattr(body, "close", None)
        if callable(close):
            close()
        return data

    def delete(self, bucket: Bucket, key: str) -> None:
        """Delete an object idempotently (S3 DELETE succeeds when the key is already absent)."""
        validate_key = _validate_key(key)
        try:
            self._client.delete_object(Bucket=self._bucket_name(bucket), Key=validate_key)
        except ClientError as exc:
            raise ObjectStoreError(_error_code(exc)) from None
