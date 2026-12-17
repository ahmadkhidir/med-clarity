"""Pinned speech-recognition adapter configuration, request, and outcome mapping tests."""

from __future__ import annotations

import base64
import json
import urllib.error
from dataclasses import dataclass, field

import pytest
from pydantic import SecretStr

from app.adapters.speech_recognition import (
    HttpSpeechRecognitionAdapter,
    NoUsableSpeech,
    SpeechRecognitionConfig,
    SpeechRecognitionConfigurationError,
    SpeechRecognitionMalformedOutput,
    SpeechRecognitionProviderUnavailable,
    SpeechRecognitionRateLimit,
    SpeechRecognitionRefusal,
    SpeechRecognitionTimeout,
    SpeechRecognitionUnsupportedFormat,
    build_speech_recognition_adapter,
)
from app.core.config import Settings

SECRET_KEY = "asr-secret-key-value-marker"
AUDIO_BYTES = b"PATIENT_AUDIO_SECRET_MARKER_bytes"


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "speech_recognition_provider": "synthetic-asr",
        "speech_recognition_model_id": "asr-fixture-v1",
        "speech_recognition_model_version": "2026-12-01",
        "speech_recognition_api_key": SecretStr(SECRET_KEY),
        "speech_recognition_endpoint": "https://asr.example.invalid/v1/responses",
        "speech_recognition_language": "en-NG",
        "speech_recognition_temperature": 0.0,
        "speech_recognition_timeout_seconds": 4.5,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def _responses_payload(text: str) -> bytes:
    payload = {
        "id": "resp_fixture",
        "status": "completed",
        "output": [
            {"type": "reasoning", "summary": []},
            {
                "type": "message",
                "content": [{"type": "output_text", "text": text}],
            },
        ],
    }
    return json.dumps(payload).encode()


def _segments_text(segments: object) -> str:
    return json.dumps({"segments": segments})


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


def _adapter(opener: FakeOpener, **overrides: object) -> HttpSpeechRecognitionAdapter:
    return HttpSpeechRecognitionAdapter(
        SpeechRecognitionConfig.from_settings(_settings(**overrides)), opener=opener
    )


def test_config_requires_pinned_provider_model_version_endpoint_and_secret() -> None:
    config = SpeechRecognitionConfig.from_settings(_settings())
    assert config.provider == "synthetic-asr"
    assert config.model_id == "asr-fixture-v1"
    assert config.model_version == "2026-12-01"
    assert config.language == "en-NG"
    assert config.temperature == 0.0
    assert config.timeout_seconds == 4.5
    assert config.max_output_tokens == 16384
    assert config.api_key.get_secret_value() == SECRET_KEY

    for overrides in (
        {"speech_recognition_provider": None},
        {"speech_recognition_model_id": "latest"},
        {"speech_recognition_model_version": ""},
        {"speech_recognition_endpoint": None},
        {"speech_recognition_api_key": None},
        {"speech_recognition_api_key": SecretStr("  ")},
    ):
        with pytest.raises(SpeechRecognitionConfigurationError) as exc_info:
            SpeechRecognitionConfig.from_settings(_settings(**overrides))
        assert SECRET_KEY not in str(exc_info.value)

    adapter = build_speech_recognition_adapter(_settings())
    assert isinstance(adapter, HttpSpeechRecognitionAdapter)


def test_request_sends_responses_input_audio_with_explicit_user_agent() -> None:
    text = _segments_text(
        [
            {
                "speaker": "clinician",
                "startSeconds": 0,
                "endSeconds": 2.5,
                "text": "Take one tablet twice daily.",
                "confidence": 0.94,
                "overlap": False,
            }
        ]
    )
    response = FakeResponse(body=_responses_payload(text))
    opener = FakeOpener(response=response)

    result = _adapter(opener).transcribe(
        AUDIO_BYTES,
        mime_type="audio/wav",
        idempotency_key="transcription:rec-1",
    )

    assert len(result.segments) == 1
    segment = result.segments[0]
    assert segment.speaker == "clinician"
    assert segment.start_seconds == 0.0
    assert segment.end_seconds == 2.5
    assert segment.text == "Take one tablet twice daily."
    assert segment.confidence == 0.94
    assert segment.overlap is False
    assert response.closed is True

    request = opener.requests[0]
    assert opener.timeouts == [4.5]
    assert request.full_url == "https://asr.example.invalid/v1/responses"  # type: ignore[attr-defined]
    headers = {key.lower(): value for key, value in request.headers.items()}  # type: ignore[attr-defined]
    assert headers["authorization"] == f"Bearer {SECRET_KEY}"
    assert headers["accept"] == "application/json"
    assert headers["content-type"] == "application/json"
    assert headers["user-agent"] == "MedClarity-Server/1.0"
    assert not headers["user-agent"].lower().startswith("python-urllib")
    # Go gateway returns MissingSessionID/400 without x-opencode-session (#131).
    assert headers["x-opencode-session"] == "medclarity-server"
    assert headers["idempotency-key"] == "transcription:rec-1"

    body = json.loads(request.data.decode("utf-8"))  # type: ignore[attr-defined]
    assert body["model"] == "asr-fixture-v1"
    assert body["temperature"] == 0.0
    assert body["max_output_tokens"] == 16384
    assert body["text"] == {"format": {"type": "json_object"}}
    assert "en-NG" in body["instructions"]
    assert "clinician" in body["instructions"]
    content = body["input"][0]["content"]
    audio_part = next(part for part in content if part["type"] == "input_audio")
    # Documented Responses shape (#131): nested input_audio data/format, no "audio" key.
    assert audio_part == {
        "type": "input_audio",
        "input_audio": {
            "data": base64.b64encode(AUDIO_BYTES).decode("ascii"),
            "format": "wav",
        },
    }
    assert base64.b64decode(audio_part["input_audio"]["data"]) == AUDIO_BYTES


def test_mpeg_audio_maps_to_mp3_and_small_token_budget_is_floored() -> None:
    text = _segments_text(
        [
            {
                "speaker": "patient",
                "startSeconds": 0,
                "endSeconds": 1,
                "text": "Okay.",
                "confidence": 0.9,
            }
        ]
    )
    opener = FakeOpener(response=FakeResponse(body=_responses_payload(text)))
    adapter = _adapter(opener, speech_recognition_max_output_tokens=100)

    adapter.transcribe(AUDIO_BYTES, mime_type="audio/mpeg", idempotency_key="k")

    body = json.loads(opener.requests[0].data.decode("utf-8"))  # type: ignore[attr-defined]
    audio_part = body["input"][0]["content"][0]
    assert audio_part["type"] == "input_audio"
    assert audio_part["input_audio"]["format"] == "mp3"
    assert base64.b64decode(audio_part["input_audio"]["data"]) == AUDIO_BYTES
    assert "audio" not in audio_part
    assert body["max_output_tokens"] == 8192


@pytest.mark.parametrize("mime_type", ["audio/webm", "audio/mp4"])
def test_non_wav_mp3_audio_fails_before_any_provider_call(mime_type: str) -> None:
    opener = FakeOpener(response=FakeResponse(body=b"{}"))
    adapter = _adapter(opener)

    with pytest.raises(SpeechRecognitionUnsupportedFormat) as exc_info:
        adapter.transcribe(AUDIO_BYTES, mime_type=mime_type, idempotency_key="k")

    assert exc_info.value.code == "unsupported_format"
    assert opener.requests == []


def test_speaker_labels_normalize_and_estimates_clamp() -> None:
    text = _segments_text(
        [
            {
                "speaker": "Doctor",
                "startSeconds": -5,
                "endSeconds": 9999,
                "text": "Take one tablet.",
                "confidence": 1.4,
            },
            {
                "speaker": "SPEAKER_00",
                "start_seconds": 3,
                "end_seconds": 2,
                "text": "Unclear words.",
                "confidence": -0.2,
            },
            {
                "speaker": "Patient",
                "startSeconds": 4,
                "endSeconds": 5,
                "text": "Okay, doctor.",
                "confidence": 0.81,
            },
        ]
    )
    opener = FakeOpener(response=FakeResponse(body=_responses_payload(text)))

    result = _adapter(opener).transcribe(AUDIO_BYTES, mime_type="audio/wav", idempotency_key="k")

    first, second, third = result.segments
    assert first.speaker == "clinician"
    assert first.start_seconds == 0.0
    assert first.end_seconds == 600.0
    assert first.confidence == 1.0
    assert second.speaker == "unclear"
    assert second.start_seconds == 3.0
    assert second.end_seconds == 3.0
    assert second.confidence == 0.0
    assert third.speaker == "patient"
    assert third.confidence == 0.81


@pytest.mark.parametrize(
    "payload",
    [
        {"no_speech": True},
        {"noSpeech": True},
        {"segments": []},
        {
            "segments": [
                {
                    "speaker": "patient",
                    "startSeconds": 0,
                    "endSeconds": 1,
                    "text": "   ",
                    "confidence": 0.9,
                }
            ]
        },
    ],
)
def test_provider_no_usable_speech_maps_to_no_speech_error(payload: object) -> None:
    opener = FakeOpener(response=FakeResponse(body=json.dumps(payload).encode()))
    adapter = _adapter(opener)

    with pytest.raises(NoUsableSpeech):
        adapter.transcribe(AUDIO_BYTES, mime_type="audio/wav", idempotency_key="k")


def test_refusal_payload_content_part_and_http_4xx_map_to_refusal() -> None:
    refusal_body = json.dumps({"refused": True}).encode()
    refusal_adapter = _adapter(FakeOpener(response=FakeResponse(body=refusal_body)))
    with pytest.raises(SpeechRecognitionRefusal):
        refusal_adapter.transcribe(AUDIO_BYTES, mime_type="audio/wav", idempotency_key="k")

    content_refusal = json.dumps(
        {
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "refusal", "refusal": "cannot transcribe"}],
                }
            ],
        }
    ).encode()
    content_adapter = _adapter(FakeOpener(response=FakeResponse(body=content_refusal)))
    with pytest.raises(SpeechRecognitionRefusal):
        content_adapter.transcribe(AUDIO_BYTES, mime_type="audio/wav", idempotency_key="k")

    for status in (400, 401, 403, 422):
        error = urllib.error.HTTPError(
            "https://asr.example.invalid", status, "error", {}, None  # type: ignore[arg-type]
        )
        adapter = _adapter(FakeOpener(error=error))
        with pytest.raises(SpeechRecognitionRefusal):
            adapter.transcribe(AUDIO_BYTES, mime_type="audio/wav", idempotency_key="k")


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (408, SpeechRecognitionTimeout),
        (504, SpeechRecognitionTimeout),
        (429, SpeechRecognitionRateLimit),
        (500, SpeechRecognitionProviderUnavailable),
        (503, SpeechRecognitionProviderUnavailable),
    ],
)
def test_provider_http_statuses_map_to_settled_error_kinds(
    status: int, expected: type[Exception]
) -> None:
    adapter = _adapter(FakeOpener(response=FakeResponse(body=b"{}", status=status)))
    with pytest.raises(expected):
        adapter.transcribe(AUDIO_BYTES, mime_type="audio/wav", idempotency_key="k")


@pytest.mark.parametrize(
    "body",
    [
        b"not-json",
        b"[]",
        b"{}",
        b'{"segments": "wrong"}',
        b'{"segments": [1]}',
        json.dumps(
            {
                "segments": [
                    {
                        "speaker": "clinician",
                        "startSeconds": 0,
                        "endSeconds": 1,
                        "text": "hi",
                    }
                ]
            }
        ).encode(),
        json.dumps(
            {
                "segments": [
                    {
                        "speaker": "clinician",
                        "startSeconds": "0",
                        "endSeconds": 1,
                        "text": "hi",
                        "confidence": 0.9,
                    }
                ]
            }
        ).encode(),
        json.dumps(
            {
                "segments": [
                    {
                        "speaker": "clinician",
                        "startSeconds": 0,
                        "endSeconds": 1,
                        "text": "hi",
                        "confidence": 0.9,
                        "overlap": "yes",
                    }
                ]
            }
        ).encode(),
        _responses_payload("not-json"),
        _responses_payload(
            '{"segments": [{"speaker": "patient", "startSeconds": 0, "endSeconds": 1, '
            '"text": "hi", "confidence": Infinity}]}'
        ),
        json.dumps({"status": "incomplete", "output": []}).encode(),
    ],
)
def test_malformed_provider_output_maps_to_malformed_output(body: bytes) -> None:
    adapter = _adapter(FakeOpener(response=FakeResponse(body=body)))
    with pytest.raises(SpeechRecognitionMalformedOutput):
        adapter.transcribe(AUDIO_BYTES, mime_type="audio/wav", idempotency_key="k")


def test_timeout_and_unavailable_transport_mapping() -> None:
    config = SpeechRecognitionConfig.from_settings(_settings())
    timeout_cases = [
        FakeOpener(error=TimeoutError()),
        FakeOpener(error=urllib.error.URLError(TimeoutError())),
        FakeOpener(response=FakeResponse(body=b"", read_error=TimeoutError())),
    ]
    for opener in timeout_cases:
        adapter = HttpSpeechRecognitionAdapter(config, opener=opener)
        with pytest.raises(SpeechRecognitionTimeout):
            adapter.transcribe(AUDIO_BYTES, mime_type="audio/wav", idempotency_key="k")

    unavailable_cases = [
        FakeOpener(error=urllib.error.URLError("no route")),
        FakeOpener(error=RuntimeError("secret provider failure")),
        FakeOpener(response=FakeResponse(body=b"", read_error=OSError("broken pipe"))),
    ]
    for opener in unavailable_cases:
        adapter = HttpSpeechRecognitionAdapter(config, opener=opener)
        with pytest.raises(SpeechRecognitionProviderUnavailable) as exc_info:
            adapter.transcribe(AUDIO_BYTES, mime_type="audio/wav", idempotency_key="k")
        message = str(exc_info.value)
        assert SECRET_KEY not in message
        assert "secret provider failure" not in message
        assert AUDIO_BYTES.decode() not in message
