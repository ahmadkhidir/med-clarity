"""Accepted-format audio conversion before speech recognition (FEAT-003, C-015, NFR-024).

The Muse Ember Responses ASR call accepts wav/mp3 ``input_audio`` parts only, while
uploads also accept webm/mp4 (browser MediaRecorder cannot produce wav). The transcription
job converts those formats to wav here, before it calls the speech-recognition adapter;
conversion stays outside the ``SpeechRecognitionAdapter`` Protocol so the adapter keeps
its fail-closed wav/mp3 guard. Recordings already in wav/mp3 pass through unchanged.

The production converter shells out to the server ``ffmpeg`` binary with audio on stdin
and wav into a private seekable temp file (argv list, no shell, no user-controlled
paths), so ffmpeg finalizes the wav header sizes instead of leaving the placeholder
sizes a pipe requires. ffmpeg's stderr is discarded and never logged: the input, the
temp file, and the converted audio are all patient content. A missing binary, a
timeout, or undecodable bytes raise a fixed safe ``unsupported_format`` error, the
temp file is removed, and no provider call is made.

Tests inject deterministic offline fakes and never call a live provider.
"""

from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

# Uploads are already bounded (25 MB, 10 minutes; NFR-020), so conversion of a whole
# recording to mono 16 kHz PCM16 wav finishes well inside this budget.
_DEFAULT_TIMEOUT_SECONDS = 120.0
_OUTPUT_SAMPLE_RATE = 16000

_NEEDS_CONVERSION_MIME_TYPES = frozenset({"audio/webm", "audio/mp4"})


class AudioConversionError(RuntimeError):
    """Recording bytes cannot be converted to a wav input_audio part (FEAT-003).

    Carries only the fixed safe code shared with the speech-recognition adapter's
    unsupported-format failure; no audio content or ffmpeg output is attached.
    """

    def __init__(self) -> None:
        super().__init__("audio conversion failed: unsupported_format")
        self.code = "unsupported_format"


@dataclass(frozen=True)
class ConvertedAudio:
    """Audio bytes ready for the speech-recognition adapter, with its MIME type."""

    data: bytes
    mime_type: str


class AudioConverter(Protocol):
    """Interface between the transcription job and the format converter."""

    def convert(self, audio: bytes, *, mime_type: str) -> ConvertedAudio:
        """Return wav audio for one recording in a format the ASR call cannot accept."""


def _normalized_mime_type(mime_type: str) -> str:
    """Return the bare MIME type, dropping case and MediaRecorder codec parameters."""
    return mime_type.strip().casefold().split(";", 1)[0].strip()


def prepare_audio_for_speech_recognition(
    audio: bytes,
    *,
    mime_type: str,
    converter: AudioConverter,
) -> ConvertedAudio:
    """Return ASR-ready audio: convert webm/mp4 to wav, pass wav/mp3 through (FEAT-003).

    Unknown formats also pass through so the speech-recognition adapter keeps raising
    its deterministic ``unsupported_format`` guard without a provider call.
    """
    normalized = _normalized_mime_type(mime_type)
    if normalized in _NEEDS_CONVERSION_MIME_TYPES:
        return converter.convert(audio, mime_type=normalized)
    return ConvertedAudio(data=audio, mime_type=normalized)


class FfmpegAudioConverter:
    """Convert webm/mp4 recordings to mono 16 kHz PCM16 wav via the ffmpeg binary.

    Downmixing to mono 16 kHz keeps a ten-minute recording's wav near 19 MB instead of
    the 100 MB+ a native stereo rate would produce, and 16 kHz mono is sufficient for
    speech recognition (FEAT-003, NFR-024). Only the first audio stream is used, so
    recordings carrying a video track convert by audio alone.
    """

    def __init__(
        self,
        *,
        executable: str = "ffmpeg",
        timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("audio conversion timeout must be positive")
        self._executable = executable
        self._timeout_seconds = timeout_seconds

    def convert(self, audio: bytes, *, mime_type: str) -> ConvertedAudio:
        """Decode one recording to wav bytes or raise the fixed safe conversion error."""
        if not audio:
            raise AudioConversionError()
        # A seekable output file (mkstemp: private 0600, unlinked below) lets ffmpeg
        # finalize the RIFF/data sizes; a pipe would leave 0xFFFFFFFF placeholders
        # that strict wav readers misread as a near-infinite frame count.
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as output:
            output_path = Path(output.name)
        try:
            command = [
                self._executable,
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                "pipe:0",
                "-map",
                "0:a:0",
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(_OUTPUT_SAMPLE_RATE),
                "-c:a",
                "pcm_s16le",
                "-f",
                "wav",
                str(output_path),
            ]
            try:
                completed = subprocess.run(
                    command,
                    input=audio,
                    capture_output=True,
                    timeout=self._timeout_seconds,
                    check=False,
                )
                data = output_path.read_bytes() if completed.returncode == 0 else b""
            except (OSError, subprocess.TimeoutExpired):
                raise AudioConversionError() from None
        finally:
            output_path.unlink(missing_ok=True)
        if completed.returncode != 0 or not data:
            raise AudioConversionError()
        return ConvertedAudio(data=data, mime_type="audio/wav")
