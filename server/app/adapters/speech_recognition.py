"""Pinned speech-recognition provider adapter boundary (FEAT-003, NFR-019, NFR-020, NFR-024).

The adapter owns provider configuration, request encoding, timeouts, and provider-response
mapping. Provider response types, credentials, and error bodies stay inside this module; the
transcription service sees only normalized segment records and fixed safe error classes.

Tests inject deterministic offline fakes and never call a live provider.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, NoReturn, Protocol
from uuid import uuid4

from pydantic import SecretStr

from app.core.config import Settings

_UNPINNED_VALUES = frozenset({"", "latest", "current", "default", "auto", "*"})


class SpeechRecognitionConfigurationError(RuntimeError):
    """Raised when pinned provider, model, endpoint, or credential configuration is missing."""


class SpeechRecognitionError(RuntimeError):
    """Safe provider failure carrying a fixed machine code and no patient content."""

    def __init__(self, code: str) -> None:
        super().__init__(f"speech recognition failed: {code}")
        self.code = code


class SpeechRecognitionTimeout(SpeechRecognitionError):
    """Provider call exceeded the configured timeout."""

    def __init__(self) -> None:
        super().__init__("timeout")


class SpeechRecognitionRateLimit(SpeechRecognitionError):
    """Provider rejected the request with a rate or concurrency limit."""

    def __init__(self) -> None:
        super().__init__("rate_limit")


class SpeechRecognitionRefusal(SpeechRecognitionError):
    """Provider refused or rejected the transcription request."""

    def __init__(self) -> None:
        super().__init__("refusal")


class SpeechRecognitionMalformedOutput(SpeechRecognitionError):
    """Provider returned output that does not match the declared structured shape."""

    def __init__(self) -> None:
        super().__init__("malformed_output")


class SpeechRecognitionProviderUnavailable(SpeechRecognitionError):
    """Provider was unreachable or returned a server-side failure."""

    def __init__(self) -> None:
        super().__init__("provider_unavailable")


class NoUsableSpeech(SpeechRecognitionError):
    """Provider found no usable speech in the recording (FEAT-003 fallback)."""

    def __init__(self) -> None:
        super().__init__("no_speech")


@dataclass(frozen=True)
class RecognizedSegment:
    """One raw provider segment before contract normalization and validation."""

    speaker: str
    start_seconds: float
    end_seconds: float
    text: str
    confidence: float
    overlap: bool = False


@dataclass(frozen=True)
class SpeechRecognitionResult:
    """Structured provider result passed to the transcription service."""

    segments: tuple[RecognizedSegment, ...]


class SpeechRecognitionAdapter(Protocol):
    """Interface between the transcription job and the pinned speech provider."""

    def transcribe(
        self,
        audio: bytes,
        *,
        mime_type: str,
        idempotency_key: str,
    ) -> SpeechRecognitionResult:
        """Transcribe consultation audio with the pinned provider and decoding settings."""


@dataclass(frozen=True)
class SpeechRecognitionConfig:
    """Pinned provider, model, decoding, and transport settings."""

    provider: str
    model_id: str
    model_version: str
    endpoint: str
    api_key: SecretStr
    language: str
    temperature: float
    timeout_seconds: float

    @classmethod
    def from_settings(cls, settings: Settings) -> SpeechRecognitionConfig:
        """Read pinned speech-recognition settings or fail without echoing credentials."""
        provider = _required_pinned(settings.speech_recognition_provider, "provider")
        model_id = _required_pinned(settings.speech_recognition_model_id, "model id")
        model_version = _required_pinned(
            settings.speech_recognition_model_version, "model version"
        )
        endpoint = _required(settings.speech_recognition_endpoint, "endpoint")
        language = _required(settings.speech_recognition_language, "language")
        if settings.speech_recognition_api_key is None:
            raise SpeechRecognitionConfigurationError(
                "speech recognition API key is required"
            )
        api_key = settings.speech_recognition_api_key
        if not api_key.get_secret_value().strip():
            raise SpeechRecognitionConfigurationError(
                "speech recognition API key is required"
            )
        return cls(
            provider=provider,
            model_id=model_id,
            model_version=model_version,
            endpoint=endpoint,
            api_key=api_key,
            language=language,
            temperature=settings.speech_recognition_temperature,
            timeout_seconds=settings.speech_recognition_timeout_seconds,
        )


def _required(value: str | None, label: str) -> str:
    if value is None or not value.strip():
        raise SpeechRecognitionConfigurationError(f"speech recognition {label} is required")
    return value.strip()


def _required_pinned(value: str | None, label: str) -> str:
    resolved = _required(value, label)
    lowered = resolved.casefold()
    if lowered in _UNPINNED_VALUES or lowered.endswith("-latest") or lowered.endswith(":latest"):
        raise SpeechRecognitionConfigurationError(
            f"speech recognition {label} must be a pinned value"
        )
    return resolved


class _MultipartBody:
    """Minimal multipart/form-data encoder for the provider request (stdlib only)."""

    def __init__(self) -> None:
        self.boundary = f"medclarity-asr-{uuid4().hex}"
        self._parts: list[bytes] = []

    def add_field(self, name: str, value: str) -> None:
        self._parts.append(
            (
                f"--{self.boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                f"{value}\r\n"
            ).encode()
        )

    def add_file(self, name: str, filename: str, content_type: str, data: bytes) -> None:
        header = (
            f"--{self.boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode()
        self._parts.append(header + data + b"\r\n")

    def finish(self) -> tuple[bytes, str]:
        self._parts.append(f"--{self.boundary}--\r\n".encode("ascii"))
        return b"".join(self._parts), f"multipart/form-data; boundary={self.boundary}"


Opener = Callable[..., Any]


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SpeechRecognitionMalformedOutput()
    return float(value)


def _string(value: object) -> str:
    if not isinstance(value, str):
        raise SpeechRecognitionMalformedOutput()
    return value


def _field(item: dict[str, object], camel: str, snake: str) -> object:
    if camel in item:
        return item[camel]
    if snake in item:
        return item[snake]
    raise SpeechRecognitionMalformedOutput()


def _parse_provider_payload(raw: bytes) -> SpeechRecognitionResult:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SpeechRecognitionMalformedOutput() from None
    if not isinstance(payload, dict):
        raise SpeechRecognitionMalformedOutput()
    if payload.get("refused") is True or payload.get("status") == "refused":
        raise SpeechRecognitionRefusal()
    if payload.get("no_speech") is True or payload.get("noSpeech") is True:
        raise NoUsableSpeech()
    raw_segments = payload.get("segments")
    if not isinstance(raw_segments, list):
        raise SpeechRecognitionMalformedOutput()

    segments: list[RecognizedSegment] = []
    for item in raw_segments:
        if not isinstance(item, dict):
            raise SpeechRecognitionMalformedOutput()
        speaker = _string(_field(item, "speaker", "speaker"))
        start_seconds = _number(_field(item, "startSeconds", "start_seconds"))
        end_seconds = _number(_field(item, "endSeconds", "end_seconds"))
        text = _string(_field(item, "text", "text"))
        confidence = _number(_field(item, "confidence", "confidence"))
        overlap_raw = item.get("overlap", item.get("overlapping", False))
        if not isinstance(overlap_raw, bool):
            raise SpeechRecognitionMalformedOutput()
        segments.append(
            RecognizedSegment(
                speaker=speaker,
                start_seconds=start_seconds,
                end_seconds=end_seconds,
                text=text,
                confidence=confidence,
                overlap=overlap_raw,
            )
        )
    if not any(segment.text.strip() for segment in segments):
        raise NoUsableSpeech()
    return SpeechRecognitionResult(segments=tuple(segments))


class HttpSpeechRecognitionAdapter:
    """Pinned HTTP provider adapter using only the Python standard library."""

    def __init__(
        self,
        config: SpeechRecognitionConfig,
        *,
        opener: Opener | None = None,
    ) -> None:
        self._config = config
        self._opener: Opener = opener or urllib.request.urlopen

    def _build_request(
        self,
        audio: bytes,
        *,
        mime_type: str,
        idempotency_key: str,
    ) -> urllib.request.Request:
        body = _MultipartBody()
        body.add_field("provider", self._config.provider)
        body.add_field("model_id", self._config.model_id)
        body.add_field("model_version", self._config.model_version)
        body.add_field("language", self._config.language)
        body.add_field("temperature", f"{self._config.temperature:g}")
        body.add_field("idempotency_key", idempotency_key)
        body.add_file("audio", "audio", mime_type, audio)
        encoded, content_type = body.finish()
        return urllib.request.Request(
            self._config.endpoint,
            data=encoded,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._config.api_key.get_secret_value()}",
                "Content-Type": content_type,
                "Accept": "application/json",
            },
        )

    def transcribe(
        self,
        audio: bytes,
        *,
        mime_type: str,
        idempotency_key: str,
    ) -> SpeechRecognitionResult:
        """Send audio to the pinned provider and map provider outcomes deterministically."""
        request = self._build_request(
            audio, mime_type=mime_type, idempotency_key=idempotency_key
        )
        try:
            response = self._opener(request, timeout=self._config.timeout_seconds)
        except urllib.error.HTTPError as exc:
            self._raise_for_status(int(exc.code))
        except TimeoutError:
            raise SpeechRecognitionTimeout() from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise SpeechRecognitionTimeout() from None
            raise SpeechRecognitionProviderUnavailable() from None
        except Exception:
            raise SpeechRecognitionProviderUnavailable() from None

        try:
            status = int(getattr(response, "status", 200))
            raw = bytes(response.read())
        except TimeoutError:
            raise SpeechRecognitionTimeout() from None
        except Exception:
            raise SpeechRecognitionProviderUnavailable() from None
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()

        if status != 200:
            self._raise_for_status(status)
        return _parse_provider_payload(raw)

    @staticmethod
    def _raise_for_status(status: int) -> NoReturn:
        if status in (408, 504):
            raise SpeechRecognitionTimeout()
        if status == 429:
            raise SpeechRecognitionRateLimit()
        if 400 <= status < 500:
            raise SpeechRecognitionRefusal()
        raise SpeechRecognitionProviderUnavailable()


def build_speech_recognition_adapter(settings: Settings) -> SpeechRecognitionAdapter:
    """Build the pinned provider adapter from environment-backed settings."""
    return HttpSpeechRecognitionAdapter(SpeechRecognitionConfig.from_settings(settings))


create_speech_recognition_adapter = build_speech_recognition_adapter
