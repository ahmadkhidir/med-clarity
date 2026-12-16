"""Multipart/form-data parsing and transport validation for C-012 (NFR-020).

The server manifest has no multipart parser dependency, so the router validates the multipart
envelope with the Python standard library. Transport failures map to 413, 415, or 422 before any
Recording row or object-store write exists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from email import policy
from email.message import Message
from email.parser import BytesParser

from starlette.requests import Request

from app.services.recordings.content import ACCEPTED_MIME_TYPES, MAX_AUDIO_BYTES
from app.services.recordings.errors import RecordingServiceError

# Multipart boundaries and small text fields add a bounded amount beyond the 25 MB file ceiling.
_MAX_MULTIPART_OVERHEAD_BYTES = 64 * 1024
_MAX_REQUEST_BODY_BYTES = MAX_AUDIO_BYTES + _MAX_MULTIPART_OVERHEAD_BYTES
_ALLOWED_FIELDS = frozenset({"file", "durationSeconds", "mimeType"})
_DIGITS = re.compile(r"^[0-9]+$")


@dataclass(frozen=True)
class UploadRecordingForm:
    """Validated multipart fields for one C-012 upload request."""

    file_bytes: bytes
    duration_seconds: int
    mime_type: str


def _content_type_header(raw: str | None) -> tuple[str, str]:
    if not raw:
        raise RecordingServiceError(422)
    header = Message()
    header["content-type"] = raw
    media_type = header.get_content_type().lower()
    boundary = header.get_param("boundary")
    if media_type != "multipart/form-data":
        raise RecordingServiceError(422)
    if not isinstance(boundary, str) or not boundary:
        raise RecordingServiceError(422)
    return media_type, boundary


async def _read_limited_body(request: Request) -> bytes:
    declared_length = request.headers.get("content-length")
    if declared_length is not None:
        try:
            length = int(declared_length)
        except ValueError:
            raise RecordingServiceError(422) from None
        if length > _MAX_REQUEST_BODY_BYTES:
            raise RecordingServiceError(413)
    body = bytearray()
    async for chunk in request.stream():
        if not chunk:
            continue
        body.extend(chunk)
        if len(body) > _MAX_REQUEST_BODY_BYTES:
            raise RecordingServiceError(413)
    return bytes(body)


def _decode_text(payload: bytes) -> str:
    try:
        return payload.decode("utf-8").strip()
    except UnicodeDecodeError:
        raise RecordingServiceError(422) from None


def _parse_fields(body: bytes, content_type: str) -> dict[str, bytes]:
    envelope = (
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1")
        + body
    )
    try:
        parsed = BytesParser(policy=policy.default).parsebytes(envelope)
    except Exception:
        raise RecordingServiceError(422) from None
    if not parsed.is_multipart():
        raise RecordingServiceError(422)
    fields: dict[str, bytes] = {}
    saw_part = False
    for part in parsed.iter_parts():
        saw_part = True
        if part.get_content_disposition() != "form-data":
            raise RecordingServiceError(422)
        name = part.get_param("name", header="content-disposition")
        if not isinstance(name, str) or name not in _ALLOWED_FIELDS:
            raise RecordingServiceError(422)
        if name in fields:
            raise RecordingServiceError(422)
        payload = part.get_payload(decode=True)
        if payload is None:
            payload = b""
        if not isinstance(payload, bytes):
            raise RecordingServiceError(422)
        if name == "file" and len(payload) > MAX_AUDIO_BYTES:
            raise RecordingServiceError(413)
        fields[name] = payload
    if not saw_part or not _ALLOWED_FIELDS.issubset(fields):
        raise RecordingServiceError(422)
    return fields


def _parse_duration(raw: bytes) -> int:
    text = _decode_text(raw)
    if not _DIGITS.fullmatch(text):
        raise RecordingServiceError(422)
    significant = text.lstrip("0") or "0"
    # Any multi-thousand-second value is over the ten-minute limit; avoid parsing huge input.
    if len(significant) > 6:
        return 601
    return int(significant)


def _parse_mime_type(raw: bytes) -> str:
    value = _decode_text(raw)
    if value not in ACCEPTED_MIME_TYPES:
        raise RecordingServiceError(415)
    return value


async def parse_upload_request(request: Request) -> UploadRecordingForm:
    """Read and validate a C-012 multipart request without echoing rejected values."""
    content_type = request.headers.get("content-type")
    _media_type, _boundary = _content_type_header(content_type)
    body = await _read_limited_body(request)
    if not body:
        raise RecordingServiceError(422)
    assert content_type is not None
    fields = _parse_fields(body, content_type)
    duration_seconds = _parse_duration(fields["durationSeconds"])
    mime_type = _parse_mime_type(fields["mimeType"])
    return UploadRecordingForm(
        file_bytes=fields["file"],
        duration_seconds=duration_seconds,
        mime_type=mime_type,
    )
