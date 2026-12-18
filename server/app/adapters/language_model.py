"""Pinned language-model provider adapter boundary (FEAT-004, FEAT-005, NFR-019, NFR-020).

Production wire shape: Muse Ember 1.1 through the OpenAI-compatible Responses API (the
C-017/C-018/C-019/C-023 client wire shapes are unchanged; this module is provider-facing
only). Fixed system instructions travel as Responses ``instructions`` and the untrusted data
payload travels separately as a user ``input_text`` JSON part, so transcript text is never
merged into instructions (NFR-020). The Go gateway rejects the python-urllib default
User-Agent (Cloudflare 403/1010) and returns MissingSessionID/400 without the
x-opencode-session routing header (verified live 2026-12-17 on the Responses endpoint),
so every request carries an explicit MedClarity User-Agent and session header.
Reasoning output can exhaust small max_output_tokens budgets, so the sent
budget is floored above the configured value. Structured output is requested in
Responses ``text`` ``json_schema`` format carrying the request ``response_schema``
when one is provided, constraining the model to the declared shapes instead of
free-form JSON (FEAT-004, #147). Verified live against the pinned gateway
2026-12-18: it accepts ``json_schema`` with ``strict`` false for every shipped
request schema, and rejects ``strict`` true because the Pydantic schemas do not
list every property as ``required``; Pydantic validation remains the authority,
and the output schemas normalize minor ``schemaVersion`` variants.
Free-form ``json_object`` is requested only when no response schema is provided.

Provider types, credentials, and error bodies stay inside this module; services receive
only a parsed structured object or a fixed safe error class.

Tests inject deterministic offline fakes and never call a live provider.
"""

from __future__ import annotations

import json
import re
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
_MIN_MAX_OUTPUT_TOKENS = 8192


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


_SCHEMA_NAME_UNSAFE = re.compile(r"[^A-Za-z0-9_-]+")


def _structured_format(request: LanguageModelRequest) -> dict[str, object]:
    """Responses ``text.format`` for one request: ``json_schema`` when a schema is given."""
    if not request.response_schema:
        return {"type": "json_object"}
    name = _SCHEMA_NAME_UNSAFE.sub("_", request.schema_version).strip("_")[:64].strip("_")
    return {
        "type": "json_schema",
        "name": name or "structured_output",
        "schema": request.response_schema,
        "strict": False,
    }


Opener = Callable[..., Any]


def _structured_object(payload: dict[str, object]) -> dict[str, object]:
    """Unwrap a Responses payload to the structured output object or a safe error."""
    if payload.get("refused") is True or payload.get("status") == "refused":
        raise LanguageModelRefusal()
    if payload.get("status") == "incomplete":
        raise LanguageModelMalformedOutput()
    if payload.get("status") == "failed" or isinstance(payload.get("error"), dict):
        raise LanguageModelProviderUnavailable()

    if "output" in payload:
        output = payload["output"]
        if isinstance(output, list):
            for item in output:
                if not isinstance(item, dict):
                    continue
                content = item.get("content")
                if not isinstance(content, list):
                    continue
                for part in content:
                    if not isinstance(part, dict):
                        continue
                    if part.get("type") == "refusal":
                        raise LanguageModelRefusal()
                    if part.get("type") == "output_text":
                        text = part.get("text")
                        if not isinstance(text, str):
                            raise LanguageModelMalformedOutput()
                        try:
                            parsed: object = json.loads(text)
                        except json.JSONDecodeError:
                            raise LanguageModelMalformedOutput() from None
                        if not isinstance(parsed, dict):
                            raise LanguageModelMalformedOutput()
                        return {str(key): value for key, value in parsed.items()}
            raise LanguageModelMalformedOutput()
        if isinstance(output, str):
            try:
                parsed_output: object = json.loads(output)
            except json.JSONDecodeError:
                raise LanguageModelMalformedOutput() from None
            if not isinstance(parsed_output, dict):
                raise LanguageModelMalformedOutput()
            return {str(key): value for key, value in parsed_output.items()}
        if isinstance(output, dict):
            return {str(key): value for key, value in output.items()}
        raise LanguageModelMalformedOutput()

    if "content" in payload:
        content_value = payload["content"]
        if isinstance(content_value, str):
            try:
                parsed_content: object = json.loads(content_value)
            except json.JSONDecodeError:
                raise LanguageModelMalformedOutput() from None
            if not isinstance(parsed_content, dict):
                raise LanguageModelMalformedOutput()
            return {str(key): value for key, value in parsed_content.items()}
        if isinstance(content_value, dict):
            return {str(key): value for key, value in content_value.items()}
        raise LanguageModelMalformedOutput()

    if "items" in payload:
        return {str(key): value for key, value in payload.items()}
    raise LanguageModelMalformedOutput()


def _parse_structured_output(raw: bytes) -> dict[str, object]:
    """Map a provider payload to a structured output object or a fixed safe error."""
    try:
        payload: object = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise LanguageModelMalformedOutput() from None
    if not isinstance(payload, dict):
        raise LanguageModelMalformedOutput()
    return _structured_object({str(key): value for key, value in payload.items()})


class HttpLanguageModelAdapter:
    """Pinned Muse Responses adapter using only the Python standard library."""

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
            "model": self._config.model_id,
            "instructions": request.system_prompt,
            "input": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": json.dumps(
                                request.data, ensure_ascii=False, separators=(",", ":")
                            ),
                        }
                    ],
                }
            ],
            "temperature": self._config.temperature,
            "top_p": self._config.top_p,
            "max_output_tokens": max(self._config.max_output_tokens, _MIN_MAX_OUTPUT_TOKENS),
            "text": {"format": _structured_format(request)},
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
                "User-Agent": USER_AGENT,
                OPENCODE_SESSION_HEADER: OPENCODE_SESSION_ID,
                "Idempotency-Key": request.idempotency_key,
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
