"""Shared deletion path for user deletion, consent withdrawal, and retention expiry.

The path removes stored audio and prescription photos from the object store outside any open
database transaction, then revokes or expires access links, deletes stored consultation content,
marks the consultation deleted, and appends the deletion audit event in one transaction
(NFR-023, NFR-035, NFR-036, NFR-037).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.object_store import Bucket, ObjectStore
from app.db.audit_store import ActorRole, AuditAction, AuditStore, TargetType
from app.db.session import session_scope
from app.models.consultation import AccessLink, Consultation
from app.models.conversation import Message
from app.models.explanation import Explanation
from app.models.medicine import MedicineCheck
from app.models.recording import Recording, TranscriptSegment
from app.models.summary import VisitSummary


@dataclass(frozen=True)
class DeletionOutcome:
    """Summary of one shared deletion-path invocation."""

    consultation_id: str
    found: bool
    already_deleted: bool = False
    audio_objects_deleted: int = 0
    photo_objects_deleted: int = 0
    access_links_revoked: int = 0
    access_links_deleted: int = 0
    content_rows_deleted: int = 0
    audit_event_id: str | None = None


def delete_consultation_content(
    *,
    session_factory: sessionmaker[Session],
    object_store: ObjectStore,
    consultation_id: str,
    now: datetime,
    actor_role: ActorRole = "system",
    audit_action: AuditAction = "consultation_deleted",
    audit_target_type: TargetType = "consultation",
) -> DeletionOutcome:
    """Run the shared deletion path for one consultation idempotently.

    Object-store deletion happens between two short database transactions so no transaction is
    held open across an object-store call. A retry after partial failure safely re-deletes absent
    objects and completes the database cleanup.
    """
    if now.tzinfo is None:
        raise ValueError("deletion timestamp must be timezone-aware UTC")
    now = now.astimezone(UTC)

    # Phase 1: read the object keys and lifecycle state without holding a transaction open later.
    with session_scope(session_factory) as session:
        consultation = session.get(Consultation, consultation_id)
        if consultation is None:
            return DeletionOutcome(consultation_id=consultation_id, found=False)
        already_deleted_at_start = consultation.status == "deleted"
        audio_keys = sorted(
            set(
                session.scalars(
                    select(Recording.object_key).where(
                        Recording.consultation_id == consultation_id,
                        Recording.status != "deleted",
                    )
                )
            )
        )
        photo_keys = sorted(
            {
                key
                for key in session.scalars(
                    select(MedicineCheck.photo_object_key).where(
                        MedicineCheck.consultation_id == consultation_id,
                        MedicineCheck.photo_object_key.is_not(None),
                    )
                )
                if key is not None
            }
        )
        if already_deleted_at_start and not audio_keys and not photo_keys:
            return DeletionOutcome(
                consultation_id=consultation_id,
                found=True,
                already_deleted=True,
            )

    # Phase 2: remove stored objects outside any database transaction.
    for key in audio_keys:
        object_store.delete(Bucket.AUDIO, key)
    for key in photo_keys:
        object_store.delete(Bucket.PHOTO, key)

    # Phase 3: finish the database deletion, link revocation, and audit append atomically.
    with session_scope(session_factory) as session:
        consultation = session.get(Consultation, consultation_id)
        if consultation is None:
            # A concurrent deletion completed while objects were being removed.
            return DeletionOutcome(
                consultation_id=consultation_id,
                found=True,
                already_deleted=True,
                audio_objects_deleted=len(audio_keys),
                photo_objects_deleted=len(photo_keys),
            )

        already_deleted = consultation.status == "deleted"
        consultations_deleted = 0
        if not already_deleted:
            consultation.status = "deleted"
            consultation.updated_at = now
            consultation.follow_up_date = None
            consultations_deleted = 1

        links = list(
            session.scalars(select(AccessLink).where(AccessLink.consultation_id == consultation_id))
        )
        links_revoked = 0
        links_deleted = 0
        for link in links:
            if link.expires_at <= now:
                session.delete(link)
                links_deleted += 1
            elif link.revoked_at is None:
                link.revoked_at = now
                links_revoked += 1

        deleted_rows = 0
        # Children cascades remove statements/citations, items/sources, and message citations.
        for model, criterion in (
            (Explanation, Explanation.consultation_id == consultation_id),
            (VisitSummary, VisitSummary.consultation_id == consultation_id),
            (Message, Message.consultation_id == consultation_id),
            (TranscriptSegment, TranscriptSegment.consultation_id == consultation_id),
            (MedicineCheck, MedicineCheck.consultation_id == consultation_id),
        ):
            result = session.execute(delete(model).where(criterion))
            deleted_rows += int(getattr(result, "rowcount", 0) or 0)

        session.execute(
            update(Recording)
            .where(
                Recording.consultation_id == consultation_id,
                Recording.status != "deleted",
            )
            .values(status="deleted")
        )

        audit_event_id: str | None = None
        if not already_deleted:
            event = AuditStore(session).append(
                actor_role=actor_role,
                action=audit_action,
                target_type=audit_target_type,
                target_id=consultation_id,
                consultation_id=consultation_id,
                occurred_at=now,
            )
            audit_event_id = event.id

    return DeletionOutcome(
        consultation_id=consultation_id,
        found=True,
        already_deleted=already_deleted,
        audio_objects_deleted=len(audio_keys),
        photo_objects_deleted=len(photo_keys),
        access_links_revoked=links_revoked,
        access_links_deleted=links_deleted,
        content_rows_deleted=deleted_rows + consultations_deleted,
        audit_event_id=audit_event_id,
    )
