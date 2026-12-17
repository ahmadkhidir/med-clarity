"""Pinned speech-synthesis provider adapter boundary (FEAT-008, NFR-006, NFR-019, NFR-029).

The adapter owns provider configuration, request encoding, timeouts, and provider-response
mapping. Provider response types, credentials, and error bodies stay inside this module; the
speech-synthesis service sees only MP3 bytes, an optional provider-reported duration, and fixed
safe error classes. Explanation text is sent only to the pinned provider and never logged here.

Tests inject deterministic offline fakes and never call a live provider.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, NoReturn, Protocol

from pydantic import SecretStr

from app.core.config import Settings

_UNPINNED_VALUES = frozenset({"", "latest", "current", "default", "auto", "*"})
USER_AGENT = "MedClarity-Server/1.0"
OPENCODE_SESSION_HEADER = "x-opencode-session"
OPENCODE_SESSION_ID = "medclarity-server"


class SpeechSynthesisConfigurationError(RuntimeError):
    """Raised when pinned provider, model, endpoint, or credential configuration is missing."""


class SpeechSynthesisError(RuntimeError):
    """Safe provider failure carrying a fixed machine code and no explanation content."""

    def __init__(self, code: str) -> None:
        super().__init__(f"speech synthesis failed: {code}")
        self.code = code


class SpeechSynthesisTimeout(SpeechSynthesisError):
    """Provider call exceeded the configured timeout."""

    def __init__(self) -> None:
        super().__init__("timeout")


class SpeechSynthesisRateLimit(SpeechSynthesisError):
    """Provider rejected the request with a rate or concurrency limit."""

    def __init__(self) -> None:
        super().__init__("rate_limit")


class SpeechSynthesisRefusal(SpeechSynthesisError):
    """Provider refused or rejected the synthesis request."""

    def __init__(self) -> None:
        super().__init__("refusal")


class SpeechSynthesisMalformedOutput(SpeechSynthesisError):
    """Provider returned no usable audio bytes."""

    def __init__(self) -> None:
        super().__init__("malformed_output")


class SpeechSynthesisProviderUnavailable(SpeechSynthesisError):
    """Provider was unreachable or returned a server-side failure."""

    def __init__(self) -> None:
        super().__init__("provider_unavailable")


@dataclass(frozen=True)
class SpeechSynthesisResult:
    """Synthesized audio passed to the speech-synthesis service."""

    audio: bytes
    duration_seconds: float | None = None


class SpeechSynthesisAdapter(Protocol):
    """Interface between the speech-synthesis service and the pinned synthesis provider."""

    def synthesize(
        self,
        text: str,
        *,
        language: str,
        idempotency_key: str,
    ) -> SpeechSynthesisResult:
        """Return spoken audio for one whole part of an explanation text."""


@dataclass(frozen=True)
class SpeechSynthesisConfig:
    """Pinned provider, model, endpoint, and transport settings."""

    provider: str
    model_id: str
    endpoint: str
    api_key: SecretStr
    timeout_seconds: float

    @classmethod
    def from_settings(cls, settings: Settings) -> SpeechSynthesisConfig:
        """Read pinned speech-synthesis settings or fail without echoing credentials."""
        provider = _required_pinned(settings.speech_synthesis_provider, "provider")
        model_id = _required_pinned(settings.speech_synthesis_model_id, "model id")
        endpoint = _required(
            getattr(settings, "speech_synthesis_endpoint", None), "endpoint"
        )
        if settings.speech_synthesis_api_key is None:
            raise SpeechSynthesisConfigurationError(
                "speech synthesis API key is required"
            )
        api_key = settings.speech_synthesis_api_key
        if not api_key.get_secret_value().strip():
            raise SpeechSynthesisConfigurationError(
                "speech synthesis API key is required"
            )
        return cls(
            provider=provider,
            model_id=model_id,
            endpoint=endpoint,
            api_key=api_key,
            timeout_seconds=float(
                getattr(settings, "speech_synthesis_timeout_seconds", 30.0)
            ),
        )


def _required(value: str | None, label: str) -> str:
    if value is None or not value.strip():
        raise SpeechSynthesisConfigurationError(f"speech synthesis {label} is required")
    return value.strip()


def _required_pinned(value: str | None, label: str) -> str:
    resolved = _required(value, label)
    lowered = resolved.casefold()
    if lowered in _UNPINNED_VALUES or lowered.endswith("-latest") or lowered.endswith(":latest"):
        raise SpeechSynthesisConfigurationError(
            f"speech synthesis {label} must be a pinned value"
        )
    return resolved


Opener = Callable[..., Any]


def _duration_from_response(response: object) -> float | None:
    """Read the optional provider-reported part duration header, if present and valid."""
    headers = getattr(response, "headers", None)
    if headers is None:
        return None
    get = getattr(headers, "get", None)
    if not callable(get):
        return None
    raw = get("X-Duration-Seconds")
    if raw is None:
        raw = get("X-Audio-Duration-Seconds")
    if raw is None:
        return None
    try:
        duration = float(raw)
    except (TypeError, ValueError):
        return None
    return duration if duration > 0 else None


class HttpSpeechSynthesisAdapter:
    """Pinned HTTP provider adapter using only the Python standard library.

    The provider contract is intentionally small: a JSON request carrying the pinned provider
    and model identifiers, the requested language, one part of explanation text, and the
    idempotency key; a binary ``audio/mpeg`` body on success, with an optional
    ``X-Duration-Seconds`` response header.
    """

    def __init__(
        self,
        config: SpeechSynthesisConfig,
        *,
        opener: Opener | None = None,
    ) -> None:
        self._config = config
        self._opener: Opener = opener or urllib.request.urlopen

    def _build_request(
        self,
        text: str,
        *,
        language: str,
        idempotency_key: str,
    ) -> urllib.request.Request:
        body = {
            "provider": self._config.provider,
            "model_id": self._config.model_id,
            "language": language,
            "text": text,
            "idempotency_key": idempotency_key,
        }
        encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return urllib.request.Request(
            self._config.endpoint,
            data=encoded,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._config.api_key.get_secret_value()}",
                "Content-Type": "application/json",
                "Accept": "audio/mpeg",
                "User-Agent": USER_AGENT,
                OPENCODE_SESSION_HEADER: OPENCODE_SESSION_ID,
            },
        )

    def synthesize(
        self,
        text: str,
        *,
        language: str,
        idempotency_key: str,
    ) -> SpeechSynthesisResult:
        """Send one text part to the pinned provider and map provider outcomes deterministically."""
        request = self._build_request(
            text, language=language, idempotency_key=idempotency_key
        )
        try:
            response = self._opener(request, timeout=self._config.timeout_seconds)
        except urllib.error.HTTPError as exc:
            self._raise_for_status(int(exc.code))
        except TimeoutError:
            raise SpeechSynthesisTimeout() from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise SpeechSynthesisTimeout() from None
            raise SpeechSynthesisProviderUnavailable() from None
        except Exception:
            raise SpeechSynthesisProviderUnavailable() from None

        try:
            status = int(getattr(response, "status", 200))
            duration_seconds = _duration_from_response(response)
            raw = bytes(response.read())
        except TimeoutError:
            raise SpeechSynthesisTimeout() from None
        except Exception:
            raise SpeechSynthesisProviderUnavailable() from None
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()

        if status != 200:
            self._raise_for_status(status)
        if not raw:
            raise SpeechSynthesisMalformedOutput()
        return SpeechSynthesisResult(audio=raw, duration_seconds=duration_seconds)

    @staticmethod
    def _raise_for_status(status: int) -> NoReturn:
        if status in (408, 504):
            raise SpeechSynthesisTimeout()
        if status == 429:
            raise SpeechSynthesisRateLimit()
        if 400 <= status < 500:
            raise SpeechSynthesisRefusal()
        raise SpeechSynthesisProviderUnavailable()


def build_speech_synthesis_adapter(settings: Settings) -> SpeechSynthesisAdapter:
    """Build the pinned provider adapter from environment-backed settings."""
    return HttpSpeechSynthesisAdapter(SpeechSynthesisConfig.from_settings(settings))


create_speech_synthesis_adapter = build_speech_synthesis_adapter