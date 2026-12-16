"""Offline audio content validation for C-012 (FEAT-002, NFR-020).

Transport limits and MIME acceptance are checked before a Recording exists. This module decides
whether well-transported upload content is accepted or becomes a `rejected` Recording with
`too_long`, `unsupported_format`, or `no_speech`. It avoids external codecs or live providers:
WAV PCM is measured directly, and compressed containers are checked structurally and for an
all-zero payload.
"""

from __future__ import annotations

import array
import math
import sys
import wave
from dataclasses import dataclass
from io import BytesIO
from typing import Literal

ACCEPTED_MIME_TYPES: tuple[str, ...] = (
    "audio/webm",
    "audio/mp4",
    "audio/mpeg",
    "audio/wav",
)
MAX_AUDIO_BYTES = 26214400  # 25 MB (NFR-020, Recording.sizeBytes maximum)
MAX_DURATION_SECONDS = 600  # 10 minutes (NFR-020, Recording.durationSeconds maximum)

# Audible speech must clear both a peak and an energy floor relative to full scale so that digital
# silence and very low background noise are rejected.
_MIN_PEAK_RATIO = 0.01
_MIN_RMS_RATIO = 0.003

RejectionReason = Literal[
    "microphone_denied",
    "no_speech",
    "too_long",
    "unsupported_format",
    "upload_failed",
]


@dataclass(frozen=True)
class ContentValidationResult:
    """Stored duration and rejection outcome for one uploaded audio payload."""

    duration_seconds: int
    rejection_reason: RejectionReason | None


class _UnsupportedAudioError(ValueError):
    """Raised when declared WAV content cannot be decoded as supported PCM."""


def sniff_audio_format(data: bytes) -> str | None:
    """Identify the audio container from its leading bytes, or return None when unrecognized."""
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if len(data) >= 4 and data[:4] == b"\x1a\x45\xdf\xa3":
        return "audio/webm"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "audio/mp4"
    if len(data) >= 3 and data[:3] == b"ID3":
        return "audio/mpeg"
    if (
        len(data) >= 2
        and data[0] == 0xFF
        and (data[1] & 0xE0) == 0xE0
        and (data[1] & 0x18) != 0x08
        and (data[1] & 0x06) != 0x00
    ):
        return "audio/mpeg"
    return None


def _pcm_peak_and_rms(frames: bytes, sample_width: int) -> tuple[float, float]:
    """Return peak and RMS amplitude ratios in 0.0-1.0 for integer PCM samples."""
    if not frames:
        return 0.0, 0.0
    if sample_width == 1:
        peak_int = 0
        total_square = 0
        for value in frames:
            centered = value - 128
            if centered < 0:
                centered = -centered
            if centered > peak_int:
                peak_int = centered
            total_square += centered * centered
        scale = 128.0
        return (peak_int / scale, math.sqrt(total_square / len(frames)) / scale)
    if sample_width == 2:
        samples = array.array("h")
        samples.frombytes(frames)
        scale = 32768.0
    elif sample_width == 4:
        samples = array.array("i")
        samples.frombytes(frames)
        scale = 2147483648.0
    elif sample_width == 3:
        peak_int = 0
        total_square = 0
        count = 0
        for index in range(0, len(frames) - 2, 3):
            raw = frames[index] | (frames[index + 1] << 8) | (frames[index + 2] << 16)
            if raw & 0x800000:
                raw -= 0x1000000
            magnitude = -raw if raw < 0 else raw
            if magnitude > peak_int:
                peak_int = magnitude
            total_square += raw * raw
            count += 1
        if count == 0:
            return 0.0, 0.0
        scale = 8388608.0
        return (peak_int / scale, math.sqrt(total_square / count) / scale)
    else:
        raise _UnsupportedAudioError("unsupported sample width")

    if sys.byteorder == "big":
        samples.byteswap()
    if len(samples) == 0:
        return 0.0, 0.0
    peak = float(max(abs(sample) for sample in samples))
    rms = math.sqrt(sum(sample * sample for sample in samples) / len(samples))
    return peak / scale, rms / scale


def _validate_wav(data: bytes) -> RejectionReason | None:
    """Return a rejection reason for WAV content or None when it has audible speech."""
    try:
        with wave.open(BytesIO(data), "rb") as reader:
            channels = reader.getnchannels()
            sample_width = reader.getsampwidth()
            frame_rate = reader.getframerate()
            compression = reader.getcomptype()
            frame_count = reader.getnframes()
            frames = reader.readframes(frame_count) if frame_count > 0 else b""
    except (wave.Error, EOFError) as exc:
        raise _UnsupportedAudioError("malformed wav container") from exc
    if (
        channels <= 0
        or frame_rate <= 0
        or compression != "NONE"
        or sample_width not in (1, 2, 3, 4)
    ):
        raise _UnsupportedAudioError("unsupported wav encoding")
    frame_size = channels * sample_width
    usable_length = len(frames) - (len(frames) % frame_size)
    frames = frames[:usable_length]
    if usable_length == 0:
        return "no_speech"
    actual_seconds = (usable_length // frame_size) / frame_rate
    if actual_seconds > MAX_DURATION_SECONDS:
        return "too_long"
    peak_ratio, rms_ratio = _pcm_peak_and_rms(frames, sample_width)
    if peak_ratio < _MIN_PEAK_RATIO or rms_ratio < _MIN_RMS_RATIO:
        return "no_speech"
    return None


def _header_length(data: bytes, mime_type: str) -> int:
    if mime_type == "audio/webm":
        return 4
    if mime_type == "audio/mp4":
        return 8
    if mime_type == "audio/mpeg":
        return 3 if data[:3] == b"ID3" else 2
    return 0


def _validate_compressed(data: bytes, mime_type: str) -> RejectionReason | None:
    """Check a compressed container payload for an obviously silent or empty body."""
    header_length = _header_length(data, mime_type)
    payload = data[header_length:]
    if not payload or not any(payload):
        return "no_speech"
    return None


def validate_audio_content(
    data: bytes,
    *,
    duration_seconds: int,
    mime_type: str,
) -> ContentValidationResult:
    """Validate content after transport checks and return the stored duration and reason."""
    stored_duration = min(duration_seconds, MAX_DURATION_SECONDS)
    if duration_seconds > MAX_DURATION_SECONDS:
        return ContentValidationResult(stored_duration, "too_long")
    sniffed = sniff_audio_format(data)
    if sniffed is None or sniffed != mime_type:
        return ContentValidationResult(stored_duration, "unsupported_format")
    try:
        if mime_type == "audio/wav":
            reason = _validate_wav(data)
        else:
            reason = _validate_compressed(data, mime_type)
    except _UnsupportedAudioError:
        return ContentValidationResult(stored_duration, "unsupported_format")
    if reason == "too_long":
        return ContentValidationResult(MAX_DURATION_SECONDS, reason)
    return ContentValidationResult(stored_duration, reason)
