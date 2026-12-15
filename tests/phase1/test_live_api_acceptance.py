"""Phase 1 gate live-API acceptance for C-004, C-008, C-009, C-010, C-011 and FEAT-001.

Runs the booted API against a fresh migrated PostgreSQL 17 database and the isolated S3-compatible
object store, verifying contract shapes/status codes, dual consent, link expiry/revocation,
recorded-content deletion, append-only audit, and log hygiene. Anchors: FEAT-001, C-004,
C-008-C-011, NFR-015, NFR-021, NFR-023, NFR-032, NFR-035, NFR-036, NFR-038.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from botocore.exceptions import ClientError
from conftest import GateStack, LiveServer
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, IntegrityError

CONSULTATION_KEYS = {
    "id",
    "status",
    "createdAt",
    "updatedAt",
    "followUpDate",
    "retentionExpiresAt",
}
CONSENT_KEYS = {
    "id",
    "consultationId",
    "patientConsented",
    "clinicianConsented",
    "patientConsentedAt",
    "clinicianConsentedAt",
    "consentMethod",
    "declinedAt",
    "revokedAt",
    "createdAt",
}
EXPECTED_TABLES = {
    "access_links",
    "alembic_version",
    "audit_events",
    "consent_records",
    "consultations",
    "explanations",
    "explanation_citations",
    "explanation_statements",
    "medicine_checks",
    "medicine_references",
    "messages",
    "message_citations",
    "preferences",
    "recordings",
    "summary_items",
    "summary_sources",
    "transcript_segments",
    "visit_summaries",
}


def _session_key() -> str:
    return f"gate-session-{uuid.uuid4().hex}"


def _correlation(prefix: str) -> str:
    return f"corr-phase1-{prefix}-{uuid.uuid4().hex[:10]}"


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    assert parsed.tzinfo is not None, f"timestamp is not timezone-aware: {value!r}"
    assert parsed.utcoffset() == timedelta(0), f"timestamp is not UTC: {value!r}"
    return parsed.astimezone(UTC)


def _assert_error(
    response: httpx.Response,
    *,
    status: int,
    correlation_id: str,
    code: str,
) -> dict[str, Any]:
    assert response.status_code == status, (
        f"expected HTTP {status}, got {response.status_code}: {response.text}"
    )
    assert response.headers.get("x-correlation-id") == correlation_id, (
        f"expected correlation header {correlation_id!r}, "
        f"got {response.headers.get('x-correlation-id')!r}"
    )
    payload = response.json()
    assert set(payload) == {"error"}, f"unexpected error envelope keys: {payload}"
    error = payload["error"]
    assert isinstance(error, dict)
    assert set(error) <= {"code", "message", "correlationId", "retryable"}
    assert error["code"] == code, f"expected error code {code!r}, got {error}"
    assert error["correlationId"] == correlation_id
    assert isinstance(error["message"], str) and error["message"]
    return error


def _start(
    client: httpx.Client,
    session_key: str,
    *,
    correlation_id: str | None = None,
) -> tuple[dict[str, Any], str, str]:
    headers = {"X-Session-Key": session_key}
    if correlation_id is not None:
        headers["X-Correlation-ID"] = correlation_id
    response = client.post("/consultations/start", headers=headers)
    assert response.status_code == 201, response.text
    if correlation_id is not None:
        assert response.headers.get("x-correlation-id") == correlation_id
    body = response.json()
    assert set(body) == {"consultation", "accessToken"}
    assert set(body["consultation"]) == CONSULTATION_KEYS
    assert isinstance(body["accessToken"], str) and body["accessToken"]
    return body, str(body["accessToken"]), str(body["consultation"]["id"])


def _patient(
    client: httpx.Client,
    consultation_id: str,
    session_key: str,
    *,
    correlation_id: str | None = None,
) -> httpx.Response:
    headers = {"X-Session-Key": session_key}
    if correlation_id:
        headers["X-Correlation-ID"] = correlation_id
    return client.post(f"/consultations/{consultation_id}/consent/patient", headers=headers)


def _clinician(
    client: httpx.Client,
    consultation_id: str,
    session_key: str,
    *,
    approved: bool,
    method: str,
    correlation_id: str | None = None,
) -> httpx.Response:
    headers = {"X-Session-Key": session_key}
    if correlation_id:
        headers["X-Correlation-ID"] = correlation_id
    return client.post(
        f"/consultations/{consultation_id}/consent/clinician",
        headers=headers,
        json={"approved": approved, "method": method},
    )


def _bearer(token: str, *, correlation_id: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if correlation_id:
        headers["X-Correlation-ID"] = correlation_id
    return headers


def _session_headers(
    session_key: str, *, correlation_id: str | None = None
) -> dict[str, str]:
    headers = {"X-Session-Key": session_key}
    if correlation_id:
        headers["X-Correlation-ID"] = correlation_id
    return headers


def _seed_recorded_content(
    engine: Engine,
    consultation_id: str,
    *,
    audio_key: str,
    photo_key: str,
    marker: str,
) -> None:
    now = datetime.now(UTC)
    expires = now + timedelta(hours=1)
    with engine.begin() as connection:
        connection.execute(
            text(
                'UPDATE consultations SET status = \'ready\', "updatedAt" = :now '
                "WHERE id = :cid"
            ),
            {"cid": consultation_id, "now": now},
        )
        connection.execute(
            text(
                'INSERT INTO recordings (id, "consultationId", "objectKey", "durationSeconds", '
                '"mimeType", "sizeBytes", status, "rejectionReason", "uploadedAt", "expiresAt") '
                "VALUES (:id, :cid, :object_key, 120, 'audio/webm', 2048, 'transcribed', NULL, "
                ":now, :expires)"
            ),
            {
                "id": f"rec-{consultation_id}",
                "cid": consultation_id,
                "object_key": audio_key,
                "now": now,
                "expires": expires,
            },
        )
        connection.execute(
            text(
                'INSERT INTO transcript_segments (id, "consultationId", "recordingId", speaker, '
                '"startSeconds", "endSeconds", text, confidence, unclear, "createdAt") '
                "VALUES (:id, :cid, :rec, 'clinician', 0.0, 42.0, :marker, 0.94, false, :now)"
            ),
            {
                "id": f"seg-{consultation_id}",
                "cid": consultation_id,
                "rec": f"rec-{consultation_id}",
                "marker": marker,
                "now": now,
            },
        )
        connection.execute(
            text(
                'INSERT INTO visit_summaries (id, "consultationId", status, "createdAt", '
                '"updatedAt") VALUES (:id, :cid, \'ready\', :now, :now)'
            ),
            {"id": f"sum-{consultation_id}", "cid": consultation_id, "now": now},
        )
        connection.execute(
            text(
                'INSERT INTO summary_items (id, "summaryId", section, text, position, "createdAt") '
                "VALUES (:id, :summary, 'medicines', :marker, 0, :now)"
            ),
            {
                "id": f"item-{consultation_id}",
                "summary": f"sum-{consultation_id}",
                "marker": marker,
                "now": now,
            },
        )
        connection.execute(
            text(
                'INSERT INTO summary_sources (id, "summaryItemId", "segmentId", quote) '
                "VALUES (:id, :item, :seg, :marker)"
            ),
            {
                "id": f"src-{consultation_id}",
                "item": f"item-{consultation_id}",
                "seg": f"seg-{consultation_id}",
                "marker": marker,
            },
        )
        connection.execute(
            text(
                'INSERT INTO explanations (id, "consultationId", language, status, "createdAt", '
                '"updatedAt") VALUES (:id, :cid, \'en-NG\', \'ready\', :now, :now)'
            ),
            {"id": f"exp-{consultation_id}", "cid": consultation_id, "now": now},
        )
        connection.execute(
            text(
                'INSERT INTO explanation_statements (id, "explanationId", section, text, position, '
                '"createdAt") VALUES (:id, :exp, \'medicines\', :marker, 0, :now)'
            ),
            {
                "id": f"stmt-{consultation_id}",
                "exp": f"exp-{consultation_id}",
                "marker": marker,
                "now": now,
            },
        )
        connection.execute(
            text(
                'INSERT INTO explanation_citations (id, "statementId", "segmentId", '
                '"medicineReferenceId", "referenceField", quote, "quoteTranslation", '
                '"quoteLanguage", "createdAt", "quoteStartSeconds") '
                "VALUES (:id, :stmt, :seg, NULL, NULL, :marker, NULL, 'en-NG', :now, 0.0)"
            ),
            {
                "id": f"expc-{consultation_id}",
                "stmt": f"stmt-{consultation_id}",
                "seg": f"seg-{consultation_id}",
                "marker": marker,
                "now": now,
            },
        )
        connection.execute(
            text(
                'INSERT INTO messages (id, "consultationId", role, kind, text, language, '
                'classification, reason, "nextStep", "createdAt") '
                "VALUES (:id, :cid, 'agent', 'answer', :marker, 'en-NG', 'answerable', :marker, "
                ":marker, :now)"
            ),
            {
                "id": f"msg-{consultation_id}",
                "cid": consultation_id,
                "marker": marker,
                "now": now,
            },
        )
        connection.execute(
            text(
                'INSERT INTO message_citations (id, "messageId", "segmentId", '
                '"medicineReferenceId", "referenceField", quote, "createdAt", '
                '"quoteStartSeconds") VALUES (:id, :msg, :seg, NULL, NULL, :marker, :now, 0.0)'
            ),
            {
                "id": f"msgc-{consultation_id}",
                "msg": f"msg-{consultation_id}",
                "seg": f"seg-{consultation_id}",
                "marker": marker,
                "now": now,
            },
        )
        connection.execute(
            text(
                'INSERT INTO medicine_checks (id, "consultationId", "belongsToConsultation", '
                '"photoObjectKey", "medicineName", strength, "printedDose", confidence, status, '
                '"medicineReferenceId", "uploadedAt", "expiresAt", "confirmedAt") '
                "VALUES (:id, :cid, true, :photo_key, 'Paracetamol', '500 mg', "
                "'1 tablet twice daily', 0.9, 'pending', NULL, :now, :expires, NULL)"
            ),
            {
                "id": f"check-{consultation_id}",
                "cid": consultation_id,
                "photo_key": photo_key,
                "now": now,
                "expires": expires,
            },
        )


def _assert_object_absent(client: Any, bucket: str, key: str) -> None:
    try:
        client.head_object(Bucket=bucket, Key=key)
    except ClientError as exc:
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        code = exc.response.get("Error", {}).get("Code")
        assert status == 404 or code in {"404", "NoSuchKey", "NotFound"}, exc.response
        return
    pytest.fail(f"expected object {bucket}/{key} to be deleted, but it still exists")


def _fetch_consent_rows(engine: Engine, consultation_id: str) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                text(
                    'SELECT id, "consultationId", "patientConsented", "clinicianConsented", '
                    '"patientConsentedAt", "clinicianConsentedAt", "consentMethod", '
                    '"declinedAt", "revokedAt", "createdAt" '
                    'FROM consent_records WHERE "consultationId" = :cid'
                ),
                {"cid": consultation_id},
            ).mappings()
        ]


def _fetch_audit_events(engine: Engine, consultation_id: str) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                text(
                    'SELECT id, "consultationId", "actorRole", action, "targetType", '
                    '"targetId", "occurredAt" FROM audit_events '
                    'WHERE "consultationId" = :cid ORDER BY "occurredAt", id'
                ),
                {"cid": consultation_id},
            ).mappings()
        ]


def test_c004_start_consultation_contract_and_token_storage(
    live_server: LiveServer, database_engine: Engine
) -> None:
    """C-004: 201 shape, 401 without a session key, 14-day retention, hashed-only access link."""
    with httpx.Client(base_url=live_server.url, timeout=10) as client:
        correlation = _correlation("start-401")
        missing = client.post("/consultations/start", headers={"X-Correlation-ID": correlation})
        _assert_error(missing, status=401, correlation_id=correlation, code="unauthorized")

        correlation = _correlation("start-malformed")
        malformed = client.post(
            "/consultations/start",
            headers={"X-Correlation-ID": correlation, "X-Session-Key": "bad key"},
        )
        _assert_error(malformed, status=401, correlation_id=correlation, code="unauthorized")

        correlation = _correlation("start")
        body, token, consultation_id = _start(
            client, _session_key(), correlation_id=correlation
        )
        consultation = body["consultation"]
        created = _parse_utc(consultation["createdAt"])
        updated = _parse_utc(consultation["updatedAt"])
        retention = _parse_utc(consultation["retentionExpiresAt"])
        assert consultation["id"] == consultation_id
        assert consultation["status"] == "consent_pending"
        assert consultation["followUpDate"] is None
        assert created == updated
        assert retention - created == timedelta(days=14), (
            f"expected 14-day retention expiry, got {retention - created}"
        )
        assert 0 < len(token) <= 2048

    with database_engine.connect() as connection:
        stored_consultation = connection.execute(
            text(
                'SELECT id, status, "createdAt", "updatedAt", "followUpDate", '
                '"retentionExpiresAt" FROM consultations WHERE id = :cid'
            ),
            {"cid": consultation_id},
        ).mappings().one()
        assert stored_consultation["status"] == "consent_pending"
        assert stored_consultation["followUpDate"] is None
        assert stored_consultation["createdAt"] == created
        assert stored_consultation["updatedAt"] == updated
        assert stored_consultation["retentionExpiresAt"] == retention

        links = connection.execute(
            text(
                'SELECT id, "consultationId", "tokenHash", "expiresAt", "revokedAt", '
                '"createdAt" FROM access_links WHERE "consultationId" = :cid'
            ),
            {"cid": consultation_id},
        ).mappings().all()
        assert len(links) == 1, f"expected one AccessLink, got {len(links)}"
        link = links[0]
        expected_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        assert link["tokenHash"] == expected_hash
        assert link["tokenHash"] != token
        assert len(link["tokenHash"]) <= 128
        assert link["expiresAt"] == retention
        assert link["revokedAt"] is None
        assert link["createdAt"] == created
        leaked_plaintext = connection.execute(
            text(
                'SELECT count(*) FROM access_links WHERE "tokenHash" = :token '
                'OR id = :token'
            ),
            {"token": token},
        ).scalar_one()
        assert leaked_plaintext == 0


def test_c008_get_consent_auth_and_null_record(live_server: LiveServer) -> None:
    """C-008: 401/404 semantics, null before any action, and record equality after capture."""
    session_key = _session_key()
    other_session = _session_key()
    with httpx.Client(base_url=live_server.url, timeout=10) as client:
        _first, first_token, first_id = _start(client, session_key)
        _second, second_token, second_id = _start(client, other_session)

        for label, headers in (
            ("missing", {}),
            ("malformed-bearer", {"Authorization": "Bearer not-a-token"}),
            ("wrong-session", {"X-Session-Key": other_session}),
            ("malformed-session", {"X-Session-Key": "bad key"}),
        ):
            correlation = _correlation(f"get-401-{label}")
            response = client.get(
                f"/consultations/{first_id}/consent",
                headers={**headers, "X-Correlation-ID": correlation},
            )
            _assert_error(
                response, status=401, correlation_id=correlation, code="unauthorized"
            )

        correlation = _correlation("get-cross-link")
        cross = client.get(
            f"/consultations/{first_id}/consent",
            headers=_bearer(second_token, correlation_id=correlation),
        )
        _assert_error(cross, status=401, correlation_id=correlation, code="unauthorized")

        correlation = _correlation("get-404")
        missing = client.get(
            f"/consultations/{uuid.uuid4()}/consent",
            headers=_session_headers(session_key, correlation_id=correlation),
        )
        _assert_error(missing, status=404, correlation_id=correlation, code="not_found")

        correlation = _correlation("get-null-bearer")
        before_bearer = client.get(
            f"/consultations/{first_id}/consent",
            headers=_bearer(first_token, correlation_id=correlation),
        )
        assert before_bearer.status_code == 200, before_bearer.text
        assert before_bearer.headers.get("x-correlation-id") == correlation
        assert before_bearer.json() == {"consent": None}
        assert set(before_bearer.json()) == {"consent"}

        before_session = client.get(
            f"/consultations/{first_id}/consent", headers=_session_headers(session_key)
        )
        assert before_session.status_code == 200
        assert before_session.json() == {"consent": None}

        patient = _patient(client, first_id, session_key)
        assert patient.status_code == 200, patient.text
        record = patient.json()
        assert set(record) == CONSENT_KEYS

        correlation = _correlation("get-after")
        after_bearer = client.get(
            f"/consultations/{first_id}/consent",
            headers=_bearer(first_token, correlation_id=correlation),
        )
        assert after_bearer.status_code == 200
        assert after_bearer.headers.get("x-correlation-id") == correlation
        assert after_bearer.json() == {"consent": record}
        after_session = client.get(
            f"/consultations/{first_id}/consent", headers=_session_headers(session_key)
        )
        assert after_session.status_code == 200
        assert after_session.json() == {"consent": record}

        # The second consultation remains Empty (no cross-session data leakage).
        other_empty = client.get(
            f"/consultations/{second_id}/consent", headers=_bearer(second_token)
        )
        assert other_empty.status_code == 200
        assert other_empty.json() == {"consent": None}


def test_c009_c010_consent_semantics_errors_and_audit(
    live_server: LiveServer, database_engine: Engine
) -> None:
    """C-009/C-010: patient record, screen/mixed/decline, 409/422, and consent_captured audit."""
    with httpx.Client(base_url=live_server.url, timeout=10) as client:
        spoken_session = _session_key()
        _body, _spoken_token, spoken_id = _start(client, spoken_session)

        correlation = _correlation("patient")
        patient_response = _patient(
            client, spoken_id, spoken_session, correlation_id=correlation
        )
        assert patient_response.status_code == 200, patient_response.text
        assert patient_response.headers.get("x-correlation-id") == correlation
        patient = patient_response.json()
        assert set(patient) == CONSENT_KEYS
        assert patient["patientConsented"] is True
        assert patient["clinicianConsented"] is False
        assert patient["clinicianConsentedAt"] is None
        assert patient["consentMethod"] == "screen"
        assert patient["declinedAt"] is None
        assert patient["revokedAt"] is None
        patient_at = _parse_utc(patient["patientConsentedAt"])
        created_at = _parse_utc(patient["createdAt"])
        assert patient_at == created_at
        assert _fetch_audit_events(database_engine, spoken_id) == []

        repeat_patient_corr = _correlation("patient-repeat")
        repeat_patient = _patient(
            client, spoken_id, spoken_session, correlation_id=repeat_patient_corr
        )
        _assert_error(
            repeat_patient,
            status=409,
            correlation_id=repeat_patient_corr,
            code="conflict",
        )

        # C-010 requires patient consent first.
        before_patient_session = _session_key()
        _b2, _t2, before_patient_id = _start(client, before_patient_session)
        correlation = _correlation("clinician-before-patient")
        before_patient = _clinician(
            client,
            before_patient_id,
            before_patient_session,
            approved=True,
            method="screen",
            correlation_id=correlation,
        )
        _assert_error(before_patient, status=409, correlation_id=correlation, code="conflict")

        # 422 validation: missing fields, invalid method, extra field; input is never echoed.
        invalid_bodies: list[tuple[str, dict[str, object] | None]] = [
            ("empty", {}),
            ("missing-approved", {"method": "screen"}),
            ("wrong-type", {"approved": "yes", "method": "screen"}),
            ("invalid-method", {"approved": True, "method": "phone"}),
            (
                "extra-field",
                {"approved": True, "method": "screen", "patientText": "DO_NOT_ECHO_BODY"},
            ),
            ("no-body", None),
        ]
        for label, body in invalid_bodies:
            correlation = _correlation(f"clinician-422-{label}")
            if body is None:
                response = client.post(
                    f"/consultations/{spoken_id}/consent/clinician",
                    headers=_session_headers(spoken_session, correlation_id=correlation),
                )
            else:
                response = client.post(
                    f"/consultations/{spoken_id}/consent/clinician",
                    headers=_session_headers(spoken_session, correlation_id=correlation),
                    json=body,
                )
            _assert_error(
                response, status=422, correlation_id=correlation, code="validation_error"
            )
            assert "DO_NOT_ECHO_BODY" not in response.text
            assert "phone" not in response.text

        # Spoken clinician approval stores mixed and appends consent_captured.
        correlation = _correlation("clinician-spoken")
        spoken = _clinician(
            client,
            spoken_id,
            spoken_session,
            approved=True,
            method="spoken",
            correlation_id=correlation,
        )
        assert spoken.status_code == 200, spoken.text
        assert spoken.headers.get("x-correlation-id") == correlation
        spoken_record = spoken.json()
        assert set(spoken_record) == CONSENT_KEYS
        assert spoken_record["patientConsented"] is True
        assert spoken_record["clinicianConsented"] is True
        assert spoken_record["consentMethod"] == "mixed"
        assert spoken_record["declinedAt"] is None
        assert spoken_record["revokedAt"] is None
        clinician_at = _parse_utc(spoken_record["clinicianConsentedAt"])
        assert clinician_at >= patient_at

        events = _fetch_audit_events(database_engine, spoken_id)
        assert len(events) == 1, f"expected one consent_captured event, got {events}"
        event = events[0]
        assert event["actorRole"] == "clinician"
        assert event["action"] == "consent_captured"
        assert event["targetType"] == "consent"
        assert event["targetId"] == spoken_record["id"]
        assert event["occurredAt"] == clinician_at

        for label in ("approve-again", "decline-after-approve", "patient-after-approve"):
            correlation = _correlation(label)
            if label == "approve-again":
                response = _clinician(
                    client,
                    spoken_id,
                    spoken_session,
                    approved=True,
                    method="screen",
                    correlation_id=correlation,
                )
            elif label == "decline-after-approve":
                response = _clinician(
                    client,
                    spoken_id,
                    spoken_session,
                    approved=False,
                    method="screen",
                    correlation_id=correlation,
                )
            else:
                response = _patient(
                    client, spoken_id, spoken_session, correlation_id=correlation
                )
            _assert_error(response, status=409, correlation_id=correlation, code="conflict")

        # Screen approval keeps consentMethod=screen and appends consent_captured.
        screen_session = _session_key()
        _b3, _t3, screen_id = _start(client, screen_session)
        assert _patient(client, screen_id, screen_session).status_code == 200
        screen = _clinician(
            client, screen_id, screen_session, approved=True, method="screen"
        )
        assert screen.status_code == 200, screen.text
        screen_record = screen.json()
        assert screen_record["clinicianConsented"] is True
        assert screen_record["consentMethod"] == "screen"
        screen_events = _fetch_audit_events(database_engine, screen_id)
        assert len(screen_events) == 1
        assert screen_events[0]["action"] == "consent_captured"
        assert screen_events[0]["actorRole"] == "clinician"

        # Decline sets declinedAt, blocks recording, and later consent actions return 409.
        decline_session = _session_key()
        _b4, _t4, decline_id = _start(client, decline_session)
        assert _patient(client, decline_id, decline_session).status_code == 200
        correlation = _correlation("decline")
        decline = _clinician(
            client,
            decline_id,
            decline_session,
            approved=False,
            method="spoken",
            correlation_id=correlation,
        )
        assert decline.status_code == 200, decline.text
        assert decline.headers.get("x-correlation-id") == correlation
        declined = decline.json()
        assert declined["clinicianConsented"] is False
        assert declined["clinicianConsentedAt"] is None
        assert declined["declinedAt"] is not None
        assert declined["consentMethod"] == "screen"
        assert _parse_utc(declined["declinedAt"]) >= _parse_utc(declined["createdAt"])
        assert _fetch_audit_events(database_engine, decline_id) == []

        for label in ("patient-after-decline", "approve-after-decline", "decline-again"):
            correlation = _correlation(label)
            if label == "patient-after-decline":
                response = _patient(
                    client, decline_id, decline_session, correlation_id=correlation
                )
            elif label == "approve-after-decline":
                response = _clinician(
                    client,
                    decline_id,
                    decline_session,
                    approved=True,
                    method="screen",
                    correlation_id=correlation,
                )
            else:
                response = _clinician(
                    client,
                    decline_id,
                    decline_session,
                    approved=False,
                    method="screen",
                    correlation_id=correlation,
                )
            _assert_error(response, status=409, correlation_id=correlation, code="conflict")

        # C-011 returns 404 when no ConsentRecord exists yet.
        no_consent_session = _session_key()
        _b5, _t5, no_consent_id = _start(client, no_consent_session)
        correlation = _correlation("revoke-404")
        missing_revoke = client.post(
            f"/consultations/{no_consent_id}/consent/revoke",
            headers=_session_headers(no_consent_session, correlation_id=correlation),
        )
        _assert_error(missing_revoke, status=404, correlation_id=correlation, code="not_found")


def test_c011_revoke_deletes_content_revokes_link_and_audits(
    live_server: LiveServer,
    database_engine: Engine,
    minio_client: Any,
    dependency_stack: GateStack,
) -> None:
    """C-011: revokedAt, revoked/deleted state, content + object deletion, audit, retention."""
    session_key = _session_key()
    marker = f"PATIENT_CONTENT_SECRET_{uuid.uuid4().hex}"
    with httpx.Client(base_url=live_server.url, timeout=10) as client:
        _body, token, consultation_id = _start(client, session_key)
        patient = _patient(client, consultation_id, session_key)
        assert patient.status_code == 200
        consent = _clinician(
            client, consultation_id, session_key, approved=True, method="spoken"
        )
        assert consent.status_code == 200
        record = consent.json()
        assert record["consentMethod"] == "mixed"

        audio_key = f"audio/{consultation_id}/PATIENT_AUDIO_SECRET_{uuid.uuid4().hex[:8]}.webm"
        photo_key = f"photos/{consultation_id}/PATIENT_PHOTO_SECRET_{uuid.uuid4().hex[:8]}.jpg"
        minio_client.put_object(
            Bucket=dependency_stack.bucket_audio, Key=audio_key, Body=b"audio bytes"
        )
        minio_client.put_object(
            Bucket=dependency_stack.bucket_photos, Key=photo_key, Body=b"photo bytes"
        )
        minio_client.head_object(Bucket=dependency_stack.bucket_audio, Key=audio_key)
        minio_client.head_object(Bucket=dependency_stack.bucket_photos, Key=photo_key)
        _seed_recorded_content(
            database_engine,
            consultation_id,
            audio_key=audio_key,
            photo_key=photo_key,
            marker=marker,
        )

        correlation = _correlation("revoke")
        revoked_response = client.post(
            f"/consultations/{consultation_id}/consent/revoke",
            headers=_bearer(token, correlation_id=correlation),
        )
        assert revoked_response.status_code == 200, revoked_response.text
        assert revoked_response.headers.get("x-correlation-id") == correlation
        revoked = revoked_response.json()
        assert set(revoked) == CONSENT_KEYS
        assert revoked["id"] == record["id"]
        assert revoked["consultationId"] == consultation_id
        assert revoked["patientConsented"] is True
        assert revoked["clinicianConsented"] is True
        assert revoked["consentMethod"] == "mixed"
        assert revoked["declinedAt"] is None
        assert revoked["revokedAt"] is not None
        revoked_at = _parse_utc(revoked["revokedAt"])
        assert _parse_utc(revoked["createdAt"]) <= revoked_at

        # The recorded content is removed from the real object store.
        _assert_object_absent(minio_client, dependency_stack.bucket_audio, audio_key)
        _assert_object_absent(minio_client, dependency_stack.bucket_photos, photo_key)

        with database_engine.connect() as connection:
            consultation_row = connection.execute(
                text(
                    'SELECT status, "updatedAt", "followUpDate", "retentionExpiresAt" '
                    "FROM consultations WHERE id = :cid"
                ),
                {"cid": consultation_id},
            ).mappings().one()
            assert consultation_row["status"] == "deleted"
            assert consultation_row["updatedAt"] == revoked_at
            assert consultation_row["followUpDate"] is None
            assert consultation_row["retentionExpiresAt"] is not None

            link_row = connection.execute(
                text(
                    'SELECT "revokedAt", "expiresAt" FROM access_links '
                    'WHERE "consultationId" = :cid'
                ),
                {"cid": consultation_id},
            ).mappings().one()
            assert link_row["revokedAt"] == revoked_at

            consent_rows = _fetch_consent_rows(database_engine, consultation_id)
            assert len(consent_rows) == 1, "NFR-038 consent record must remain after revocation"
            assert consent_rows[0]["revokedAt"] == revoked_at

            recording_row = connection.execute(
                text('SELECT status FROM recordings WHERE "consultationId" = :cid'),
                {"cid": consultation_id},
            ).mappings().one()
            assert recording_row["status"] == "deleted"

            for sql in (
                'SELECT count(*) FROM transcript_segments WHERE "consultationId" = :cid',
                'SELECT count(*) FROM visit_summaries WHERE "consultationId" = :cid',
                'SELECT count(*) FROM explanations WHERE "consultationId" = :cid',
                'SELECT count(*) FROM messages WHERE "consultationId" = :cid',
                'SELECT count(*) FROM medicine_checks WHERE "consultationId" = :cid',
            ):
                assert connection.execute(
                    text(sql), {"cid": consultation_id}
                ).scalar_one() == 0, sql

            for table, identifier in (
                ("summary_items", f"item-{consultation_id}"),
                ("summary_sources", f"src-{consultation_id}"),
                ("explanation_statements", f"stmt-{consultation_id}"),
                ("explanation_citations", f"expc-{consultation_id}"),
                ("message_citations", f"msgc-{consultation_id}"),
            ):
                assert connection.execute(
                    text(f"SELECT count(*) FROM {table} WHERE id = :id"),
                    {"id": identifier},
                ).scalar_one() == 0, table

        events = _fetch_audit_events(database_engine, consultation_id)
        revoked_events = [event for event in events if event["action"] == "consent_revoked"]
        assert len(revoked_events) == 1, f"expected one consent_revoked event: {events}"
        revoked_event = revoked_events[0]
        assert revoked_event["actorRole"] == "patient"
        assert revoked_event["targetType"] == "consent"
        assert revoked_event["targetId"] == record["id"]
        assert revoked_event["occurredAt"] == revoked_at
        captured_events = [event for event in events if event["action"] == "consent_captured"]
        assert len(captured_events) == 1, "earlier consent_captured event must be retained"

        # Revocation closes the link and later actions return 410/409.
        correlation = _correlation("revoked-get-bearer")
        after_bearer = client.get(
            f"/consultations/{consultation_id}/consent",
            headers=_bearer(token, correlation_id=correlation),
        )
        _assert_error(after_bearer, status=410, correlation_id=correlation, code="gone")

        correlation = _correlation("revoked-get-session")
        after_session = client.get(
            f"/consultations/{consultation_id}/consent",
            headers=_session_headers(session_key, correlation_id=correlation),
        )
        _assert_error(after_session, status=410, correlation_id=correlation, code="gone")

        correlation = _correlation("revoked-revoke-bearer")
        revoke_bearer = client.post(
            f"/consultations/{consultation_id}/consent/revoke",
            headers=_bearer(token, correlation_id=correlation),
        )
        _assert_error(revoke_bearer, status=410, correlation_id=correlation, code="gone")

        correlation = _correlation("revoked-revoke-session")
        revoke_session = client.post(
            f"/consultations/{consultation_id}/consent/revoke",
            headers=_session_headers(session_key, correlation_id=correlation),
        )
        _assert_error(revoke_session, status=409, correlation_id=correlation, code="conflict")

        for label in ("revoked-patient", "revoked-clinician"):
            correlation = _correlation(label)
            if label == "revoked-patient":
                response = _patient(
                    client, consultation_id, session_key, correlation_id=correlation
                )
            else:
                response = _clinician(
                    client,
                    consultation_id,
                    session_key,
                    approved=True,
                    method="screen",
                    correlation_id=correlation,
                )
            _assert_error(response, status=409, correlation_id=correlation, code="conflict")

    # NFR-023: the PostgreSQL trigger rejects updates and deletes of audit rows.
    with pytest.raises(DBAPIError, match="append-only"), database_engine.begin() as connection:
        connection.execute(
            text('UPDATE audit_events SET "targetId" = \'tampered\' WHERE id = :id'),
            {"id": revoked_event["id"]},
        )
    with pytest.raises(DBAPIError, match="append-only"), database_engine.begin() as connection:
        connection.execute(
            text("DELETE FROM audit_events WHERE id = :id"),
            {"id": revoked_event["id"]},
        )
    with database_engine.connect() as connection:
        assert connection.execute(
            text('SELECT "targetId" FROM audit_events WHERE id = :id'),
            {"id": revoked_event["id"]},
        ).scalar_one() == record["id"]


def test_expired_link_returns_410_for_bearer_and_session(
    live_server: LiveServer, database_engine: Engine
) -> None:
    """NFR-021/C-008..C-011: an expired consultation link is unusable for reads or mutations."""
    session_key = _session_key()
    with httpx.Client(base_url=live_server.url, timeout=10) as client:
        _body, token, consultation_id = _start(client, session_key)
        assert _patient(client, consultation_id, session_key).status_code == 200
        expired_at = datetime.now(UTC) - timedelta(hours=1)
        with database_engine.begin() as connection:
            connection.execute(
                text(
                    'UPDATE access_links SET "expiresAt" = :expired '
                    'WHERE "consultationId" = :cid'
                ),
                {"expired": expired_at, "cid": consultation_id},
            )

        requests = [
            ("get-bearer", lambda corr: client.get(
                f"/consultations/{consultation_id}/consent",
                headers=_bearer(token, correlation_id=corr),
            )),
            ("get-session", lambda corr: client.get(
                f"/consultations/{consultation_id}/consent",
                headers=_session_headers(session_key, correlation_id=corr),
            )),
            ("patient-bearer", lambda corr: client.post(
                f"/consultations/{consultation_id}/consent/patient",
                headers=_bearer(token, correlation_id=corr),
            )),
            ("clinician-session", lambda corr: client.post(
                f"/consultations/{consultation_id}/consent/clinician",
                headers=_session_headers(session_key, correlation_id=corr),
                json={"approved": True, "method": "screen"},
            )),
            ("revoke-bearer", lambda corr: client.post(
                f"/consultations/{consultation_id}/consent/revoke",
                headers=_bearer(token, correlation_id=corr),
            )),
        ]
        for label, make_request in requests:
            correlation = _correlation(f"expired-{label}")
            _assert_error(
                make_request(correlation),
                status=410,
                correlation_id=correlation,
                code="gone",
            )

        # The expired link cannot be renewed by a fresh session; consent state was not mutated.
        rows = _fetch_consent_rows(database_engine, consultation_id)
        assert len(rows) == 1
        assert rows[0]["clinicianConsented"] is False
        assert rows[0]["revokedAt"] is None


def test_audit_log_hygiene_never_logs_secrets_or_patient_content(
    live_server: LiveServer, database_engine: Engine
) -> None:
    """NFR-015/NFR-020/NFR-023: application logs carry correlation IDs and no patient content."""
    session_key = f"SECRET_SESSION_KEY_{uuid.uuid4().hex}"
    body_marker = f"DO_NOT_LOG_PATIENT_TEXT_{uuid.uuid4().hex}"
    content_marker = f"TRANSCRIPT_SECRET_MARKER_{uuid.uuid4().hex}"
    object_marker = f"OBJECT_KEY_SECRET_{uuid.uuid4().hex}"
    correlation_ids = {
        "start": _correlation("log-start"),
        "get": _correlation("log-get"),
        "invalid": _correlation("log-invalid"),
        "patient": _correlation("log-patient"),
        "clinician": _correlation("log-clinician"),
        "revoke": _correlation("log-revoke"),
    }
    log_path = live_server.log_path
    start_offset = log_path.stat().st_size if log_path.exists() else 0

    with httpx.Client(base_url=live_server.url, timeout=10) as client:
        _body, token, consultation_id = _start(
            client, session_key, correlation_id=correlation_ids["start"]
        )
        get_response = client.get(
            f"/consultations/{consultation_id}/consent",
            headers=_bearer(token, correlation_id=correlation_ids["get"]),
        )
        assert get_response.status_code == 200
        invalid = client.post(
            f"/consultations/{consultation_id}/consent/clinician",
            headers=_session_headers(session_key, correlation_id=correlation_ids["invalid"]),
            json={
                "approved": True,
                "method": body_marker,
                "extra": content_marker,
            },
        )
        _assert_error(
            invalid,
            status=422,
            correlation_id=correlation_ids["invalid"],
            code="validation_error",
        )
        patient = _patient(
            client, consultation_id, session_key, correlation_id=correlation_ids["patient"]
        )
        assert patient.status_code == 200
        clinician = _clinician(
            client,
            consultation_id,
            session_key,
            approved=True,
            method="screen",
            correlation_id=correlation_ids["clinician"],
        )
        assert clinician.status_code == 200

        # Attach secret-named recorded content, then revoke so the deletion path is exercised.
        audio_key = f"audio/{consultation_id}/{object_marker}.webm"
        photo_key = f"photos/{consultation_id}/{object_marker}.jpg"
        _seed_recorded_content(
            database_engine,
            consultation_id,
            audio_key=audio_key,
            photo_key=photo_key,
            marker=content_marker,
        )
        revoke = client.post(
            f"/consultations/{consultation_id}/consent/revoke",
            headers=_bearer(token, correlation_id=correlation_ids["revoke"]),
        )
        assert revoke.status_code == 200

    log_text = log_path.read_text(encoding="utf-8")[start_offset:]
    for secret in (
        session_key,
        token,
        body_marker,
        content_marker,
        object_marker,
        "Bearer",
        "Authorization",
    ):
        assert secret not in log_text, f"sensitive value leaked into application logs: {secret!r}"

    events = []
    for line in log_text.splitlines():
        if line.startswith("{"):
            events.append(json.loads(line))
    request_events = [event for event in events if event.get("event") == "http_request"]
    assert request_events, f"no structured request logs found:\n{log_text}"
    observed_correlations = {
        event.get("correlation_id") for event in request_events
    }
    assert set(correlation_ids.values()) <= observed_correlations, (
        f"missing correlation IDs {set(correlation_ids.values()) - observed_correlations}"
    )
    observed_routes = {event.get("route") for event in request_events}
    for expected_route in (
        "/consultations/start",
        "/consultations/{consultationId}/consent",
        "/consultations/{consultationId}/consent/patient",
        "/consultations/{consultationId}/consent/clinician",
        "/consultations/{consultationId}/consent/revoke",
    ):
        assert expected_route in observed_routes, (
            f"expected route {expected_route} in logs: {observed_routes}"
        )
    for event in request_events:
        assert event.get("correlation_id"), event
        assert re.fullmatch(r"[0-9a-f]{32}", str(event["correlation_id"])) or str(
            event["correlation_id"]
        ).startswith("corr-phase1-"), event


def test_schema_migration_state_and_constraints(
    dependency_stack: GateStack, database_engine: Engine
) -> None:
    """The fresh database is at the initial migration head with all constraints active."""
    del dependency_stack
    inspector = inspect(database_engine)
    assert set(inspector.get_table_names()) == EXPECTED_TABLES
    with database_engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == (
            "0001_initial_schema"
        )
        trigger_count = connection.execute(
            text(
                "SELECT count(*) FROM pg_trigger WHERE tgname = 'audit_events_append_only' "
                "AND NOT tgisinternal"
            )
        ).scalar_one()
        assert trigger_count == 1
        function_count = connection.execute(
            text(
                "SELECT count(*) FROM pg_proc WHERE proname = "
                "'medclarity_audit_events_append_only'"
            )
        ).scalar_one()
        assert function_count == 1

    with pytest.raises(IntegrityError), database_engine.begin() as connection:
        connection.execute(
            text(
                'INSERT INTO consultations (id, status, "createdAt", "updatedAt", '
                '"followUpDate", "retentionExpiresAt") '
                "VALUES ('invalid-status', 'unknown', now(), now(), NULL, now())"
            )
        )
    with pytest.raises(IntegrityError), database_engine.begin() as connection:
        connection.execute(
            text(
                'INSERT INTO consultations (id, status, "createdAt", "updatedAt", '
                '"followUpDate", "retentionExpiresAt") '
                "VALUES ('invalid-consent-parent', 'consent_pending', now(), now(), NULL, now())"
            )
        )
        connection.execute(
            text(
                'INSERT INTO consent_records (id, "consultationId", "patientConsented", '
                '"clinicianConsented", "patientConsentedAt", "clinicianConsentedAt", '
                '"consentMethod", "declinedAt", "revokedAt", "createdAt") '
                "VALUES ('invalid-consent', 'invalid-consent-parent', true, false, now(), "
                "NULL, 'verbal', NULL, NULL, now())"
            )
        )
