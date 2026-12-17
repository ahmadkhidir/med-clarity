# Data Model

## Schema Overview

The model is consultation-centric and relational: a Consultation owns consent, at most one current recording, transcript segments, a visit summary, explanations, follow-up messages, medicine checks, and access links, while MedicineReference is shared reference data. The session store holds the consultation records and preferences, the read-only medicine reference store holds MedicineReference, the object store holds audio and photos by object key, and the audit store holds AuditEvent. Child records such as TranscriptSegment, Explanation, Message, MedicineCheck, and AccessLink carry consultationId for consultation-scoped reads, a deliberate denormalization; Preference is standalone with no foreign key.

## Entity Relationships

```mermaid
erDiagram
    CONSULTATION ||--o| CONSENT_RECORD : "has"
    CONSULTATION ||--o{ ACCESS_LINK : "grants"
    CONSULTATION ||--o| RECORDING : "captures"
    RECORDING ||--o{ TRANSCRIPT_SEGMENT : "yields"
    CONSULTATION ||--o{ TRANSCRIPT_SEGMENT : "contains"
    CONSULTATION ||--o| VISIT_SUMMARY : "summarizes"
    VISIT_SUMMARY ||--o{ SUMMARY_ITEM : "groups"
    SUMMARY_ITEM ||--o{ SUMMARY_SOURCE : "cites"
    TRANSCRIPT_SEGMENT ||--o{ SUMMARY_SOURCE : "supports"
    CONSULTATION ||--o{ EXPLANATION : "has"
    EXPLANATION ||--o{ EXPLANATION_STATEMENT : "contains"
    EXPLANATION_STATEMENT ||--o{ EXPLANATION_CITATION : "cites"
    TRANSCRIPT_SEGMENT |o--o{ EXPLANATION_CITATION : "supports"
    MEDICINE_REFERENCE |o--o{ EXPLANATION_CITATION : "supports"
    CONSULTATION ||--o{ MESSAGE : "contains"
    MESSAGE ||--o{ MESSAGE_CITATION : "cites"
    TRANSCRIPT_SEGMENT |o--o{ MESSAGE_CITATION : "supports"
    MEDICINE_REFERENCE |o--o{ MESSAGE_CITATION : "supports"
    CONSULTATION ||--o{ MEDICINE_CHECK : "has"
    MEDICINE_REFERENCE |o--o{ MEDICINE_CHECK : "matches"
    CONSULTATION |o--o{ AUDIT_EVENT : "audited by"
```

## Entities

### Consultation

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/consultation.schema.json",
  "title": "Consultation",
  "description": "Sensitive health data: one consultation and its lifecycle state.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous consultation identifier."
    },
    "status": {
      "type": "string",
      "enum": [
        "consent_pending",
        "recording",
        "processing",
        "ready",
        "failed",
        "deleted"
      ],
      "description": "Current stage of the consultation. `recording` also covers a rejected or no-usable-speech recording while a replacement is awaited; `processing` while a VisitSummary or Explanation is pending, including an explanation retry; `failed` when extraction fails after bounded retries, when explanation generation fails after bounded retries, or when another processing failure that can be retried occurs; `ready` when the summary is ready with no explanation required or the explanation is ready, and no later processing step is pending."
    },
    "createdAt": {
      "type": "string",
      "format": "date-time",
      "description": "Creation time (UTC)."
    },
    "updatedAt": {
      "type": "string",
      "format": "date-time",
      "description": "Last state change (UTC)."
    },
    "followUpDate": {
      "type": [
        "string",
        "null"
      ],
      "description": "Sensitive health data: follow-up date stated in the visit, or null.",
      "format": "date"
    },
    "retentionExpiresAt": {
      "type": "string",
      "format": "date-time",
      "description": "When the transcript, explanation, messages, medicine check fields, and access links are deleted, 14 days after the most recent accepted recording; accepting a replacement recording after a rejection starts the period again."
    }
  },
  "required": [
    "id",
    "status",
    "createdAt",
    "updatedAt",
    "followUpDate",
    "retentionExpiresAt"
  ],
  "additionalProperties": false
}
```

### ConsentRecord

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/consent-record.schema.json",
  "title": "ConsentRecord",
  "description": "Personal data: consent captured for one consultation from the patient and the clinician. Created when the patient confirms consent on the screen (initially screen), and becomes mixed when the clinician later approves after spoken consent; before the patient confirms, no ConsentRecord exists.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous consent record identifier."
    },
    "consultationId": {
      "type": "string",
      "description": "Reference to the Consultation this consent belongs to."
    },
    "patientConsented": {
      "type": "boolean",
      "description": "Whether the patient approved the recording."
    },
    "clinicianConsented": {
      "type": "boolean",
      "description": "Whether the clinician approved the recording."
    },
    "patientConsentedAt": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "description": "When the patient approved, or null."
    },
    "clinicianConsentedAt": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "description": "When the clinician approved, or null."
    },
    "consentMethod": {
      "type": "string",
      "enum": [
        "screen",
        "spoken",
        "mixed"
      ],
      "description": "How approval was captured; starts as screen when the patient confirms on the consent screen and becomes mixed when the clinician later approves after spoken consent."
    },
    "declinedAt": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "description": "When the clinician declined, or null."
    },
    "revokedAt": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "description": "When consent was revoked, or null."
    },
    "createdAt": {
      "type": "string",
      "format": "date-time",
      "description": "Creation time (UTC)."
    }
  },
  "required": [
    "id",
    "consultationId",
    "patientConsented",
    "clinicianConsented",
    "patientConsentedAt",
    "clinicianConsentedAt",
    "consentMethod",
    "declinedAt",
    "revokedAt",
    "createdAt"
  ],
  "additionalProperties": false
}
```

### AccessLink

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/access-link.schema.json",
  "title": "AccessLink",
  "description": "Personal data: a signed link that grants access to one consultation.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous access link identifier."
    },
    "consultationId": {
      "type": "string",
      "description": "Reference to the Consultation this link opens."
    },
    "tokenHash": {
      "type": "string",
      "description": "Personal data: hash of the signed consultation link token.",
      "maxLength": 128
    },
    "expiresAt": {
      "type": "string",
      "format": "date-time",
      "description": "End of the 14-day retention period."
    },
    "revokedAt": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "description": "When the link was revoked, or null."
    },
    "createdAt": {
      "type": "string",
      "format": "date-time",
      "description": "Creation time (UTC)."
    }
  },
  "required": [
    "id",
    "consultationId",
    "tokenHash",
    "expiresAt",
    "revokedAt",
    "createdAt"
  ],
  "additionalProperties": false
}
```

### Recording

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/recording.schema.json",
  "title": "Recording",
  "description": "Personal data: one consultation's current recording attempt and its processing state. A consultation holds at most one Recording; a rejected Recording is replaced by a retake or another upload, and the rejected audio is deleted.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous recording identifier."
    },
    "consultationId": {
      "type": "string",
      "description": "Reference to the Consultation this recording belongs to."
    },
    "objectKey": {
      "type": "string",
      "description": "Personal data: object storage key for the audio.",
      "maxLength": 256
    },
    "durationSeconds": {
      "type": "integer",
      "minimum": 0,
      "maximum": 600,
      "description": "Audio duration in seconds, capped at 600."
    },
    "mimeType": {
      "type": "string",
      "enum": [
        "audio/webm",
        "audio/mp4",
        "audio/mpeg",
        "audio/wav"
      ],
      "description": "Accepted audio format."
    },
    "sizeBytes": {
      "type": "integer",
      "minimum": 0,
      "maximum": 26214400,
      "description": "Audio size in bytes, capped at 25 MB."
    },
    "status": {
      "type": "string",
      "enum": [
        "uploaded",
        "accepted",
        "rejected",
        "transcribed",
        "deleted"
      ],
      "description": "Current state of the recording. An accepted recording becomes transcribed when segments are stored, or is marked rejected with reason no_speech when transcription finds no usable speech; a rejected recording can be replaced."
    },
    "rejectionReason": {
      "type": [
        "string",
        "null"
      ],
      "enum": [
        "microphone_denied",
        "no_speech",
        "too_long",
        "unsupported_format",
        "upload_failed",
        null
      ],
      "description": "Why the recording has status rejected, or null. Content validation failures and a transcription that finds no usable speech create a rejected Recording with the matching reason; transport or schema failures are rejected before a Recording is created. A rejected recording is not retryable for transcription."
    },
    "uploadedAt": {
      "type": "string",
      "format": "date-time",
      "description": "Upload time (UTC)."
    },
    "expiresAt": {
      "type": "string",
      "format": "date-time",
      "description": "When the audio object is deleted: 24 hours after the transcript is written, 24 hours after upload when transcription failed at the provider, or at rejection for a rejected recording."
    }
  },
  "required": [
    "id",
    "consultationId",
    "objectKey",
    "durationSeconds",
    "mimeType",
    "sizeBytes",
    "status",
    "rejectionReason",
    "uploadedAt",
    "expiresAt"
  ],
  "additionalProperties": false
}
```

### TranscriptSegment

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/transcript-segment.schema.json",
  "title": "TranscriptSegment",
  "description": "Sensitive health data: one speaker-labelled segment of the consultation transcript, carrying raw recognized words with an unclear marker when confidence is low or speakers overlap.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous segment identifier."
    },
    "consultationId": {
      "type": "string",
      "description": "Reference to the Consultation this segment belongs to."
    },
    "recordingId": {
      "type": "string",
      "description": "Reference to the Recording this segment came from."
    },
    "speaker": {
      "type": "string",
      "enum": [
        "clinician",
        "patient",
        "unclear"
      ],
      "description": "Speaker label for the segment; `unclear` when speakers overlap instead of assigning the segment to one speaker."
    },
    "startSeconds": {
      "type": "number",
      "minimum": 0,
      "maximum": 600,
      "description": "Start offset in seconds."
    },
    "endSeconds": {
      "type": "number",
      "minimum": 0,
      "maximum": 600,
      "description": "End offset in seconds."
    },
    "text": {
      "type": "string",
      "description": "Sensitive health data: raw words produced by speech recognition for this segment, without correction or filling in; empty when no words were recognized. Raw words on an unclear segment are displayed only with the unclear marker and are never quoted as fact.",
      "maxLength": 4000
    },
    "confidence": {
      "type": "number",
      "minimum": 0,
      "maximum": 1,
      "description": "Transcription confidence from 0 to 1; a value below 0.70 marks the segment unclear."
    },
    "unclear": {
      "type": "boolean",
      "description": "True when confidence is below 0.70 or speakers overlap; overlap also sets speaker to unclear regardless of confidence."
    },
    "createdAt": {
      "type": "string",
      "format": "date-time",
      "description": "Creation time (UTC)."
    }
  },
  "required": [
    "id",
    "consultationId",
    "recordingId",
    "speaker",
    "startSeconds",
    "endSeconds",
    "text",
    "confidence",
    "unclear",
    "createdAt"
  ],
  "additionalProperties": false
}
```

### VisitSummary

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/visit-summary.schema.json",
  "title": "VisitSummary",
  "description": "Sensitive health data: the five-section summary extracted from one consultation.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous summary identifier."
    },
    "consultationId": {
      "type": "string",
      "description": "Reference to the Consultation this summary belongs to."
    },
    "status": {
      "type": "string",
      "enum": [
        "pending",
        "ready",
        "failed"
      ],
      "description": "Extraction state: pending while queued or running, ready when extraction completes including an empty summary with no clinician instructions, failed after bounded automatic retries are exhausted. No partial summary is stored or published."
    },
    "createdAt": {
      "type": "string",
      "format": "date-time",
      "description": "Creation time (UTC)."
    },
    "updatedAt": {
      "type": "string",
      "format": "date-time",
      "description": "Last state change (UTC)."
    }
  },
  "required": [
    "id",
    "consultationId",
    "status",
    "createdAt",
    "updatedAt"
  ],
  "additionalProperties": false
}
```

### SummaryItem

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/summary-item.schema.json",
  "title": "SummaryItem",
  "description": "Sensitive health data: one item in a visit summary section. `text` is item content only; patient-visible labels and notes are driven by `flags`. `genericName` is set only for a medicine item matched to a MedicineReference entry.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous summary item identifier."
    },
    "summaryId": {
      "type": "string",
      "description": "Reference to the VisitSummary this item belongs to."
    },
    "section": {
      "type": "string",
      "enum": [
        "condition",
        "tests",
        "medicines",
        "follow_up",
        "warning_signs"
      ],
      "description": "Summary section."
    },
    "text": {
      "type": "string",
      "description": "Sensitive health data: item content only; patient-visible labels and notes are driven by flags. For a medicine item matched by brand name, the text keeps the spoken brand name. A dose supported only by unclear segments is omitted.",
      "maxLength": 2000
    },
    "position": {
      "type": "integer",
      "minimum": 0,
      "description": "Order inside the section."
    },
    "flags": {
      "type": "array",
      "items": {
        "type": "string",
        "enum": [
          "unconfirmed_dose",
          "corrected_instruction",
          "result_not_in_visit",
          "similar_medicine_name",
          "unverified_medicine"
        ]
      },
      "uniqueItems": true,
      "description": "Patient-visible states for this item; empty when none apply. Multiple flags may apply to one item."
    },
    "genericName": {
      "type": [
        "string",
        "null"
      ],
      "description": "Generic medicine name from the uniquely matched MedicineReference entry, set only for a medicine item matched to a reference entry, or null.",
      "maxLength": 200
    },
    "createdAt": {
      "type": "string",
      "format": "date-time",
      "description": "Creation time (UTC)."
    }
  },
  "required": [
    "id",
    "summaryId",
    "section",
    "text",
    "position",
    "flags",
    "genericName",
    "createdAt"
  ],
  "additionalProperties": false
}
```

### SummarySource

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/summary-source.schema.json",
  "title": "SummarySource",
  "description": "Sensitive health data: the transcript segment that supports one summary item; reference citations belong to ExplanationCitation and MessageCitation, not summary sources.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous source identifier."
    },
    "summaryItemId": {
      "type": "string",
      "description": "Reference to the SummaryItem this source supports."
    },
    "segmentId": {
      "type": "string",
      "description": "Reference to the TranscriptSegment quoted."
    },
    "quote": {
      "type": "string",
      "description": "Sensitive health data: quoted transcript text.",
      "maxLength": 2000
    }
  },
  "required": [
    "id",
    "summaryItemId",
    "segmentId",
    "quote"
  ],
  "additionalProperties": false
}
```

### MedicineReference

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/medicine-reference.schema.json",
  "title": "MedicineReference",
  "description": "Public medicine reference data for one medicine.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Stable reference identifier."
    },
    "genericName": {
      "type": "string",
      "description": "Generic medicine name."
    },
    "brandNames": {
      "type": "array",
      "items": {
        "type": "string"
      },
      "description": "Brand names listed for this medicine."
    },
    "strength": {
      "type": "string",
      "description": "Reference strength."
    },
    "form": {
      "type": "string",
      "description": "Dosage form."
    },
    "uses": {
      "type": "string",
      "description": "Reference text for what the medicine is used for.",
      "maxLength": 2000
    },
    "warnings": {
      "type": "array",
      "items": {
        "type": "string"
      },
      "description": "Reference warning statements."
    },
    "dose": {
      "type": "string",
      "description": "Reference dose text.",
      "maxLength": 1000
    },
    "source": {
      "type": "string",
      "enum": [
        "openFDA",
        "NEML 2020"
      ],
      "description": "Source of the reference record."
    },
    "sourceVersion": {
      "type": "string",
      "description": "Version of the source data."
    },
    "updatedAt": {
      "type": "string",
      "format": "date-time",
      "description": "Last refresh time (UTC)."
    }
  },
  "required": [
    "id",
    "genericName",
    "brandNames",
    "strength",
    "form",
    "uses",
    "warnings",
    "dose",
    "source",
    "sourceVersion",
    "updatedAt"
  ],
  "additionalProperties": false
}
```

### Explanation

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/explanation.schema.json",
  "title": "Explanation",
  "description": "Sensitive health data: one language version of a consultation explanation. One initial en-NG Explanation is created pending when a ready VisitSummary has at least one item; no Explanation is created or retained when the summary is ready with zero items (no clinician instructions). Other language versions are created on request and preserve citation identifiers and doses.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous explanation identifier."
    },
    "consultationId": {
      "type": "string",
      "description": "Reference to the Consultation this explanation belongs to."
    },
    "language": {
      "type": "string",
      "enum": [
        "en-NG",
        "pcm",
        "ha",
        "yo",
        "ig"
      ],
      "description": "One of the five supported languages; the initial explanation version is en-NG."
    },
    "status": {
      "type": "string",
      "enum": [
        "pending",
        "ready",
        "failed"
      ],
      "description": "Readiness state: pending from creation or Retry explanation until generation finishes, ready when the explanation is available, failed when no explanation could be produced after bounded automatic retries. A failed version keeps no statements, and no partial explanation is stored or published."
    },
    "createdAt": {
      "type": "string",
      "format": "date-time",
      "description": "Creation time (UTC)."
    },
    "updatedAt": {
      "type": "string",
      "format": "date-time",
      "description": "Last state change (UTC)."
    }
  },
  "required": [
    "id",
    "consultationId",
    "language",
    "status",
    "createdAt",
    "updatedAt"
  ],
  "additionalProperties": false
}
```

### ExplanationStatement

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/explanation-statement.schema.json",
  "title": "ExplanationStatement",
  "description": "Sensitive health data: one plain-language statement in an explanation. Statement text carries any flag-derived caveat, ambiguity wording, or incomplete-ending warning; citations carry the supporting sources.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous statement identifier."
    },
    "explanationId": {
      "type": "string",
      "description": "Reference to the Explanation this statement belongs to."
    },
    "section": {
      "type": "string",
      "enum": [
        "condition",
        "tests",
        "medicines",
        "follow_up",
        "warning_signs"
      ],
      "description": "Explanation section."
    },
    "text": {
      "type": "string",
      "description": "Sensitive health data: plain-language statement, including any fixed caveat, ambiguity, or incomplete-ending wording required by the summary flags it derives from.",
      "maxLength": 4000
    },
    "position": {
      "type": "integer",
      "minimum": 0,
      "description": "Order inside the section."
    },
    "createdAt": {
      "type": "string",
      "format": "date-time",
      "description": "Creation time (UTC)."
    }
  },
  "required": [
    "id",
    "explanationId",
    "section",
    "text",
    "position",
    "createdAt"
  ],
  "additionalProperties": false
}
```

### ExplanationCitation

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/explanation-citation.schema.json",
  "title": "ExplanationCitation",
  "description": "Sensitive health data: the transcript segment or reference field that supports one explanation statement. Exactly one of segmentId and medicineReferenceId is set; referenceField is set only with medicineReferenceId. A transcript citation quotes a stored segment's text verbatim at its start offset; a reference citation quotes one field of a matched MedicineReference and carries no timestamp.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous citation identifier."
    },
    "statementId": {
      "type": "string",
      "description": "Reference to the ExplanationStatement this citation supports."
    },
    "segmentId": {
      "type": [
        "string",
        "null"
      ],
      "description": "Reference to the TranscriptSegment quoted, or null when the source is a reference field. An unclear segment may be cited only for an intentionally ambiguous or unconfirmed statement."
    },
    "medicineReferenceId": {
      "type": [
        "string",
        "null"
      ],
      "description": "Reference to the MedicineReference used, or null when the source is a transcript segment. Only a MedicineReference uniquely matched to a medicine item in the visit summary may be cited."
    },
    "referenceField": {
      "type": [
        "string",
        "null"
      ],
      "enum": [
        "uses",
        "warnings",
        "dose",
        null
      ],
      "description": "Field of the MedicineReference used, or null for a transcript citation. warnings quotes one warning entry verbatim; dose is general medicine information and never fills a missing or unclear prescribed dose."
    },
    "quote": {
      "type": "string",
      "description": "Sensitive health data: quoted transcript text or reference field text. For a transcript citation it equals the cited segment's stored text verbatim; for a reference citation it equals the cited field text verbatim.",
      "maxLength": 2000
    },
    "quoteTranslation": {
      "type": [
        "string",
        "null"
      ],
      "description": "Sensitive health data: translated quote, or null.",
      "maxLength": 2000
    },
    "quoteLanguage": {
      "type": [
        "string",
        "null"
      ],
      "enum": [
        "en-NG",
        "pcm",
        "ha",
        "yo",
        "ig",
        null
      ],
      "description": "Language of the original quote, or null when the quote is a reference field."
    },
    "createdAt": {
      "type": "string",
      "format": "date-time",
      "description": "Creation time (UTC)."
    },
    "quoteStartSeconds": {
      "type": [
        "number",
        "null"
      ],
      "minimum": 0,
      "maximum": 600,
      "description": "Sensitive health data: start offset of the quoted segment in seconds, equal to the cited TranscriptSegment startSeconds for a transcript citation, or null for a reference field."
    }
  },
  "required": [
    "id",
    "statementId",
    "segmentId",
    "medicineReferenceId",
    "referenceField",
    "quote",
    "quoteTranslation",
    "quoteLanguage",
    "createdAt",
    "quoteStartSeconds"
  ],
  "additionalProperties": false
}
```

### Message

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/message.schema.json",
  "title": "Message",
  "description": "Sensitive health data: one patient question or agent reply in the consultation chat. Patient questions use kind question and null classification, reason, and nextStep. Agent replies map answerable to answer, out_of_scope to refusal, unclear to escalation, and emergency to emergency; every agent reply has a non-null reason, nextStep is null on an answer and non-null on refusal, escalation, and emergency replies, and emergency replies carry the configured emergency number in text and nextStep so cards remain available in conversation history.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous message identifier."
    },
    "consultationId": {
      "type": "string",
      "description": "Reference to the Consultation this message belongs to."
    },
    "role": {
      "type": "string",
      "enum": [
        "patient",
        "agent"
      ],
      "description": "Who sent the message."
    },
    "kind": {
      "type": "string",
      "enum": [
        "question",
        "answer",
        "refusal",
        "escalation",
        "emergency"
      ],
      "description": "Message type: question on patient messages; answer, refusal, escalation, or emergency on agent replies, mapped one-to-one from classification."
    },
    "text": {
      "type": "string",
      "description": "Sensitive health data: message text.",
      "maxLength": 4000
    },
    "language": {
      "type": "string",
      "enum": [
        "en-NG",
        "pcm",
        "ha",
        "yo",
        "ig"
      ],
      "description": "One of the five supported languages."
    },
    "classification": {
      "type": [
        "string",
        "null"
      ],
      "enum": [
        "answerable",
        "unclear",
        "out_of_scope",
        "emergency",
        null
      ],
      "description": "Agent reply classification: answerable maps to answer, out_of_scope to refusal, unclear to escalation, and emergency to emergency; null on patient questions."
    },
    "reason": {
      "type": [
        "string",
        "null"
      ],
      "description": "Non-null on every agent reply: why the agent classified the reply this way, or null on patient questions.",
      "maxLength": 1000
    },
    "nextStep": {
      "type": [
        "string",
        "null"
      ],
      "description": "What the patient should do next: non-null on refusal, escalation, and emergency replies, null on answers and patient questions.",
      "maxLength": 1000
    },
    "createdAt": {
      "type": "string",
      "format": "date-time",
      "description": "Creation time (UTC)."
    }
  },
  "required": [
    "id",
    "consultationId",
    "role",
    "kind",
    "text",
    "language",
    "classification",
    "reason",
    "nextStep",
    "createdAt"
  ],
  "additionalProperties": false
}
```

### MessageCitation

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/message-citation.schema.json",
  "title": "MessageCitation",
  "description": "Sensitive health data: the transcript segment or reference field that supports one agent reply. Exactly one of segmentId and medicineReferenceId is set; referenceField is set only with medicineReferenceId. A transcript citation quotes a same-consultation segment verbatim at its start offset and never uses an unclear segment as confirmed support; a reference citation quotes one field of a MedicineReference uniquely matched to a medicine named in the visit and carries no timestamp; refusal, escalation, and emergency replies carry no citations except a dose-not-stated escalation, which cites the clear transcript segment it quotes.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous message citation identifier."
    },
    "messageId": {
      "type": "string",
      "description": "Reference to the Message this citation supports."
    },
    "segmentId": {
      "type": [
        "string",
        "null"
      ],
      "description": "Reference to the TranscriptSegment quoted, or null when the source is a reference field."
    },
    "medicineReferenceId": {
      "type": [
        "string",
        "null"
      ],
      "description": "Reference to the MedicineReference used, or null when the source is a transcript segment."
    },
    "referenceField": {
      "type": [
        "string",
        "null"
      ],
      "enum": [
        "uses",
        "warnings",
        "dose",
        null
      ],
      "description": "Field of the MedicineReference used, or null for a transcript citation."
    },
    "quote": {
      "type": "string",
      "description": "Sensitive health data: quoted transcript text or reference field text, always in its original language; a transcript quote equals the cited segment's stored text verbatim and a reference quote equals the cited field text verbatim.",
      "maxLength": 2000
    },
    "quoteTranslation": {
      "type": [
        "string",
        "null"
      ],
      "description": "Sensitive health data: translated quote in the reply's language when it differs from the quote language, otherwise null.",
      "maxLength": 2000
    },
    "quoteLanguage": {
      "type": [
        "string",
        "null"
      ],
      "enum": [
        "en-NG",
        "pcm",
        "ha",
        "yo",
        "ig",
        null
      ],
      "description": "Language of the original transcript quote, or null when the quote is a reference field."
    },
    "createdAt": {
      "type": "string",
      "format": "date-time",
      "description": "Creation time (UTC)."
    },
    "quoteStartSeconds": {
      "type": [
        "number",
        "null"
      ],
      "minimum": 0,
      "maximum": 600,
      "description": "Sensitive health data: start offset of the quoted segment in seconds, equal to the cited TranscriptSegment startSeconds for a transcript citation, or null for a reference field."
    }
  },
  "required": [
    "id",
    "messageId",
    "segmentId",
    "medicineReferenceId",
    "referenceField",
    "quote",
    "quoteTranslation",
    "quoteLanguage",
    "createdAt",
    "quoteStartSeconds"
  ],
  "additionalProperties": false
}
```

### MedicineCheck

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/medicine-check.schema.json",
  "title": "MedicineCheck",
  "description": "Sensitive health data: a medicine check created from a prescription photo or manual entry, with the user's confirmation that the medicine belongs to this consultation.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous medicine check identifier."
    },
    "consultationId": {
      "type": "string",
      "description": "Reference to the Consultation this check belongs to."
    },
    "belongsToConsultation": {
      "type": "boolean",
      "description": "Whether the user confirmed the medicine belongs to this consultation; false or absent confirmation blocks confirmation and prevents storing another patient's medicine details."
    },
    "photoObjectKey": {
      "type": [
        "string",
        "null"
      ],
      "description": "Personal data: object storage key for the photo, or null for manual entry.",
      "maxLength": 256
    },
    "medicineName": {
      "type": "string",
      "description": "Sensitive health data: medicine name from the photo or manual entry.",
      "maxLength": 200
    },
    "strength": {
      "type": "string",
      "description": "Sensitive health data: strength from the photo or manual entry.",
      "maxLength": 100
    },
    "printedDose": {
      "type": "string",
      "description": "Sensitive health data: printed dose from the photo or manual entry.",
      "maxLength": 200
    },
    "confidence": {
      "type": [
        "number",
        "null"
      ],
      "minimum": 0,
      "maximum": 1,
      "description": "Model confidence from 0 to 1, or null for manual entry."
    },
    "status": {
      "type": "string",
      "enum": [
        "pending",
        "confirmed",
        "mismatch",
        "unverified"
      ],
      "description": "State of the medicine check. Rejected or unreadable photos and handwritten prescriptions are rejected with a validation response and no MedicineCheck is persisted; the user retakes or uses manual entry."
    },
    "medicineReferenceId": {
      "type": [
        "string",
        "null"
      ],
      "description": "Reference to the matched MedicineReference, or null."
    },
    "uploadedAt": {
      "type": "string",
      "format": "date-time",
      "description": "Upload time (UTC)."
    },
    "expiresAt": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "description": "When the photo is deleted, 24 hours after extraction, or null for manual entry."
    },
    "confirmedAt": {
      "type": [
        "string",
        "null"
      ],
      "format": "date-time",
      "description": "When the patient or health worker confirmed the fields, or null."
    }
  },
  "required": [
    "id",
    "consultationId",
    "belongsToConsultation",
    "photoObjectKey",
    "medicineName",
    "strength",
    "printedDose",
    "confidence",
    "status",
    "medicineReferenceId",
    "uploadedAt",
    "expiresAt",
    "confirmedAt"
  ],
  "additionalProperties": false
}
```

### Preference

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/preference.schema.json",
  "title": "Preference",
  "description": "Personal data: display and language preferences for one browser session.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous preference identifier."
    },
    "sessionKey": {
      "type": "string",
      "description": "Personal data: opaque browser session key generated and stored by the browser on first visit and sent in the X-Session-Key header for session-scoped operations; the server binds preferences and consultations created by this browser session to the key.",
      "maxLength": 128
    },
    "language": {
      "type": "string",
      "enum": [
        "en-NG",
        "pcm",
        "ha",
        "yo",
        "ig"
      ],
      "description": "One of the five supported languages."
    },
    "textSize": {
      "type": "string",
      "enum": [
        "default",
        "large",
        "xlarge"
      ],
      "description": "Base text size choice."
    },
    "highContrast": {
      "type": "boolean",
      "description": "Whether high contrast is on."
    },
    "autoplay": {
      "type": "boolean",
      "description": "Whether audio starts without a tap."
    },
    "reduceMotion": {
      "type": "boolean",
      "description": "Whether interface motion is reduced."
    },
    "updatedAt": {
      "type": "string",
      "format": "date-time",
      "description": "Last update time (UTC)."
    }
  },
  "required": [
    "id",
    "sessionKey",
    "language",
    "textSize",
    "highContrast",
    "autoplay",
    "reduceMotion",
    "updatedAt"
  ],
  "additionalProperties": false
}
```

### AuditEvent

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://medclarity.example/schema/audit-event.schema.json",
  "title": "AuditEvent",
  "description": "Personal data: one consent, access, deletion, or admin event in the audit log.",
  "type": "object",
  "properties": {
    "id": {
      "type": "string",
      "description": "Personal data: pseudonymous audit event identifier."
    },
    "consultationId": {
      "type": [
        "string",
        "null"
      ],
      "description": "Personal data: pseudonymous consultation identifier, or null for an access event before a consultation exists."
    },
    "actorRole": {
      "type": "string",
      "enum": [
        "patient",
        "clinician",
        "system",
        "admin"
      ],
      "description": "Role of the actor."
    },
    "action": {
      "type": "string",
      "enum": [
        "consent_captured",
        "consent_revoked",
        "link_access",
        "consultation_deleted",
        "admin_access"
      ],
      "description": "Action recorded."
    },
    "targetType": {
      "type": "string",
      "enum": [
        "consultation",
        "consent",
        "transcript",
        "photo",
        "preference"
      ],
      "description": "Type of the affected record."
    },
    "targetId": {
      "type": "string",
      "description": "Personal data: identifier of the affected record.",
      "maxLength": 128
    },
    "occurredAt": {
      "type": "string",
      "format": "date-time",
      "description": "Event time (UTC)."
    }
  },
  "required": [
    "id",
    "consultationId",
    "actorRole",
    "action",
    "targetType",
    "targetId",
    "occurredAt"
  ],
  "additionalProperties": false
}
```

