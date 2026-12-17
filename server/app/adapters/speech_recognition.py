"""Pinned speech-recognition provider adapter boundary (FEAT-003, NFR-019, NFR-020, NFR-024).

Production wire shape: Muse Ember 1.1 through the OpenAI-compatible Responses API (the C-015
client wire shape is unchanged; this module is provider-facing only). Audio is sent as a
base64 input_audio part (wav or mp3) with fixed transcription instructions kept separate
from the audio, and the reply is one JSON object of segments. The Go gateway rejects the
python-urllib default User-Agent (Cloudflare 403/1010) and returns MissingSessionID/400
without the x-opencode-session routing header (verified live 2026-12-17 on the Responses
endpoint), so every request carries an explicit MedClarity User-Agent and session header.
Reasoning output can exhaust small max_output_tokens
budgets, so the sent budget is floored above the configured value.

Provider speaker labels are normalized to clinician/patient here (anything unattributable
becomes unclear) and timestamps/confidence are clamped into the TranscriptSegment bounds
the transcription service validates, because all three are model estimates (FEAT-003, C-015).
Provider response types, credentials, and error bodies stay inside this module; the
transcription service sees only normalized segment records and fixed safe error classes.

Tests inject deterministic offline fakes and never call a live provider.
"""

from __future__ import annotations

import base64
import json
import math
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
_MAX_SEGMENT_SECONDS = 600.0
_AUDIO_FORMATS = {
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
}
_CLINICIAN_LABELS = frozenset(
    {"clinician", "doctor", "nurse", "provider", "health worker", "health_worker", "healthworker"}
)
_PATIENT_LABELS = frozenset({"patient"})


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


class SpeechRecognitionUnsupportedFormat(SpeechRecognitionError):
    """Recording format cannot be sent as a wav/mp3 input_audio part (FEAT-003).

    The Responses API accepts wav/mp3 audio parts only, so a recording in another accepted
    upload format fails here with a fixed safe code instead of being mislabeled or sent
    to the provider. The transcription job converts webm/mp4 to wav before calling (see
    app.adapters.audio_conversion); this guard stays fail-closed for anything else.
    """

    def __init__(self) -> None:
        super().__init__("unsupported_format")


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
    max_output_tokens: int = 16384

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
            max_output_tokens=settings.speech_recognition_max_output_tokens,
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


def _transcription_instructions(language: str) -> str:
    """Return the fixed transcription instructions (FEAT-003), separate from the audio."""
    return (
        "You transcribe a medical consultation recording into speaker-labelled segments. "
        f"Transcribe the speech exactly as heard; the expected language is {language}, and "
        "Nigerian English or English Pidgin may be used. Return one JSON object only: "
        '{"segments": [{"speaker": "clinician" or "patient", "startSeconds": number, '
        '"endSeconds": number, "text": string, "confidence": number between 0 and 1, '
        '"overlap": boolean}]}. '
        "Each segment is one speaker turn. Speaker is the clinician or the patient; set "
        "overlap true when speakers talk over each other. Start and end seconds and "
        "confidence are your estimates. Keep the raw words exactly as heard: never correct, "
        "fill in, or drop words. If there is no usable speech, return "
        '{"segments": []}.'
    )


def _audio_format(mime_type: str) -> str:
    """Map an accepted recording MIME type to a Responses input_audio format."""
    audio_format = _AUDIO_FORMATS.get(mime_type.strip().casefold())
    if audio_format is None:
        raise SpeechRecognitionUnsupportedFormat()
    return audio_format


def _normalize_speaker(raw_speaker: str) -> str:
    """Normalize a provider speaker label to clinician/patient/unclear (FEAT-003)."""
    label = raw_speaker.strip().casefold()
    if label in _CLINICIAN_LABELS:
        return "clinician"
    if label in _PATIENT_LABELS:
        return "patient"
    return "unclear"


Opener = Callable[..., Any]


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SpeechRecognitionMalformedOutput()
    number = float(value)
    if not math.isfinite(number):
        raise SpeechRecognitionMalformedOutput()
    return number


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


def _clamp(value: float, lowest: float, highest: float) -> float:
    return min(max(value, lowest), highest)


def _structured_object(payload: dict[str, object]) -> dict[str, object]:
    """Unwrap a Responses payload to the structured segments object or a safe error."""
    if payload.get("refused") is True or payload.get("status") == "refused":
        raise SpeechRecognitionRefusal()
    if payload.get("status") == "incomplete":
        raise SpeechRecognitionMalformedOutput()
    if payload.get("status") == "failed" or isinstance(payload.get("error"), dict):
        raise SpeechRecognitionProviderUnavailable()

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
                        raise SpeechRecognitionRefusal()
                    if part.get("type") == "output_text":
                        text = part.get("text")
                        if not isinstance(text, str):
                            raise SpeechRecognitionMalformedOutput()
                        try:
                            parsed: object = json.loads(text)
                        except json.JSONDecodeError:
                            raise SpeechRecognitionMalformedOutput() from None
                        if not isinstance(parsed, dict):
                            raise SpeechRecognitionMalformedOutput()
                        return {str(key): value for key, value in parsed.items()}
            raise SpeechRecognitionMalformedOutput()
        if isinstance(output, str):
            try:
                parsed_output: object = json.loads(output)
            except json.JSONDecodeError:
                raise SpeechRecognitionMalformedOutput() from None
            if not isinstance(parsed_output, dict):
                raise SpeechRecognitionMalformedOutput()
            return {str(key): value for key, value in parsed_output.items()}
        if isinstance(output, dict):
            return {str(key): value for key, value in output.items()}
        raise SpeechRecognitionMalformedOutput()

    if "content" in payload:
        content_value = payload["content"]
        if isinstance(content_value, str):
            try:
                parsed_content: object = json.loads(content_value)
            except json.JSONDecodeError:
                raise SpeechRecognitionMalformedOutput() from None
            if not isinstance(parsed_content, dict):
                raise SpeechRecognitionMalformedOutput()
            return {str(key): value for key, value in parsed_content.items()}
        if isinstance(content_value, dict):
            return {str(key): value for key, value in content_value.items()}
        raise SpeechRecognitionMalformedOutput()

    if "segments" in payload or payload.get("no_speech") is True or payload.get("noSpeech") is True:
        return {str(key): value for key, value in payload.items()}
    raise SpeechRecognitionMalformedOutput()


def _parse_provider_payload(raw: bytes) -> SpeechRecognitionResult:
    try:
        payload: object = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SpeechRecognitionMalformedOutput() from None
    if not isinstance(payload, dict):
        raise SpeechRecognitionMalformedOutput()
    structured = _structured_object({str(key): value for key, value in payload.items()})
    if structured.get("no_speech") is True or structured.get("noSpeech") is True:
        raise NoUsableSpeech()
    raw_segments = structured.get("segments")
    if not isinstance(raw_segments, list):
        raise SpeechRecognitionMalformedOutput()

    segments: list[RecognizedSegment] = []
    for item in raw_segments:
        if not isinstance(item, dict):
            raise SpeechRecognitionMalformedOutput()
        entry = {str(key): value for key, value in item.items()}
        start_seconds = _clamp(
            _number(_field(entry, "startSeconds", "start_seconds")), 0.0, _MAX_SEGMENT_SECONDS
        )
        end_seconds = _clamp(
            _number(_field(entry, "endSeconds", "end_seconds")), 0.0, _MAX_SEGMENT_SECONDS
        )
        if end_seconds < start_seconds:
            end_seconds = start_seconds
        confidence = _clamp(_number(_field(entry, "confidence", "confidence")), 0.0, 1.0)
        overlap_raw = entry.get("overlap", entry.get("overlapping", False))
        if not isinstance(overlap_raw, bool):
            raise SpeechRecognitionMalformedOutput()
        segments.append(
            RecognizedSegment(
                speaker=_normalize_speaker(_string(_field(entry, "speaker", "speaker"))),
                start_seconds=start_seconds,
                end_seconds=end_seconds,
                text=_string(_field(entry, "text", "text")),
                confidence=confidence,
                overlap=overlap_raw,
            )
        )
    if not any(segment.text.strip() for segment in segments):
        raise NoUsableSpeech()
    return SpeechRecognitionResult(segments=tuple(segments))


class HttpSpeechRecognitionAdapter:
    """Pinned Muse Responses adapter using only the Python standard library."""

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
        body = {
            "model": self._config.model_id,
            "instructions": _transcription_instructions(self._config.language),
            "input": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_audio",
                            "input_audio": {
                                "data": base64.b64encode(audio).decode("ascii"),
                                "format": _audio_format(mime_type),
                            },
                        }
                    ],
                }
            ],
            "temperature": self._config.temperature,
            "max_output_tokens": max(self._config.max_output_tokens, _MIN_MAX_OUTPUT_TOKENS),
            "text": {"format": {"type": "json_object"}},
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
                "Idempotency-Key": idempotency_key,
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
