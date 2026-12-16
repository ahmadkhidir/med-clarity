"""Pinned language-model provider adapter boundary (FEAT-004, FEAT-005, NFR-019, NFR-020).

The adapter owns provider configuration, request encoding, timeouts, and provider-response
mapping. Provider types, credentials, and error bodies stay inside this module; services pass
fixed system instructions separately from untrusted transcript data and receive only a parsed
structured object.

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


class LanguageModelConfigurationError(RuntimeError):
    """Raised when pinned provider, model, version, endpoint, or credential is missing."""


class LanguageModelError(RuntimeError):
    """Safe provider failure carrying a fixed machine code and no patient content."""

    def __init__(self, code: str) -> None:
        super().__init__(f"language model failed: {code}")
        self.code = code


class LanguageModelTimeout(LanguageModelError):
    """Provider call exceeded the configured timeout."""

    def __init__(self) -> None:
        super().__init__("timeout")


class LanguageModelRateLimit(LanguageModelError):
    """Provider rejected the request with a rate or concurrency limit."""

    def __init__(self) -> None:
        super().__init__("rate_limit")


class LanguageModelRefusal(LanguageModelError):
    """Provider refused or rejected the request."""

    def __init__(self) -> None:
        super().__init__("refusal")


class LanguageModelMalformedOutput(LanguageModelError):
    """Provider returned output that is not the declared JSON object shape."""

    def __init__(self) -> None:
        super().__init__("malformed_output")


class LanguageModelProviderUnavailable(LanguageModelError):
    """Provider was unreachable or returned a server-side failure."""

    def __init__(self) -> None:
        super().__init__("provider_unavailable")


@dataclass(frozen=True)
class LanguageModelConfig:
    """Pinned provider, model, decoding, and transport settings."""

    provider: str
    model_id: str
    model_version: str
    endpoint: str
    api_key: SecretStr
    temperature: float
    top_p: float
    max_output_tokens: int
    timeout_seconds: float

    @classmethod
    def from_settings(cls, settings: Settings) -> LanguageModelConfig:
        """Read pinned language-model settings or fail without echoing credentials."""
        provider = _required_pinned(settings.language_model_provider, "provider")
        model_id = _required_pinned(settings.language_model_id, "model id")
        model_version = _required_pinned(
            settings.language_model_version, "model version"
        )
        endpoint = _required(settings.language_model_endpoint, "endpoint")
        if settings.language_model_api_key is None:
            raise LanguageModelConfigurationError("language model API key is required")
        api_key = settings.language_model_api_key
        if not api_key.get_secret_value().strip():
            raise LanguageModelConfigurationError("language model API key is required")
        return cls(
            provider=provider,
            model_id=model_id,
            model_version=model_version,
            endpoint=endpoint,
            api_key=api_key,
            temperature=settings.language_model_temperature,
            top_p=settings.language_model_top_p,
            max_output_tokens=settings.language_model_max_output_tokens,
            timeout_seconds=settings.language_model_timeout_seconds,
        )


@dataclass(frozen=True)
class LanguageModelRequest:
    """One structured generation request with instructions separate from untrusted data."""

    system_prompt: str
    prompt_version: str
    schema_version: str
    response_schema: dict[str, object]
    data: dict[str, object]
    idempotency_key: str


class LanguageModelAdapter(Protocol):
    """Interface between model-backed services and the pinned language provider."""

    def generate(self, request: LanguageModelRequest) -> dict[str, object]:
        """Return one parsed JSON object from the pinned provider."""


def _required(value: str | None, label: str) -> str:
    if value is None or not value.strip():
        raise LanguageModelConfigurationError(f"language model {label} is required")
    return value.strip()


def _required_pinned(value: str | None, label: str) -> str:
    resolved = _required(value, label)
    lowered = resolved.casefold()
    if lowered in _UNPINNED_VALUES or lowered.endswith("-latest") or lowered.endswith(":latest"):
        raise LanguageModelConfigurationError(
            f"language model {label} must be a pinned value"
        )
    return resolved


Opener = Callable[..., Any]


def _parse_structured_output(raw: bytes) -> dict[str, object]:
    """Map a provider payload to a structured output object or a fixed safe error."""
    try:
        payload: object = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise LanguageModelMalformedOutput() from None
    if not isinstance(payload, dict):
        raise LanguageModelMalformedOutput()
    if payload.get("refused") is True or payload.get("status") == "refused":
        raise LanguageModelRefusal()

    output: object
    if "output" in payload:
        output = payload["output"]
    elif "content" in payload:
        output = payload["content"]
    elif "items" in payload:
        return {str(key): value for key, value in payload.items()}
    else:
        raise LanguageModelMalformedOutput()

    if isinstance(output, str):
        try:
            output = json.loads(output)
        except json.JSONDecodeError:
            raise LanguageModelMalformedOutput() from None
    if not isinstance(output, dict):
        raise LanguageModelMalformedOutput()
    return {str(key): value for key, value in output.items()}


class HttpLanguageModelAdapter:
    """Pinned HTTP JSON provider adapter using only the Python standard library."""

    def __init__(
        self,
        config: LanguageModelConfig,
        *,
        opener: Opener | None = None,
    ) -> None:
        self._config = config
        self._opener: Opener = opener or urllib.request.urlopen

    def _build_request(self, request: LanguageModelRequest) -> urllib.request.Request:
        body = {
            "provider": self._config.provider,
            "model_id": self._config.model_id,
            "model_version": self._config.model_version,
            "temperature": self._config.temperature,
            "top_p": self._config.top_p,
            "max_output_tokens": self._config.max_output_tokens,
            "prompt_version": request.prompt_version,
            "schema_version": request.schema_version,
            "response_schema": request.response_schema,
            "system_prompt": request.system_prompt,
            "data": request.data,
            "idempotency_key": request.idempotency_key,
        }
        encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return urllib.request.Request(
            self._config.endpoint,
            data=encoded,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._config.api_key.get_secret_value()}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )

    def generate(self, request: LanguageModelRequest) -> dict[str, object]:
        """Send the pinned structured request and map provider outcomes deterministically."""
        http_request = self._build_request(request)
        try:
            response = self._opener(http_request, timeout=self._config.timeout_seconds)
        except urllib.error.HTTPError as exc:
            self._raise_for_status(int(exc.code))
        except TimeoutError:
            raise LanguageModelTimeout() from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise LanguageModelTimeout() from None
            raise LanguageModelProviderUnavailable() from None
        except Exception:
            raise LanguageModelProviderUnavailable() from None

        try:
            status = int(getattr(response, "status", 200))
            raw = bytes(response.read())
        except TimeoutError:
            raise LanguageModelTimeout() from None
        except Exception:
            raise LanguageModelProviderUnavailable() from None
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()

        if status != 200:
            self._raise_for_status(status)
        return _parse_structured_output(raw)

    @staticmethod
    def _raise_for_status(status: int) -> NoReturn:
        if status in (408, 504):
            raise LanguageModelTimeout()
        if status == 429:
            raise LanguageModelRateLimit()
        if 400 <= status < 500:
            raise LanguageModelRefusal()
        raise LanguageModelProviderUnavailable()


def build_language_model_adapter(settings: Settings) -> LanguageModelAdapter:
    """Build the pinned provider adapter from environment-backed settings."""
    return HttpLanguageModelAdapter(LanguageModelConfig.from_settings(settings))


create_language_model_adapter = build_language_model_adapter
