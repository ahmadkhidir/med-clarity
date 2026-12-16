"""Pinned language-model adapter configuration, request, and outcome mapping tests."""

from __future__ import annotations

import json
import urllib.error
from dataclasses import dataclass, field

import pytest
from pydantic import SecretStr

from app.adapters.language_model import (
    HttpLanguageModelAdapter,
    LanguageModelConfig,
    LanguageModelConfigurationError,
    LanguageModelMalformedOutput,
    LanguageModelProviderUnavailable,
    LanguageModelRateLimit,
    LanguageModelRefusal,
    LanguageModelRequest,
    LanguageModelTimeout,
    build_language_model_adapter,
)
from app.core.config import Settings

SECRET_KEY = "llm-secret-key-value-marker"
SECRET_TRANSCRIPT = "PATIENT_TRANSCRIPT_SECRET_MARKER"


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "language_model_provider": "synthetic-llm",
        "language_model_id": "llm-fixture-v1",
        "language_model_version": "2026-12-01",
        "language_model_api_key": SecretStr(SECRET_KEY),
        "language_model_endpoint": "https://llm.example.invalid/v1/generate",
        "language_model_temperature": 0.0,
        "language_model_top_p": 0.95,
        "language_model_max_output_tokens": 1024,
        "language_model_timeout_seconds": 7.5,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def _request() -> LanguageModelRequest:
    return LanguageModelRequest(
        system_prompt="Fixed system instructions.",
        prompt_version="visit-extraction-prompt-v1",
        schema_version="visit-extraction-v1",
        response_schema={"type": "object", "properties": {}},
        data={"transcript": [{"segmentId": "seg-1", "text": SECRET_TRANSCRIPT}]},
        idempotency_key="visit-extraction:c-1",
    )


@dataclass
class FakeResponse:
    body: bytes
    status: int = 200
    read_error: Exception | None = None
    closed: bool = field(default=False)

    def read(self) -> bytes:
        if self.read_error is not None:
            raise self.read_error
        return self.body

    def close(self) -> None:
        self.closed = True


@dataclass
class FakeOpener:
    response: FakeResponse | None = None
    error: Exception | None = None
    requests: list[object] = field(default_factory=list)
    timeouts: list[float] = field(default_factory=list)

    def __call__(self, request: object, *, timeout: float) -> FakeResponse:
        self.requests.append(request)
        self.timeouts.append(timeout)
        if self.error is not None:
            raise self.error
        assert self.response is not None
        return self.response


def test_config_requires_pinned_provider_model_version_endpoint_and_secret() -> None:
    config = LanguageModelConfig.from_settings(_settings())
    assert config.provider == "synthetic-llm"
    assert config.model_id == "llm-fixture-v1"
    assert config.model_version == "2026-12-01"
    assert config.temperature == 0.0
    assert config.top_p == 0.95
    assert config.max_output_tokens == 1024
    assert config.timeout_seconds == 7.5
    assert config.api_key.get_secret_value() == SECRET_KEY

    for overrides in (
        {"language_model_provider": None},
        {"language_model_id": "latest"},
        {"language_model_version": "current"},
        {"language_model_version": ""},
        {"language_model_endpoint": None},
        {"language_model_api_key": None},
        {"language_model_api_key": SecretStr("  ")},
    ):
        with pytest.raises(LanguageModelConfigurationError) as exc_info:
            LanguageModelConfig.from_settings(_settings(**overrides))
        assert SECRET_KEY not in str(exc_info.value)

    adapter = build_language_model_adapter(_settings())
    assert isinstance(adapter, HttpLanguageModelAdapter)


def test_request_sends_pinned_model_decoding_schema_and_separates_untrusted_data() -> None:
    response = FakeResponse(
        body=json.dumps({"output": {"items": [], "schemaVersion": "visit-extraction-v1"}}).encode()
    )
    opener = FakeOpener(response=response)
    adapter = HttpLanguageModelAdapter(
        LanguageModelConfig.from_settings(_settings()), opener=opener
    )

    result = adapter.generate(_request())

    assert result == {"items": [], "schemaVersion": "visit-extraction-v1"}
    assert response.closed is True
    assert opener.timeouts == [7.5]
    request = opener.requests[0]
    assert request.full_url == "https://llm.example.invalid/v1/generate"  # type: ignore[attr-defined]
    headers = {key.lower(): value for key, value in request.headers.items()}  # type: ignore[attr-defined]
    assert headers["authorization"] == f"Bearer {SECRET_KEY}"
    assert headers["content-type"] == "application/json"
    body = json.loads(request.data.decode("utf-8"))  # type: ignore[attr-defined]
    assert body["provider"] == "synthetic-llm"
    assert body["model_id"] == "llm-fixture-v1"
    assert body["model_version"] == "2026-12-01"
    assert body["temperature"] == 0.0
    assert body["top_p"] == 0.95
    assert body["max_output_tokens"] == 1024
    assert body["prompt_version"] == "visit-extraction-prompt-v1"
    assert body["schema_version"] == "visit-extraction-v1"
    assert body["system_prompt"] == "Fixed system instructions."
    assert body["data"]["transcript"][0]["text"] == SECRET_TRANSCRIPT
    assert "Fixed system instructions." not in json.dumps(body["data"])


def test_provider_output_string_or_direct_items_are_parsed_and_refusal_maps() -> None:
    content_adapter = HttpLanguageModelAdapter(
        LanguageModelConfig.from_settings(_settings()),
        opener=FakeOpener(
            response=FakeResponse(body=json.dumps({"content": '{"items": []}'}).encode())
        ),
    )
    assert content_adapter.generate(_request()) == {"items": []}

    direct_adapter = HttpLanguageModelAdapter(
        LanguageModelConfig.from_settings(_settings()),
        opener=FakeOpener(
            response=FakeResponse(body=json.dumps({"items": [], "schemaVersion": "v"}).encode())
        ),
    )
    assert direct_adapter.generate(_request()) == {"items": [], "schemaVersion": "v"}

    for payload in ({"refused": True}, {"status": "refused"}):
        refusal_adapter = HttpLanguageModelAdapter(
            LanguageModelConfig.from_settings(_settings()),
            opener=FakeOpener(response=FakeResponse(body=json.dumps(payload).encode())),
        )
        with pytest.raises(LanguageModelRefusal):
            refusal_adapter.generate(_request())

    for status in (400, 401, 403, 422):
        error = urllib.error.HTTPError(
            "https://llm.example.invalid", status, "error", {}, None  # type: ignore[arg-type]
        )
        adapter = HttpLanguageModelAdapter(
            LanguageModelConfig.from_settings(_settings()),
            opener=FakeOpener(error=error),
        )
        with pytest.raises(LanguageModelRefusal):
            adapter.generate(_request())


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (408, LanguageModelTimeout),
        (504, LanguageModelTimeout),
        (429, LanguageModelRateLimit),
        (500, LanguageModelProviderUnavailable),
        (503, LanguageModelProviderUnavailable),
    ],
)
def test_http_statuses_map_to_settled_error_kinds(
    status: int, expected: type[Exception]
) -> None:
    adapter = HttpLanguageModelAdapter(
        LanguageModelConfig.from_settings(_settings()),
        opener=FakeOpener(response=FakeResponse(body=b"{}", status=status)),
    )
    with pytest.raises(expected):
        adapter.generate(_request())


@pytest.mark.parametrize(
    "body",
    [
        b"not-json",
        b"[]",
        b"{}",
        b'{"output": "not-json"}',
        b'{"output": []}',
        b'{"output": "[]"}',
    ],
)
def test_malformed_provider_output_maps_to_malformed_output(body: bytes) -> None:
    adapter = HttpLanguageModelAdapter(
        LanguageModelConfig.from_settings(_settings()),
        opener=FakeOpener(response=FakeResponse(body=body)),
    )
    with pytest.raises(LanguageModelMalformedOutput):
        adapter.generate(_request())


def test_timeout_and_unavailable_transport_mapping_does_not_echo_secrets() -> None:
    config = LanguageModelConfig.from_settings(_settings())
    for opener in (
        FakeOpener(error=TimeoutError()),
        FakeOpener(error=urllib.error.URLError(TimeoutError())),
        FakeOpener(response=FakeResponse(body=b"", read_error=TimeoutError())),
    ):
        adapter = HttpLanguageModelAdapter(config, opener=opener)
        with pytest.raises(LanguageModelTimeout) as exc_info:
            adapter.generate(_request())
        assert SECRET_KEY not in str(exc_info.value)
        assert SECRET_TRANSCRIPT not in str(exc_info.value)

    for opener in (
        FakeOpener(error=urllib.error.URLError("no route")),
        FakeOpener(error=RuntimeError("provider body with secret")),
        FakeOpener(response=FakeResponse(body=b"", read_error=OSError("broken pipe"))),
    ):
        adapter = HttpLanguageModelAdapter(config, opener=opener)
        with pytest.raises(LanguageModelProviderUnavailable) as exc_info:
            adapter.generate(_request())
        message = str(exc_info.value)
        assert SECRET_KEY not in message
        assert SECRET_TRANSCRIPT not in message
        assert "provider body with secret" not in message
