"""Model coverage and constraint conformance for the 17 schema entities."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import ForeignKeyConstraint, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from support import (
    NOW,
    add_consultation,
    add_content,
    add_medicine_check,
    add_medicine_reference,
    add_recording,
)

from app.models import (
    AccessLink,
    AuditEvent,
    ConsentRecord,
    Consultation,
    Explanation,
    ExplanationCitation,
    ExplanationStatement,
    MedicineCheck,
    MedicineReference,
    Message,
    MessageCitation,
    Preference,
    Recording,
    SummaryItem,
    SummarySource,
    TranscriptSegment,
    VisitSummary,
)

ENTITY_CLASSES = {
    cls.__name__: cls
    for cls in (
        AccessLink,
        AuditEvent,
        ConsentRecord,
        Consultation,
        Explanation,
        ExplanationCitation,
        ExplanationStatement,
        MedicineCheck,
        MedicineReference,
        Message,
        MessageCitation,
        Preference,
        Recording,
        SummaryItem,
        SummarySource,
        TranscriptSegment,
        VisitSummary,
    )
}
SCHEMA_DIR = Path(__file__).resolve().parents[3] / ".contracts" / "schemas"


def _load_schemas() -> dict[str, dict[str, object]]:
    schemas: dict[str, dict[str, object]] = {}
    for path in sorted(SCHEMA_DIR.glob("*.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        schemas[str(schema["title"])] = schema
    return schemas


def test_models_cover_all_17_contract_entities_with_matching_columns() -> None:
    schemas = _load_schemas()

    assert set(ENTITY_CLASSES) == set(schemas)
    assert len(ENTITY_CLASSES) == 17

    for title, cls in ENTITY_CLASSES.items():
        schema = schemas[title]
        properties = schema["properties"]
        required = set(schema["required"])  # type: ignore[arg-type]
        assert isinstance(properties, dict)
        table = cls.__table__
        columns = {column.name: column for column in table.columns}

        assert set(columns) == set(properties), f"{title} column set drifted from schema"
        assert required <= set(properties)
        for name, column in columns.items():
            assert name in required, f"{title}.{name} must be required"
            prop = properties[name]
            assert isinstance(prop, dict)
            declared_type = prop.get("type")
            declared_types = declared_type if isinstance(declared_type, list) else [declared_type]
            enum_values = prop.get("enum")
            allows_null = "null" in declared_types or (
                isinstance(enum_values, list) and None in enum_values
            )
            assert column.nullable is allows_null, (
                f"{title}.{name} nullability drifted from schema type"
            )
            if prop.get("maxLength") is not None:
                assert column.type.length == prop["maxLength"]


def test_relationships_cover_every_foreign_key_and_cascade_consultation() -> None:
    foreign_keys = {
        (table.name, fk.parent.name, fk.column.table.name)
        for table in (
            ConsentRecord.__table__,
            AccessLink.__table__,
            Recording.__table__,
            TranscriptSegment.__table__,
            VisitSummary.__table__,
            SummaryItem.__table__,
            SummarySource.__table__,
            Explanation.__table__,
            ExplanationStatement.__table__,
            ExplanationCitation.__table__,
            Message.__table__,
            MessageCitation.__table__,
            MedicineCheck.__table__,
        )
        for fk in table.foreign_keys
    }
    assert ("consent_records", "consultationId", "consultations") in foreign_keys
    assert ("access_links", "consultationId", "consultations") in foreign_keys
    assert ("recordings", "consultationId", "consultations") in foreign_keys
    assert ("transcript_segments", "recordingId", "recordings") in foreign_keys
    assert ("summary_sources", "segmentId", "transcript_segments") in foreign_keys
    assert ("explanation_citations", "medicineReferenceId", "medicine_references") in foreign_keys
    assert ("message_citations", "medicineReferenceId", "medicine_references") in foreign_keys

    for table in (
        ConsentRecord.__table__,
        AccessLink.__table__,
        Recording.__table__,
        TranscriptSegment.__table__,
        VisitSummary.__table__,
        Explanation.__table__,
        Message.__table__,
        MedicineCheck.__table__,
    ):
        fks = [
            constraint
            for constraint in table.constraints
            if isinstance(constraint, ForeignKeyConstraint)
            and "consultations" in {element.column.table.name for element in constraint.elements}
        ]
        assert fks, f"{table.name} must cascade from consultations"
        assert all(constraint.ondelete == "CASCADE" for constraint in fks)

    # Preferences and audit events are standalone stores with no foreign keys.
    assert not Preference.__table__.foreign_key_constraints
    assert not AuditEvent.__table__.foreign_key_constraints


def test_consultation_lifecycle_status_constraint(session: Session) -> None:
    session.add(
        Consultation(
            id="bad-status",
            status="unknown",
            created_at=NOW,
            updated_at=NOW,
            follow_up_date=date(2026, 12, 20),
            retention_expires_at=NOW,
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_recording_bounds_and_enums_are_enforced(session: Session) -> None:
    add_consultation(session, "c-rec")
    session.commit()

    for field, value in (
        ("duration_seconds", 601),
        ("duration_seconds", -1),
        ("size_bytes", 26214401),
        ("mime_type", "video/mp4"),
        ("rejection_reason", "unknown"),
        ("status", "processing"),
    ):
        recording_kwargs: dict[str, object] = {
            "id": f"r-{field}-{value}",
            "consultation_id": "c-rec",
            "object_key": "audio/key",
            "duration_seconds": 10,
            "mime_type": "audio/webm",
            "size_bytes": 100,
            "status": "uploaded",
            "rejection_reason": None,
            "uploaded_at": NOW,
            "expires_at": NOW,
        }
        recording_kwargs[field] = value
        session.add(Recording(**recording_kwargs))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()


def test_transcript_confidence_and_offset_bounds(session: Session) -> None:
    add_consultation(session, "c-tr")
    add_recording(session, "c-tr", "r-tr")
    session.commit()

    invalid_segments = (
        {"start_seconds": -0.1},
        {"end_seconds": 600.1},
        {"confidence": 1.01},
        {"speaker": "robot"},
    )
    for index, override in enumerate(invalid_segments):
        values: dict[str, object] = {
            "id": f"seg-bad-{index}",
            "consultation_id": "c-tr",
            "recording_id": "r-tr",
            "speaker": "clinician",
            "start_seconds": 0.0,
            "end_seconds": 1.0,
            "text": "text",
            "confidence": 0.5,
            "unclear": False,
            "created_at": NOW,
        }
        values.update(override)
        session.add(TranscriptSegment(**values))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()


def test_medicine_check_bounds(session: Session) -> None:
    add_consultation(session, "c-med")
    add_medicine_reference(session)
    session.commit()

    for index, override in enumerate(
        (
            {"confidence": 1.2},
            {"confidence": -0.1},
            {"photo_object_key": "p" * 257},
            {"medicine_name": "m" * 201},
            {"strength": "s" * 101},
            {"printed_dose": "d" * 201},
            {"status": "rejected"},
        )
    ):
        values: dict[str, object] = {
            "id": f"med-bad-{index}",
            "consultation_id": "c-med",
            "belongs_to_consultation": True,
            "photo_object_key": "photos/p.jpg",
            "medicine_name": "Paracetamol",
            "strength": "500 mg",
            "printed_dose": "1 tablet",
            "confidence": 0.5,
            "status": "pending",
            "medicine_reference_id": None,
            "uploaded_at": NOW,
            "expires_at": NOW,
            "confirmed_at": None,
        }
        values.update(override)
        session.add(MedicineCheck(**values))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()


def test_citation_exactly_one_source_and_field_consistency(session: Session) -> None:
    add_consultation(session, "c-cite")
    add_recording(session, "c-cite", "r-cite")
    add_content(session, "c-cite", "r-cite")
    add_medicine_reference(session, "med-cite")
    session.commit()

    valid_base: dict[str, object] = {
        "id": "expc-valid",
        "statement_id": "stmt-c-cite",
        "segment_id": "seg-c-cite",
        "medicine_reference_id": None,
        "reference_field": None,
        "quote": "quote",
        "quote_translation": None,
        "quote_language": "en-NG",
        "created_at": NOW,
        "quote_start_seconds": 0.0,
    }
    invalid_variants = (
        {"segment_id": None, "medicine_reference_id": None},
        {
            "segment_id": "seg-c-cite",
            "medicine_reference_id": "med-cite",
            "reference_field": "dose",
            "quote_language": None,
            "quote_start_seconds": None,
        },
        {"reference_field": "dose"},
        {"quote_language": None},
        {"quote_start_seconds": None},
        {
            "segment_id": None,
            "medicine_reference_id": "med-cite",
            "reference_field": None,
            "quote_language": None,
            "quote_start_seconds": None,
        },
        {
            "segment_id": None,
            "medicine_reference_id": "med-cite",
            "reference_field": "dose",
            "quote_language": "en-NG",
            "quote_start_seconds": None,
        },
    )
    for index, override in enumerate(invalid_variants):
        values = dict(valid_base)
        values.update(override)
        values["id"] = f"expc-bad-{index}"
        session.add(ExplanationCitation(**values))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()

    # The valid reference-field citation shape is accepted.
    reference_citation = ExplanationCitation(
        id="expc-reference",
        statement_id="stmt-c-cite",
        segment_id=None,
        medicine_reference_id="med-cite",
        reference_field="dose",
        quote="1 tablet every 6 hours",
        quote_translation=None,
        quote_language=None,
        created_at=NOW,
        quote_start_seconds=None,
    )
    session.add(reference_citation)
    session.flush()
    session.rollback()


def test_message_citation_exactly_one_source(session: Session) -> None:
    add_consultation(session, "c-mc")
    add_recording(session, "c-mc", "r-mc")
    add_content(session, "c-mc", "r-mc")
    add_medicine_reference(session, "med-mc")
    session.commit()

    values: dict[str, object] = {
        "id": "msgc-bad",
        "message_id": "msg-c-mc",
        "segment_id": "seg-c-mc",
        "medicine_reference_id": "med-mc",
        "reference_field": None,
        "quote": "quote",
        "created_at": NOW,
        "quote_start_seconds": 0.0,
    }
    session.add(MessageCitation(**values))
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_string_length_constraints_reject_oversized_values(session: Session) -> None:
    add_consultation(session, "c-len")
    session.commit()

    oversized_objects: tuple[object, ...] = (
        AccessLink(
            id="link-bad",
            consultation_id="c-len",
            token_hash="h" * 129,
            expires_at=NOW,
            revoked_at=None,
            created_at=NOW,
        ),
        Preference(
            id="pref-bad",
            session_key="s" * 129,
            language="en-NG",
            text_size="default",
            high_contrast=False,
            autoplay=False,
            reduce_motion=False,
            updated_at=NOW,
        ),
        Message(
            id="msg-bad",
            consultation_id="c-len",
            role="patient",
            kind="question",
            text="t" * 4001,
            language="en-NG",
            classification=None,
            reason=None,
            next_step=None,
            created_at=NOW,
        ),
        AuditEvent(
            id="audit-bad",
            consultation_id="c-len",
            actor_role="system",
            action="consultation_deleted",
            target_type="consultation",
            target_id="x" * 129,
            occurred_at=NOW,
        ),
    )
    for obj in oversized_objects:
        session.add(obj)
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()


def test_enum_constraints_for_remaining_entities(session: Session) -> None:
    add_consultation(session, "c-enum")
    add_medicine_reference(session)
    session.commit()

    add_medicine_check(session, "c-enum", "m-ok")
    session.commit()

    invalid_objects: tuple[object, ...] = (
        ConsentRecord(
            id="consent-bad",
            consultation_id="c-enum",
            patient_consented=True,
            clinician_consented=False,
            patient_consented_at=NOW,
            clinician_consented_at=None,
            consent_method="verbal",
            declined_at=None,
            revoked_at=None,
            created_at=NOW,
        ),
        VisitSummary(
            id="sum-bad",
            consultation_id="c-enum",
            status="done",
            created_at=NOW,
            updated_at=NOW,
        ),
        Message(
            id="msg-bad",
            consultation_id="c-enum",
            role="system",
            kind="question",
            text="text",
            language="en-NG",
            classification=None,
            reason=None,
            next_step=None,
            created_at=NOW,
        ),
        Explanation(
            id="exp-bad",
            consultation_id="c-enum",
            language="fr",
            status="ready",
            created_at=NOW,
            updated_at=NOW,
        ),
        MedicineReference(
            id="med-bad",
            generic_name="X",
            brand_names=["X"],
            strength="1 mg",
            form="tablet",
            uses="u",
            warnings=[],
            dose="d",
            source="WHO",
            source_version="1",
            updated_at=NOW,
        ),
        AuditEvent(
            id="audit-beta-bad",
            consultation_id=None,
            actor_role="system",
            action="deleted",
            target_type="consultation",
            target_id="target",
            occurred_at=NOW,
        ),
    )
    for obj in invalid_objects:
        session.add(obj)
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()


def test_metadata_contains_all_tables_and_consultation_columns() -> None:
    # 17 contract entities plus the internal transcription queue table (FEAT-003).
    assert len(Consultation.metadata.tables) == 18
    assert "transcription_jobs" in Consultation.metadata.tables
    columns = {column.name for column in Consultation.__table__.columns}
    assert columns == {
        "id",
        "status",
        "createdAt",
        "updatedAt",
        "followUpDate",
        "retentionExpiresAt",
    }
    assert inspect(Consultation).local_table.name == "consultations"
