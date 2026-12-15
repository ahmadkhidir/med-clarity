"""Deterministic object-store adapter tests with botocore stubs and no live network (NFR-018)."""

from __future__ import annotations

from io import BytesIO
from typing import Any
from urllib.parse import parse_qs, urlparse

import boto3
import pytest
from botocore.config import Config
from botocore.response import StreamingBody
from botocore.stub import Stubber

from app.adapters.object_store import (
    Bucket,
    ObjectStoreConfigurationError,
    ObjectStoreError,
    S3ObjectStore,
)
from app.core.config import Settings


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "object_storage_endpoint": "http://127.0.0.1:9",
        "object_storage_region": "eu-frankfurt-1",
        "object_storage_bucket_audio": "medclarity-audio",
        "object_storage_bucket_photos": "medclarity-photos",
        "object_storage_access_key": "test-access-key",
        "object_storage_secret_key": "test-secret-key",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _stub_client() -> Any:
    return boto3.client(
        "s3",
        endpoint_url="http://127.0.0.1:9",
        region_name="eu-frankfurt-1",
        aws_access_key_id="test-access-key",
        aws_secret_access_key="test-secret-key",
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def test_from_settings_requires_credentials_without_exposing_values() -> None:
    settings = _settings(object_storage_access_key=None, object_storage_secret_key=None)
    with pytest.raises(ObjectStoreConfigurationError) as info:
        S3ObjectStore.from_settings(settings)
    assert "test-secret-key" not in str(info.value)


def test_signed_read_and_write_urls_are_configured_from_env() -> None:
    store = S3ObjectStore.from_settings(_settings())

    put_url = store.presigned_put_url(Bucket.AUDIO, "audio/c-1.webm", "audio/webm", expires_in=300)
    parsed_put = urlparse(put_url)
    put_query = parse_qs(parsed_put.query)
    assert parsed_put.netloc == "127.0.0.1:9"
    assert parsed_put.path == "/medclarity-audio/audio/c-1.webm"
    assert "X-Amz-Signature" in put_query
    assert put_query["X-Amz-Expires"] == ["300"]
    assert "x-amz-server-side-encryption" in put_query["X-Amz-SignedHeaders"][0]

    get_url = store.presigned_get_url(Bucket.PHOTO, "photos/rx-1.jpg", expires_in=120)
    parsed_get = urlparse(get_url)
    get_query = parse_qs(parsed_get.query)
    assert parsed_get.path == "/medclarity-photos/photos/rx-1.jpg"
    assert "X-Amz-Signature" in get_query
    assert get_query["X-Amz-Expires"] == ["120"]
    assert "x-amz-server-side-encryption" not in get_query["X-Amz-SignedHeaders"][0]


def test_put_bytes_writes_with_server_side_encryption() -> None:
    client = _stub_client()
    stubber = Stubber(client)
    stubber.add_response(
        "put_object",
        {},
        {
            "Bucket": "medclarity-audio",
            "Key": "audio/c-1.webm",
            "Body": b"fake-audio-bytes",
            "ContentType": "audio/webm",
            "ServerSideEncryption": "AES256",
        },
    )
    store = S3ObjectStore(
        client=client,
        bucket_audio="medclarity-audio",
        bucket_photos="medclarity-photos",
    )  # deterministic stubbed client; no network path exists.
    with stubber:
        store.put_bytes(Bucket.AUDIO, "audio/c-1.webm", b"fake-audio-bytes", "audio/webm")
    stubber.assert_no_pending_responses()


def test_get_bytes_reads_object_stream() -> None:
    client = _stub_client()
    stubber = Stubber(client)
    payload = b"fake-photo-bytes"
    stubber.add_response(
        "get_object",
        {
            "Body": StreamingBody(BytesIO(payload), len(payload)),
            "ContentType": "image/jpeg",
        },
        {"Bucket": "medclarity-photos", "Key": "photos/rx-1.jpg"},
    )
    store = S3ObjectStore(
        client=client,
        bucket_audio="medclarity-audio",
        bucket_photos="medclarity-photos",
    )
    with stubber:
        assert store.get_bytes(Bucket.PHOTO, "photos/rx-1.jpg") == payload
    stubber.assert_no_pending_responses()


def test_delete_calls_s3_delete_object() -> None:
    client = _stub_client()
    stubber = Stubber(client)
    stubber.add_response(
        "delete_object",
        {},
        {"Bucket": "medclarity-audio", "Key": "audio/c-1.webm"},
    )
    store = S3ObjectStore(
        client=client,
        bucket_audio="medclarity-audio",
        bucket_photos="medclarity-photos",
    )
    with stubber:
        store.delete(Bucket.AUDIO, "audio/c-1.webm")
    stubber.assert_no_pending_responses()


def test_provider_errors_map_to_code_only() -> None:
    client = _stub_client()
    stubber = Stubber(client)
    stubber.add_client_error(
        "put_object",
        service_error_code="AccessDenied",
        service_message="Access Denied",
        http_status_code=403,
    )
    store = S3ObjectStore(
        client=client,
        bucket_audio="medclarity-audio",
        bucket_photos="medclarity-photos",
    )
    with stubber, pytest.raises(ObjectStoreError) as info:
        store.put_bytes(Bucket.AUDIO, "audio/secret-name.webm", b"secret-audio", "audio/webm")
    assert info.value.code == "AccessDenied"
    assert "secret" not in str(info.value)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"bucket": Bucket.AUDIO, "key": "", "content_type": "audio/webm", "expires_in": 60},
        {"bucket": Bucket.AUDIO, "key": "k" * 257, "content_type": "audio/webm", "expires_in": 60},
        {"bucket": Bucket.AUDIO, "key": "key", "content_type": "", "expires_in": 60},
        {"bucket": Bucket.AUDIO, "key": "key", "content_type": "audio/webm", "expires_in": 0},
        {
            "bucket": Bucket.AUDIO,
            "key": "key",
            "content_type": "audio/webm",
            "expires_in": 604801,
        },
    ],
)
def test_signed_url_input_bounds(kwargs: dict[str, Any]) -> None:
    store = S3ObjectStore.from_settings(_settings())
    with pytest.raises(ValueError):
        store.presigned_put_url(**kwargs)
