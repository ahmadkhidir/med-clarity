"""Signed consultation-link tokens and browser session-key validation.

C-004 issues one transport-only signed link token and stores only its SHA-256 hash in
`AccessLink.tokenHash`. NFR-015 requires the token to be bound to the browser session key that
created the consultation. Because `Consultation` and `AccessLink` have no session-key column,
the token payload carries an HMAC of the session key and is derived deterministically from the
consultation fields, so the server can verify session-key ownership by recomputing the hash.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import SecretStr

from app.core.config import Settings

TOKEN_VERSION = "v1"
MAX_SESSION_KEY_LENGTH = 128
MAX_ACCESS_TOKEN_LENGTH = 2048


class InvalidSessionKeyError(ValueError):
    """Raised when `X-Session-Key` is absent, empty, oversized, or malformed."""


class InvalidAccessTokenError(ValueError):
    """Raised when a bearer consultation token is malformed or fails signature checks."""


class AuthConfigurationError(RuntimeError):
    """Raised when signing or pepper secrets are absent; never includes secret values."""


@dataclass(frozen=True)
class AccessTokenClaims:
    """Verified fields from a signed consultation link token."""

    consultation_id: str
    session_binding: str
    issued_at: datetime
    expires_at: datetime


def validate_session_key(candidate: str | None) -> str:
    """Validate an opaque browser session key from `X-Session-Key` (NFR-015)."""
    if candidate is None:
        raise InvalidSessionKeyError("session key header is required")
    if not 1 <= len(candidate) <= MAX_SESSION_KEY_LENGTH:
        raise InvalidSessionKeyError("session key length is out of bounds")
    if any(not character.isprintable() or character.isspace() for character in candidate):
        raise InvalidSessionKeyError("session key contains invalid characters")
    return candidate


def _required_secret(secret: SecretStr | None, field_name: str) -> bytes:
    if secret is None:
        raise AuthConfigurationError(f"{field_name} is required")
    raw = secret.get_secret_value()
    if not raw:
        raise AuthConfigurationError(f"{field_name} is required")
    return raw.encode("utf-8")


def _canonical_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("datetime must be timezone-aware")
    return value.astimezone(UTC).replace(tzinfo=None).isoformat(timespec="microseconds")


def _parse_canonical_datetime(value: object) -> datetime:
    if not isinstance(value, str):
        raise InvalidAccessTokenError("invalid token timestamp")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise InvalidAccessTokenError("invalid token timestamp") from exc
    return parsed.replace(tzinfo=UTC)


def session_binding_for(session_key: str, settings: Settings) -> str:
    """Return the keyed pseudonymous session binding stored inside a link token."""
    pepper = _required_secret(settings.session_key_pepper, "SESSION_KEY_PEPPER")
    return hmac.new(pepper, session_key.encode("utf-8"), hashlib.sha256).hexdigest()


def hash_access_token(token: str) -> str:
    """Return the SHA-256 hex hash stored in `AccessLink.tokenHash`."""
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    try:
        return base64.urlsafe_b64decode(value + padding)
    except (binascii.Error, ValueError) as exc:
        raise InvalidAccessTokenError("invalid token encoding") from exc


def issue_access_token(
    *,
    consultation_id: str,
    created_at: datetime,
    expires_at: datetime,
    session_key: str,
    settings: Settings,
) -> str:
    """Derive and sign the consultation's access token bound to the session key (C-004)."""
    signing_key = _required_secret(
        settings.consultation_link_signing_key, "CONSULTATION_LINK_SIGNING_KEY"
    )
    payload = {
        "cid": consultation_id,
        "exp": _canonical_datetime(expires_at),
        "iat": _canonical_datetime(created_at),
        "sid": session_binding_for(session_key, settings),
    }
    payload_bytes = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    payload_part = _b64encode(payload_bytes)
    signature = hmac.new(signing_key, payload_part.encode("ascii"), hashlib.sha256).digest()
    return f"{TOKEN_VERSION}.{payload_part}.{_b64encode(signature)}"


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims:
    """Verify a bearer token's structure and HMAC signature and return its claims."""
    if not token or len(token) > MAX_ACCESS_TOKEN_LENGTH:
        raise InvalidAccessTokenError("invalid token length")
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != TOKEN_VERSION:
        raise InvalidAccessTokenError("invalid token structure")
    _, payload_part, signature_part = parts
    signing_key = _required_secret(
        settings.consultation_link_signing_key, "CONSULTATION_LINK_SIGNING_KEY"
    )
    try:
        payload_ascii = payload_part.encode("ascii")
    except UnicodeEncodeError as exc:
        raise InvalidAccessTokenError("invalid token encoding") from exc
    expected_signature = hmac.new(signing_key, payload_ascii, hashlib.sha256).digest()
    provided_signature = _b64decode(signature_part)
    if not hmac.compare_digest(expected_signature, provided_signature):
        raise InvalidAccessTokenError("invalid token signature")
    try:
        payload = json.loads(_b64decode(payload_part).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidAccessTokenError("invalid token payload") from exc
    if not isinstance(payload, dict) or set(payload) != {"cid", "exp", "iat", "sid"}:
        raise InvalidAccessTokenError("invalid token payload")
    consultation_id = payload.get("cid")
    session_binding = payload.get("sid")
    if not isinstance(consultation_id, str) or not consultation_id:
        raise InvalidAccessTokenError("invalid token consultation")
    if not isinstance(session_binding, str) or not session_binding:
        raise InvalidAccessTokenError("invalid token session binding")
    return AccessTokenClaims(
        consultation_id=consultation_id,
        session_binding=session_binding,
        issued_at=_parse_canonical_datetime(payload.get("iat")),
        expires_at=_parse_canonical_datetime(payload.get("exp")),
    )
