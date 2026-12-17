"""Audio conversion before speech recognition tests (FEAT-003, C-015, NFR-024).

Offline fakes cover the routing; the real-ffmpeg cases generate one-second tones with
the same binary and skip when ffmpeg is not on PATH (the server image installs it).
"""

from __future__ import annotations

import shutil
import subprocess
import wave
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

import pytest

from app.adapters.audio_conversion import (
    AudioConversionError,
    ConvertedAudio,
    FfmpegAudioConverter,
    prepare_audio_for_speech_recognition,
)

SECRET_AUDIO = b"PATIENT_AUDIO_SECRET_MARKER_BYTES"
CONVERTED = b"converted-wav-bytes"
FFMPEG = shutil.which("ffmpeg")
requires_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg is not on PATH")


@dataclass
class FakeConverter:
    """Deterministic converter double recording every call."""

    calls: list[tuple[bytes, str]] = field(default_factory=list)

    def convert(self, audio: bytes, *, mime_type: str) -> ConvertedAudio:
        self.calls.append((audio, mime_type))
        return ConvertedAudio(data=CONVERTED, mime_type="audio/wav")


@pytest.mark.parametrize(
    "mime_type", ["audio/wav", "audio/x-wav", "audio/mpeg", "audio/mp3"]
)
def test_wav_and_mp3_pass_through_without_conversion(mime_type: str) -> None:
    converter = FakeConverter()

    prepared = prepare_audio_for_speech_recognition(
        SECRET_AUDIO, mime_type=mime_type, converter=converter
    )

    assert prepared == ConvertedAudio(data=SECRET_AUDIO, mime_type=mime_type)
    assert converter.calls == []


@pytest.mark.parametrize(
    "mime_type", ["audio/webm", "audio/mp4", "audio/webm;codecs=opus", "Audio/WebM"]
)
def test_webm_and_mp4_are_converted_to_wav_before_the_adapter_call(
    mime_type: str,
) -> None:
    converter = FakeConverter()

    prepared = prepare_audio_for_speech_recognition(
        SECRET_AUDIO, mime_type=mime_type, converter=converter
    )

    assert prepared == ConvertedAudio(data=CONVERTED, mime_type="audio/wav")
    assert converter.calls == [(SECRET_AUDIO, mime_type.split(";")[0].casefold())]


def test_missing_ffmpeg_binary_fails_with_fixed_safe_code() -> None:
    converter = FfmpegAudioConverter(executable="/nonexistent/medclarity-ffmpeg")

    with pytest.raises(AudioConversionError) as exc_info:
        converter.convert(SECRET_AUDIO, mime_type="audio/webm")

    assert exc_info.value.code == "unsupported_format"
    assert SECRET_AUDIO.decode() not in str(exc_info.value)


def test_empty_audio_fails_conversion_without_invoking_ffmpeg() -> None:
    converter = FfmpegAudioConverter(executable="/nonexistent/medclarity-ffmpeg")

    with pytest.raises(AudioConversionError) as exc_info:
        converter.convert(b"", mime_type="audio/webm")

    assert exc_info.value.code == "unsupported_format"


def _tone_file(path: Path, *, codec: str) -> bytes:
    """Generate a one-second sine tone in the requested container with ffmpeg itself."""
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=1",
            "-ac",
            "2",
            "-c:a",
            codec,
            # The native opus encoder is experimental; -strict -2 enables it so the
            # webm fixture really is an opus recording like MediaRecorder produces.
            "-strict",
            "-2",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    return path.read_bytes()


@requires_ffmpeg
@pytest.mark.parametrize(
    ("suffix", "codec"), [(".webm", "opus"), (".mp4", "aac")]
)
def test_ffmpeg_converts_webm_and_mp4_tones_to_mono_16khz_wav(
    tmp_path: Path, suffix: str, codec: str
) -> None:
    audio = _tone_file(tmp_path / f"tone{suffix}", codec=codec)

    prepared = FfmpegAudioConverter().convert(audio, mime_type=f"audio/{suffix[1:]}")

    assert prepared.mime_type == "audio/wav"
    with wave.open(BytesIO(prepared.data), "rb") as reader:
        assert reader.getnchannels() == 1
        assert reader.getframerate() == 16000
        assert reader.getsampwidth() == 2
        # A finalized wav header reports ~1s of 16 kHz frames, not a pipe placeholder.
        assert 8000 < reader.getnframes() < 32000


@requires_ffmpeg
def test_ffmpeg_rejects_undecodable_bytes_with_fixed_safe_code() -> None:
    with pytest.raises(AudioConversionError) as exc_info:
        FfmpegAudioConverter().convert(SECRET_AUDIO, mime_type="audio/webm")

    assert exc_info.value.code == "unsupported_format"
    assert SECRET_AUDIO.decode() not in str(exc_info.value)
