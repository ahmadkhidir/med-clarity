"""Pinned speech-synthesis adapter configuration, request, and outcome mapping tests."""

from __future__ import annotations

import urllib.error
from dataclasses import dataclass, field

import pytest
from pydantic import SecretStr

from app.adapters.speech_synthesis import (
    HttpSpeechSynthesisAdapter,
    SpeechSynthesisConfig,
    SpeechSynthesisConfigurationError,
    SpeechSynthesisMalformedOutput,
    SpeechSynthesisProviderUnavailable,
    SpeechSynthesisRateLimit,
    SpeechSynthesisRefusal,
    SpeechSynthesisTimeout,
    build_speech_synthesis_adapter,
)
from app.core.config import Settings

SECRET_KEY = "tts-secret-key-value-marker"
TEXT = "Take one tablet twice daily."


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "speech_synthesis_provider": "synthetic-tts",
        "speech_synthesis_model_id": "tts-fixture-v1",
        "speech_synthesis_api_key": SecretStr(SECRET_KEY),
        "speech_synthesis_endpoint": "https://tts.example.invalid/v1/synthesize",
        "speech_synthesis_timeout_seconds": 4.5,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@dataclass
class FakeResponse:
    body: bytes
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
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


def test_config_requires_pinned_provider_model_endpoint_and_secret() -> None:
    config = SpeechSynthesisConfig.from_settings(_settings())
    assert config.provider == "synthetic-tts"
    assert config.model_id == "tts-fixture-v1"
    assert config.endpoint == "https://tts.example.invalid/v1/synthesize"
    assert config.timeout_seconds == 4.5
    assert config.api_key.get_secret_value() == SECRET_KEY

    for overrides in (
        {"speech_synthesis_provider": None},
        {"speech_synthesis_model_id": "latest"},
        {"speech_synthesis_endpoint": None},
        {"speech_synthesis_endpoint": "  "},
        {"speech_synthesis_api_key": None},
        {"speech_synthesis_api_key": SecretStr("  ")},
    ):
        with pytest.raises(SpeechSynthesisConfigurationError) as exc_info:
            SpeechSynthesisConfig.from_settings(_settings(**overrides))
        assert SECRET_KEY not in str(exc_info.value)
        assert TEXT not in str(exc_info.value)

    adapter = build_speech_synthesis_adapter(_settings())
    assert isinstance(adapter, HttpSpeechSynthesisAdapter)


def test_request_sends_pinned_model_language_text_and_idempotency() -> None:
    response = FakeResponse(
        body=b"FAKE-MP3-BYTES", headers={"X-Duration-Seconds": "2.5"}
    )
    opener = FakeOpener(response=response)
    adapter = HttpSpeechSynthesisAdapter(
        SpeechSynthesisConfig.from_settings(_settings()), opener=opener
    )

    result = adapter.synthesize(
        TEXT, language="ha", idempotency_key="speech-synthesis:exp-1:ha:0:abc"
    )

    assert result.audio == b"FAKE-MP3-BYTES"
    assert result.duration_seconds == 2.5
    assert response.closed is True

    request = opener.requests[0]
    assert opener.timeouts == [4.5]
    assert request.full_url == "https://tts.example.invalid/v1/synthesize"  # type: ignore[attr-defined]
    headers = {key.lower(): value for key, value in request.headers.items()}  # type: ignore[attr-defined]
    assert headers["authorization"] == f"Bearer {SECRET_KEY}"
    assert headers["accept"] == "audio/mpeg"
    assert headers["user-agent"] == "MedClarity-Server/1.0"
    assert not headers["user-agent"].lower().startswith("python-urllib")
    assert headers["x-opencode-session"] == "medclarity-server"
    body = request.data  # type: ignore[attr-defined]
    assert b"synthetic-tts" in body
    assert b"tts-fixture-v1" in body
    assert b'"ha"' in body
    assert TEXT.encode() in body
    assert b"speech-synthesis:exp-1:ha:0:abc" in body


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (408, SpeechSynthesisTimeout),
        (504, SpeechSynthesisTimeout),
        (429, SpeechSynthesisRateLimit),
        (400, SpeechSynthesisRefusal),
        (422, SpeechSynthesisRefusal),
        (500, SpeechSynthesisProviderUnavailable),
        (503, SpeechSynthesisProviderUnavailable),
    ],
)
def test_provider_http_statuses_map_to_settled_error_kinds(
    status: int, expected: type[Exception]
) -> None:
    adapter = HttpSpeechSynthesisAdapter(
        SpeechSynthesisConfig.from_settings(_settings()),
        opener=FakeOpener(response=FakeResponse(body=b"{}", status=status)),
    )
    with pytest.raises(expected):
        adapter.synthesize(TEXT, language="en-NG", idempotency_key="k")


def test_empty_provider_body_maps_to_malformed_output() -> None:
    adapter = HttpSpeechSynthesisAdapter(
        SpeechSynthesisConfig.from_settings(_settings()),
        opener=FakeOpener(response=FakeResponse(body=b"")),
    )
    with pytest.raises(SpeechSynthesisMalformedOutput):
        adapter.synthesize(TEXT, language="en-NG", idempotency_key="k")


def test_timeout_and_unavailable_transport_mapping() -> None:
    config = SpeechSynthesisConfig.from_settings(_settings())
    timeout_cases = [
        FakeOpener(error=TimeoutError()),
        FakeOpener(error=urllib.error.URLError(TimeoutError())),
        FakeOpener(response=FakeResponse(body=b"", read_error=TimeoutError())),
    ]
    for opener in timeout_cases:
        adapter = HttpSpeechSynthesisAdapter(config, opener=opener)
        with pytest.raises(SpeechSynthesisTimeout):
            adapter.synthesize(TEXT, language="en-NG", idempotency_key="k")

    unavailable_cases = [
        FakeOpener(error=urllib.error.URLError("no route")),
        FakeOpener(error=RuntimeError("secret provider failure")),
        FakeOpener(response=FakeResponse(body=b"", read_error=OSError("broken pipe"))),
    ]
    for opener in unavailable_cases:
        adapter = HttpSpeechSynthesisAdapter(config, opener=opener)
        with pytest.raises(SpeechSynthesisProviderUnavailable) as exc_info:
            adapter.synthesize(TEXT, language="en-NG", idempotency_key="k")
        assert "secret provider failure" not in str(exc_info.value)
        assert TEXT not in str(exc_info.value)