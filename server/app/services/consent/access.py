"""Consultation-scoped access resolution for signed links and session keys (NFR-015, NFR-021)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.consultation import AccessLink, Consultation
from app.services.consent.tokens import (
    InvalidAccessTokenError,
    InvalidSessionKeyError,
    decode_access_token,
    hash_access_token,
    issue_access_token,
    validate_session_key,
)

AccessMethod = Literal["link", "session"]


class AccessError(Exception):
    """Status-only access failure translated to the shared HTTP error envelope."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"access failed with status {status_code}")
        self.status_code = status_code


@dataclass(frozen=True)
class AccessContext:
    """A resolved consultation access grant, never constructed from client-supplied scope."""

    consultation: Consultation
    method: AccessMethod
    access_link: AccessLink


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("access timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


def _link_hash_for_session(
    consultation: Consultation,
    session_key: str,
    settings: Settings,
    *,
    expires_at: datetime | None = None,
) -> str:
    derived_token = issue_access_token(
        consultation_id=consultation.id,
        created_at=consultation.created_at,
        expires_at=expires_at or consultation.retention_expires_at,
        session_key=session_key,
        settings=settings,
    )
    return hash_access_token(derived_token)


def session_link_candidate_hashes(
    consultation: Consultation,
    session_key: str,
    settings: Settings,
) -> set[str]:
    """Return the stored token hashes that prove this session key owns a consultation.

    C-012 restarts the 14-day retention from the most recent accepted recording, so the
    original creation-window hash is accepted alongside the current retention-window hash
    without weakening the session-key binding (NFR-021, C-005).
    """
    return {
        _link_hash_for_session(consultation, session_key, settings),
        _link_hash_for_session(
            consultation,
            session_key,
            settings,
            expires_at=consultation.created_at + timedelta(days=14),
        ),
    }


def _resolve_link(
    *,
    session: Session,
    consultation_id: str,
    authorization: str,
    settings: Settings,
    now: datetime,
) -> AccessContext:
    scheme, separator, token = authorization.partition(" ")
    if separator != " " or scheme.lower() != "bearer" or not token or token.strip() != token:
        raise AccessError(401)
    if " " in token:
        raise AccessError(401)
    try:
        claims = decode_access_token(token, settings)
    except InvalidAccessTokenError:
        raise AccessError(401) from None
    if claims.consultation_id != consultation_id:
        raise AccessError(401)

    token_hash = hash_access_token(token)
    link = session.scalar(
        select(AccessLink).where(
            AccessLink.consultation_id == consultation_id,
            AccessLink.token_hash == token_hash,
        )
    )
    consultation = session.get(Consultation, consultation_id)
    if consultation is None:
        if link is None:
            raise AccessError(401)
        raise AccessError(404)
    if link is None:
        # The hourly retention job deletes expired AccessLink rows (NFR-021, NFR-036). A
        # correctly signed token whose own expiry or consultation lifecycle has ended is Gone
        # rather than an unknown-link 401; an active signed token with no stored row stays 401.
        if (
            consultation.status == "deleted"
            or consultation.retention_expires_at <= now
            or claims.expires_at <= now
        ):
            raise AccessError(410)
        raise AccessError(401)
    if link.revoked_at is not None:
        raise AccessError(410)
    if link.expires_at <= now or consultation.retention_expires_at <= now:
        raise AccessError(410)
    if consultation.status == "deleted":
        raise AccessError(410)
    return AccessContext(consultation=consultation, method="link", access_link=link)


def _resolve_session_key(
    *,
    session: Session,
    consultation_id: str,
    raw_session_key: str | None,
    settings: Settings,
    now: datetime,
) -> AccessContext:
    try:
        session_key = validate_session_key(raw_session_key)
    except InvalidSessionKeyError:
        raise AccessError(401) from None
    consultation = session.get(Consultation, consultation_id)
    if consultation is None:
        raise AccessError(404)
    if consultation.retention_expires_at <= now:
        raise AccessError(410)
    candidate_hashes = session_link_candidate_hashes(consultation, session_key, settings)
    link = session.scalar(
        select(AccessLink).where(
            AccessLink.consultation_id == consultation_id,
            AccessLink.token_hash.in_(candidate_hashes),
        )
    )
    if link is None:
        raise AccessError(401)
    if link.expires_at <= now or consultation.retention_expires_at <= now:
        raise AccessError(410)
    # A revoked/deleted consultation remains resolvable by its owning session key so mutation
    # handlers can return the contract's 409 conflict for repeated consent actions.
    return AccessContext(consultation=consultation, method="session", access_link=link)


def resolve_consultation_access(
    *,
    session: Session,
    consultation_id: str,
    authorization: str | None,
    session_key: str | None,
    settings: Settings,
    now: datetime,
) -> AccessContext:
    """Resolve bearer link or owning session key access, enforcing expiry and revocation."""
    resolved_now = _utc(now)
    if authorization is not None:
        return _resolve_link(
            session=session,
            consultation_id=consultation_id,
            authorization=authorization,
            settings=settings,
            now=resolved_now,
        )
    if session_key is not None:
        return _resolve_session_key(
            session=session,
            consultation_id=consultation_id,
            raw_session_key=session_key,
            settings=settings,
            now=resolved_now,
        )
    raise AccessError(401)
