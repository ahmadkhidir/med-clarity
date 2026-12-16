# Contracts

The frozen boundaries between parties: client and server, service and service, producer and consumer,
package and its consumers. `docs/MedClarity/` owns the specification and its entities; this directory
owns the wire shape — methods, paths, auth, status codes, error payloads, and guarantees.

One interface, one file, named `C-###-<slug>.<ext>`. The format is the profile for that surface. This
directory carries only the surfaces this product ships; a surface the product does not declare has no
row, no folder, and no tooling here. `AGENTS.md` carries the profile rules, the lifecycle, and the
conformance commands for those surfaces.

| Surface | Profile | Files |
|---|---|---|
| HTTP / JSON | OpenAPI 3.1 (`api/openapi.yaml`, path files in `api/paths/`) | 28 interface files `C-001`–`C-028` under `api/paths/` |

`schemas/<Entity>.json` holds the entity schemas emitted from `docs/MedClarity/schema.md`. They are
generated: regenerate with `scaffold.mjs entities --emit` and never edit one by hand.

## Contract index

| ID | Interface | Boundary | Entities | File |
|---|---|---|---|---|
| C-001 | GET `/health` — API gateway health | Web client / operations → API gateway | — | [C-001-health.yaml](api/paths/C-001-health.yaml) |
| C-002 | GET `/preferences` — read session preferences | Web client → API gateway | Preference | [C-002-read-preferences.yaml](api/paths/C-002-read-preferences.yaml) |
| C-003 | PUT `/preferences/current` — save session preferences | Web client → API gateway | Preference | [C-003-save-preferences.yaml](api/paths/C-003-save-preferences.yaml) |
| C-004 | POST `/consultations/start` — start a consultation and issue signed link | Web client → API gateway | Consultation, AccessLink | [C-004-start-consultation.yaml](api/paths/C-004-start-consultation.yaml) |
| C-005 | GET `/consultations` — list saved consultations | Web client → API gateway | Consultation, VisitSummary, SummaryItem | [C-005-list-consultations.yaml](api/paths/C-005-list-consultations.yaml) |
| C-006 | GET `/consultations/{consultationId}` — read consultation state | Web client → API gateway | Consultation | [C-006-get-consultation.yaml](api/paths/C-006-get-consultation.yaml) |
| C-007 | DELETE `/consultations/{consultationId}/content` — delete a consultation | Web client → API gateway | Consultation, AuditEvent | [C-007-delete-consultation.yaml](api/paths/C-007-delete-consultation.yaml) |
| C-008 | GET `/consultations/{consultationId}/consent` — read consent record | Web client → API gateway | ConsentRecord | [C-008-get-consent.yaml](api/paths/C-008-get-consent.yaml) |
| C-009 | POST `/consultations/{consultationId}/consent/patient` — capture patient consent | Web client → API gateway | ConsentRecord | [C-009-capture-patient-consent.yaml](api/paths/C-009-capture-patient-consent.yaml) |
| C-010 | POST `/consultations/{consultationId}/consent/clinician` — capture clinician approval or decline | Web client → API gateway | ConsentRecord, AuditEvent | [C-010-capture-clinician-consent.yaml](api/paths/C-010-capture-clinician-consent.yaml) |
| C-011 | POST `/consultations/{consultationId}/consent/revoke` — revoke consent | Web client → API gateway | ConsentRecord, Consultation, AccessLink, AuditEvent | [C-011-revoke-consent.yaml](api/paths/C-011-revoke-consent.yaml) |
| C-012 | POST `/consultations/{consultationId}/recording` — upload consultation audio | Web client → API gateway | Recording, Consultation | [C-012-upload-recording.yaml](api/paths/C-012-upload-recording.yaml) |
| C-013 | GET `/consultations/{consultationId}/recording/status` — read recording status | Web client → API gateway | Recording | [C-013-get-recording-status.yaml](api/paths/C-013-get-recording-status.yaml) |
| C-014 | GET `/consultations/{consultationId}/recording/audio` — stream consultation audio | Web client → API gateway | Recording | [C-014-get-recording-audio.yaml](api/paths/C-014-get-recording-audio.yaml) |
| C-015 | GET `/consultations/{consultationId}/transcript` — read speaker-labelled transcript | Web client → API gateway | TranscriptSegment | [C-015-get-transcript.yaml](api/paths/C-015-get-transcript.yaml) |
| C-016 | POST `/consultations/{consultationId}/transcription/retry` — retry transcription | Web client → API gateway | Consultation, Recording, TranscriptSegment | [C-016-retry-transcription.yaml](api/paths/C-016-retry-transcription.yaml) |
| C-017 | GET `/consultations/{consultationId}/summary` — read visit summary with sources | Web client → API gateway | VisitSummary, SummaryItem, SummarySource | [C-017-get-summary.yaml](api/paths/C-017-get-summary.yaml) |
| C-018 | GET `/consultations/{consultationId}/explanation` — read grounded explanation | Web client → API gateway | Explanation, ExplanationStatement, ExplanationCitation | [C-018-get-explanation.yaml](api/paths/C-018-get-explanation.yaml) |
| C-019 | POST `/consultations/{consultationId}/explanation/translations` — translate explanation | Web client → API gateway | Explanation, ExplanationStatement, ExplanationCitation | [C-019-translate-explanation.yaml](api/paths/C-019-translate-explanation.yaml) |
| C-020 | POST `/consultations/{consultationId}/explanation/retry` — retry explanation generation | Web client → API gateway | Consultation, Explanation | [C-020-retry-explanation.yaml](api/paths/C-020-retry-explanation.yaml) |
| C-021 | POST `/consultations/{consultationId}/explanation/audio` — fetch spoken explanation audio | Web client → API gateway | Explanation | [C-021-get-explanation-audio.yaml](api/paths/C-021-get-explanation-audio.yaml) |
| C-022 | GET `/consultations/{consultationId}/conversation` — read follow-up conversation | Web client → API gateway | Message, MessageCitation | [C-022-get-conversation.yaml](api/paths/C-022-get-conversation.yaml) |
| C-023 | POST `/consultations/{consultationId}/messages` — ask a follow-up question | Web client → API gateway | Message, MessageCitation | [C-023-ask-follow-up.yaml](api/paths/C-023-ask-follow-up.yaml) |
| C-024 | GET `/consultations/{consultationId}/medicine-checks` — list medicine checks | Web client → API gateway | MedicineCheck | [C-024-list-medicine-checks.yaml](api/paths/C-024-list-medicine-checks.yaml) |
| C-025 | POST `/consultations/{consultationId}/medicine-checks/photo` — read a prescription photo | Web client → API gateway | MedicineCheck, MedicineReference | [C-025-check-prescription-photo.yaml](api/paths/C-025-check-prescription-photo.yaml) |
| C-026 | POST `/consultations/{consultationId}/medicine-checks/manual` — create a manual medicine check | Web client → API gateway | MedicineCheck, MedicineReference | [C-026-create-manual-medicine-check.yaml](api/paths/C-026-create-manual-medicine-check.yaml) |
| C-027 | POST `/consultations/{consultationId}/medicine-checks/{medicineCheckId}/confirm` — confirm a medicine check | Web client → API gateway | MedicineCheck, MedicineReference | [C-027-confirm-medicine-check.yaml](api/paths/C-027-confirm-medicine-check.yaml) |
| C-028 | POST `/consultations/{consultationId}/summary/retry` — retry visit summary extraction | Web client → API gateway | Consultation, VisitSummary, TranscriptSegment | [C-028-retry-summary.yaml](api/paths/C-028-retry-summary.yaml) |
