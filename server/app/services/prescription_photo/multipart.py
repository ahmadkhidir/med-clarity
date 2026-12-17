"""Multipart/form-data parsing and transport validation for C-025 (FEAT-010, NFR-020).

The server manifest has no multipart parser dependency, so the router validates the multipart
envelope with the Python standard library, mirroring the recording upload. Transport failures
map to 413, 415, or 422 before any MedicineCheck row or object-store write exists. The accepted
image types and the 10 MB ceiling come from C-025 and NFR-020; the sniffed format must match a
declared image type when one is sent.
"""

from __future__ import annotations

from dataclasses import dataclass
from email import policy
from email.message import Message
from email.parser import BytesParser

from starlette.requests import Request

from app.services.prescription_photo.errors import PrescriptionPhotoServiceError

ACCEPTED_IMAGE_TYPES: tuple[str, ...] = ("image/jpeg", "image/png", "image/webp")
MAX_PHOTO_BYTES = 10485760  # 10 MB (C-025, NFR-020)

# Multipart boundaries add a bounded amount beyond the 10 MB file ceiling.
_MAX_MULTIPART_OVERHEAD_BYTES = 64 * 1024
_MAX_REQUEST_BODY_BYTES = MAX_PHOTO_BYTES + _MAX_MULTIPART_OVERHEAD_BYTES
_ALLOWED_FIELDS = frozenset({"photo"})
_UNDECLARED_TYPES = frozenset({"application/octet-stream", "text/plain"})


@dataclass(frozen=True)
class PhotoUploadForm:
    """Validated multipart fields for one C-025 photo request."""

    photo_bytes: bytes
    mime_type: str


def sniff_image_format(data: bytes) -> str | None:
    """Identify the image format from its leading bytes, or None when unrecognized."""
    if len(data) >= 3 and data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _content_type_header(raw: str | None) -> str:
    if not raw:
        raise PrescriptionPhotoServiceError(422)
    header = Message()
    header["content-type"] = raw
    if header.get_content_type().lower() != "multipart/form-data":
        raise PrescriptionPhotoServiceError(422)
    boundary = header.get_param("boundary")
    if not isinstance(boundary, str) or not boundary:
        raise PrescriptionPhotoServiceError(422)
    return raw


async def _read_limited_body(request: Request) -> bytes:
    declared_length = request.headers.get("content-length")
    if declared_length is not None:
        try:
            length = int(declared_length)
        except ValueError:
            raise PrescriptionPhotoServiceError(422) from None
        if length > _MAX_REQUEST_BODY_BYTES:
            raise PrescriptionPhotoServiceError(413)
    body = bytearray()
    async for chunk in request.stream():
        if not chunk:
            continue
        body.extend(chunk)
        if len(body) > _MAX_REQUEST_BODY_BYTES:
            raise PrescriptionPhotoServiceError(413)
    return bytes(body)


def _parse_fields(body: bytes, content_type: str) -> tuple[bytes, str]:
    envelope = (
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1") + body
    )
    try:
        parsed = BytesParser(policy=policy.default).parsebytes(envelope)
    except Exception:
        raise PrescriptionPhotoServiceError(422) from None
    if not parsed.is_multipart():
        raise PrescriptionPhotoServiceError(422)
    fields: dict[str, bytes] = {}
    declared_type = ""
    saw_part = False
    for part in parsed.iter_parts():
        saw_part = True
        if part.get_content_disposition() != "form-data":
            raise PrescriptionPhotoServiceError(422)
        name = part.get_param("name", header="content-disposition")
        if not isinstance(name, str) or name not in _ALLOWED_FIELDS:
            raise PrescriptionPhotoServiceError(422)
        if name in fields:
            raise PrescriptionPhotoServiceError(422)
        payload = part.get_payload(decode=True)
        if payload is None:
            payload = b""
        if not isinstance(payload, bytes):
            raise PrescriptionPhotoServiceError(422)
        if len(payload) > MAX_PHOTO_BYTES:
            raise PrescriptionPhotoServiceError(413)
        declared_type = part.get_content_type().lower()
        fields[name] = payload
    if not saw_part or not _ALLOWED_FIELDS.issubset(fields):
        raise PrescriptionPhotoServiceError(422)
    return fields["photo"], declared_type


async def parse_photo_request(request: Request) -> PhotoUploadForm:
    """Read and validate a C-025 multipart request without echoing rejected values."""
    content_type = request.headers.get("content-type")
    checked_content_type = _content_type_header(content_type)
    body = await _read_limited_body(request)
    if not body:
        raise PrescriptionPhotoServiceError(422)
    photo_bytes, declared_type = _parse_fields(body, checked_content_type)
    if not photo_bytes:
        raise PrescriptionPhotoServiceError(422)
    sniffed_type = sniff_image_format(photo_bytes)
    if sniffed_type is None:
        raise PrescriptionPhotoServiceError(415)
    if declared_type in ACCEPTED_IMAGE_TYPES and declared_type != sniffed_type:
        raise PrescriptionPhotoServiceError(415)
    if declared_type not in ACCEPTED_IMAGE_TYPES and declared_type not in _UNDECLARED_TYPES:
        raise PrescriptionPhotoServiceError(415)
    return PhotoUploadForm(photo_bytes=photo_bytes, mime_type=sniffed_type)
