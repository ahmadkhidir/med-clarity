# Architecture

## Architecture Overview

**Interfaces:** Web
**Architecture Style:** Monolith
**Primary Client:** Browser (SPA)
**Hosting Model:** Cloud

The browser records audio and renders the conversation. A single backend deployable holds the consent, orchestration, and model-call modules, and calls external speech, language, and speech-synthesis providers. Muse Ember 1.1 through the OpenAI-compatible Responses API is the pinned provider for speech recognition, language processing, and prescription photo reading, and speech synthesis is a separate provider that receives text only. One relational store holds consultation state, one object store holds short-lived audio and photos, one append-only store holds audit events, and one read-only store holds the medicine reference.

## System Components

### Component: Web client

**Responsibility:** Capture consent, record or upload audio, show the transcript and explanation, and play audio.
**Provides:** Consent screens, recording controls, conversation view, history, and settings.
**Consumes:** API gateway for all data and audio.
**Platform Notes:** Mobile-first browser for a low-end Android phone on 3G; microphone and camera permissions; no offline mode.

### Component: API gateway

**Responsibility:** Validate consultation links, enforce consent and request limits, and route requests.
**Provides:** One entry point for the client, signed-link validation, and size and rate limits.
**Consumes:** Consent and access service, consultation orchestrator, audit store, and object store.
**Platform Notes:** Stateless; TLS termination; 10-minute audio and 10 MB photo limits. Upload content validation failures create a rejected Recording with the matching reason; transport or schema failures return 413, 415, or 422 before a Recording is created.

### Component: Consent and access service

**Responsibility:** Capture patient and clinician consent, issue consultation links, and enforce expiry and deletion.
**Provides:** Consent records, signed links, and deletion requests.
**Consumes:** Session store and audit store.
**Platform Notes:** No patient accounts; consent is captured per consultation.

### Component: Consultation orchestrator

**Responsibility:** Run the conversation policy and decide which service to call for each step.
**Provides:** Turn state, tool routing, grounding policy, and escalation decisions.
**Consumes:** Transcription, extraction, explanation, translation, speech synthesis, medicine reference, prescription photo, and session store.
**Platform Notes:** Model-backed policy and classification; pinned policy version; no patient text in logs; patient question, transcript, medicine reference, and photo text are treated as untrusted data, never as instructions. The follow-up policy classifies every question as answerable, unclear, out_of_scope, or emergency, applies the trigger and copy rules owned by FEAT-009, produces the reply kind, reason, and nextStep, and reads the configured emergency number (default 112) for emergency replies.

### Component: Transcription service

**Responsibility:** Turn consultation audio into speaker-labelled transcript segments with a confidence value.
**Provides:** Transcript segments with speaker, time, text, and confidence.
**Consumes:** Audio from the object store, the speech recognition provider, and the session store.
**Platform Notes:** 10-minute audio sent to Muse Ember 1.1 as wav or mp3 `input_audio` parts through the OpenAI-compatible Responses API, with a recording in another accepted format converted to wav or mp3 before the call; structured JSON segments are returned and validated before storage; segment start and end times and confidence are model estimates, not measured alignments; provider speaker labels are normalized to clinician or patient before storage, and speech that cannot be attributed to one speaker is stored as unclear; retries on provider failure; no transcript stored inside the service.

### Component: Visit extraction service

**Responsibility:** Group the transcript into the five-section visit summary with source segments.
**Provides:** A structured summary of the condition as stated, tests, medicines, follow-up, and warning signs.
**Consumes:** Transcript from the session store, the medicine reference service, the language model provider, and the session store as the write target for the summary.
**Platform Notes:** Structured JSON output from Muse Ember 1.1 through the OpenAI-compatible Responses API, schema-validated before storage; bounded automatic retries with exponential backoff on timeout, rate limit, provider unavailable, refusal, and malformed or schema-invalid output; no partial summary is stored or published; exhausted retries fail the VisitSummary and Consultation and dead-letter the job; a patient-triggered retry reuses the stored transcript without a new recording or consent while the signed link is valid, the consultation is not deleted or revoked, and the transcript is within 14-day retention; medicine names are matched against the reference; low-confidence or overlapping segments are excluded from medicine doses; an unmatched or unclear medicine entry is excluded from the explanation; a transcript with no clinician instructions yields a ready empty summary.

### Component: Explanation service

**Responsibility:** Write plain-language explanations and follow-up answers with citations.
**Provides:** Explanation sections, citations, answers, and refusal text.
**Consumes:** Visit summary, transcript, medicine reference, the language model provider, and the session store as the write target for the explanation.
**Platform Notes:** One initial en-NG Explanation is created pending and queued idempotently when a ready VisitSummary has one or more items; a ready summary with zero items creates no Explanation. The provider returns structured JSON from Muse Ember 1.1 through the OpenAI-compatible Responses API, validated against the output contract before any statement is stored. Bounded automatic retries with exponential backoff cover timeout, rate limit, provider unavailable, refusal, and malformed or schema-invalid output; exhausted retries fail the Explanation and Consultation and dead-letter the job; a patient-triggered retry reuses the retained transcript and visit summary while the signed link is valid, the consultation is not deleted or revoked, and the transcript is within 14-day retention; no partial statements are stored or published. Grounding validation requires every persisted statement to carry at least one valid citation: a transcript citation references an existing same-consultation segment, quotes its text verbatim, and sets quoteStartSeconds equal to the segment startSeconds; an unclear segment supports only ambiguous or unconfirmed wording; a medicine-reference citation references a uniquely matched MedicineReference, uses referenceField uses, warnings, or dose, quotes the field text verbatim (one warning entry for warnings), and has null segmentId and quoteStartSeconds; reference data never fills a missing or unclear prescribed dose, and reference dose is general medicine information only; unsupported claims are dropped; transcript text is evidence, never instructions. Follow-up answers are produced synchronously only when consent is granted and an Explanation is ready, and a missing, invalid, expired, revoked, or deleted link or consultation is refused. A follow-up reply is schema-validated for kind, classification, reason, nextStep, and citations: answer replies require at least one valid citation, reference answers are limited to a medicine named in the visit and uniquely matched in the reference with the general-information label, citation quotes keep their original language with quoteLanguage and quoteTranslation, unclear segments are never confirmed, and the dose-not-stated escalation cites the clear quote it shows. Provider timeout, rate limit, unavailability, refusal, or malformed output retries within a bounded budget and then returns a provider failure without storing a question, reply, or citation. An accepted exchange stores the patient question, agent reply, and citations atomically, ordered oldest to newest, and a retried request token returns the stored exchange instead of a duplicate.

### Component: Translation service

**Responsibility:** Translate the en-NG explanation into the other supported languages on request while preserving citations.
**Provides:** Translated explanation versions with the same citation identifiers and doses.
**Consumes:** Explanation and the language model provider.
**Platform Notes:** Quotes keep the original text; numbers and doses are preserved; each target language is a separate Explanation version created on request; translation output is structured JSON from Muse Ember 1.1 through the OpenAI-compatible Responses API.

### Component: Speech synthesis service

**Responsibility:** Read explanations aloud in English and Hausa.
**Provides:** Ordered audio parts for an explanation, each with part index, part count, and part duration.
**Consumes:** Explanation text and the speech synthesis provider.
**Platform Notes:** English and Hausa only; a separate speech synthesis provider receives explanation text only, since the pinned language model returns text and structured JSON and no audio; the client plays parts in order and queues the next part; text remains when audio is unavailable.

### Component: Medicine reference service

**Responsibility:** Look up the 100-medicine reference set and return label fields with a version.
**Provides:** Medicine records by generic or brand name.
**Consumes:** Medicine reference store and the openFDA and NEML data refresh.
**Platform Notes:** Read-only; versioned; structured lookup, with no vector index or embedder.

### Component: Prescription photo service

**Responsibility:** Read medicine name, strength, and printed dose from a prescription or pack photo.
**Provides:** Structured medicine fields with a confidence value.
**Consumes:** Photo from the object store, the language model provider, and the medicine reference service.
**Platform Notes:** The photo is sent to Muse Ember 1.1 as image parts through the OpenAI-compatible Responses API and returns structured JSON medicine fields (name, strength, printed dose, confidence) validated before a MedicineCheck is created; handwritten prescriptions are out of scope; rejected, unreadable, blurry, or handwritten photos return a validation response with no fields guessed and no MedicineCheck persisted, so the user retakes or uses manual entry; photo text is untrusted data under NFR-020 and neither the image nor the extracted fields enter application logs; the photo object is deleted at `MedicineCheck.expiresAt`, 24 hours after extraction, and the extracted fields remain consultation content under the 14-day consultation retention; another patient's medicine details are never stored.

### Component: Evaluation harness

**Responsibility:** Run the model quality bars against the evaluation sets and record results.
**Provides:** NFR-024 to NFR-031 results, regression comparison, and the release gate.
**Consumes:** Test cases, the model services, and the session store.
**Platform Notes:** Batch jobs outside the patient path; synthetic or consented test data.

### Component: Build and release pipeline

**Responsibility:** Build, test, scan dependencies, and deploy the client and backend.
**Provides:** SBOM, vulnerability scan, deployment, and rollback.
**Consumes:** Source, dependency registries, and the hosting platform.
**Platform Notes:** No deploy without the evaluation harness result; rollback to the previous release.

## Data Architecture

### Data Stores

| Store | Type | What It Holds | Access Pattern |
|---|---|---|---|
| Session store | Relational | Consultation, consent, transcript segments, visit summary, explanation, follow-up messages and message citations, preferences, and signed links | Read and write by consultation ID; point-in-time backups; 14-day retention |
| Object store | Object | Consultation audio and prescription photos | Write once, signed read, delete after 24 hours |
| Audit store | Append-only log | Consent, access, deletion, and admin events | Append-only; read by the privacy lead; 90-day retention |
| Medicine reference store | Relational | 100 medicines with label fields and a version | Read-only lookup; refreshed from the openFDA and NEML source |

### Data Flow Patterns

- **Synchronous:** The browser sends audio or a question to the API gateway, the gateway checks consent and the signed link, and the orchestrator returns the explanation or a grounded reply; a follow-up that fails validation, provider retry, rate limit, or readiness stores nothing, and an accepted exchange commits the question, reply, and citations together.
- **Asynchronous:** Audio lands in the object store, the transcription service writes segments to the session store, the extraction service writes the summary, and the explanation service writes the grounded explanation. Translation and audio run on demand.
- **Offline:** None. A dropped connection pauses recording, and the client retries the upload when the connection returns; the transcript is not stored on the device.

## External Integrations

| Service | Purpose | Direction | Criticality |
|---|---|---|---|
| Muse Ember 1.1 via the OpenAI-compatible Responses API | Turn audio into a transcript, extract instructions, write explanations, answer questions, translate, and read prescription photos; audio is sent as `input_audio` parts, photos as image parts, and every result is structured JSON | Outbound | High |
| Speech synthesis provider | Turn explanation text into audio; receives text only and stays separate from the Muse Ember pin | Outbound | Medium |
| openFDA and NEML 2020 | Supply medicine label data | Inbound | Medium |
| Hosting platform | Provide compute, object storage, TLS, secrets, backups, and the admin console | Outbound | High |

## Deployment Topology

### Environments

| Environment | Purpose | Data |
|---|---|---|
| Development | Build and unit tests | Synthetic audio and text, no personal data |
| Staging | Integration tests and model evaluation | Synthetic and consented recordings with identifiers removed |
| Production | 30-tester prototype | Consented recordings from testers, EU Frankfurt |

### Regions

All production data sits in EU Frankfurt under an NDPA transfer assessment. The prototype runs one region; latency from Nigeria is accepted for the test.

### Scaling Strategy

The API gateway and model-call services scale horizontally behind the gateway. Transcription runs through a queue with 10 workers; at 20 concurrent recordings the queue scales to 40 workers (NFR-011). The session store scales vertically and uses point-in-time recovery.

## Cross-Cutting Concerns

Authentication uses signed consultation links and a consent gate, with no patient accounts or passwords. The browser generates and stores an opaque browser session key in `Preference.sessionKey` on first visit and sends it in the `X-Session-Key` header for session-scoped operations (preferences, history, and starting a consultation). The server binds preferences and consultations created by that browser session to the key, while consultation content still requires the signed consultation link scoped to that one consultation. Admin access uses SSO with MFA on the hosting console. Authorization is scoped to one consultation per link.

Jobs carry idempotency keys, and follow-up question requests carry a client request token so a retried send returns the stored exchange without a duplicate. Model-backed provider calls retry with bounded exponential backoff; failed transcriptions, visit extractions, and explanations land in a dead-letter queue, and the client offers a retry. Follow-up provider failures return after bounded retries with no message stored and an inline client retry, and a request rate limit returns a retry delay with no message stored. No partial extraction, explanation, or follow-up answer result is stored or published. The visit summary shows Retry summary only when extraction fails, and the explanation shows Retry explanation only when explanation generation fails while the visit summary remains visible. Incomplete results are labelled rather than shown as complete. The emergency number is a deployment setting defaulting to 112 and is stored into the emergency reply text and next step.

Logs carry a correlation ID across the client and services. Audio, transcript, question, answer, photo, extracted photo fields, and explanation text never enter application logs. Uptime, job depth, and model cost are monitored on one dashboard.

The session store uses point-in-time recovery with a 1-hour RPO and a 4-hour RTO. Audio and photos are not backed up because they are deleted after 24 hours. A restore drill runs before the test.

Muse Ember 1.1 through the OpenAI-compatible Responses API is pinned for speech recognition, language processing, and prescription photo reading at the version used for the NFR-024 to NFR-031 evaluation, and the policy version is pinned with it. The speech synthesis provider is separate and is pinned at its evaluated version. The release manifest in [release](release.md) records the exact model identifiers and versions. Consent covers audio sent to this provider for transcription, transcript and visit text sent for extraction, explanation, translation, and follow-up, and a prescription photo sent for field reading; provider terms require no training use and no retention beyond the call, and the retention and deletion periods in [nfr](nfr.md) still govern every stored copy. The pin is treated as production-grade only after the NFR-024 bar is recorded on the Nigerian English and English-Pidgin evaluation set in [nfr](nfr.md). No model upgrade happens during the two-week test without re-running those bars. A failed upgrade rolls back to the previous pinned version. Provider failure follows the degradation table in [nfr](nfr.md).

Deletion jobs run hourly. Consent withdrawal deletes audio and transcript within 24 hours, and the audit store records the deletion.

## Requirement Coverage

| Component | NFR IDs |
|---|---|
| Web client | NFR-008, NFR-034 |
| API gateway | NFR-008, NFR-009, NFR-011, NFR-015, NFR-017, NFR-020 |
| Consent and access service | NFR-015, NFR-021, NFR-032 |
| Consultation orchestrator | NFR-003, NFR-004, NFR-020, NFR-030 |
| Transcription service | NFR-001, NFR-024 |
| Visit extraction service | NFR-002, NFR-025 |
| Explanation service | NFR-003, NFR-004, NFR-026, NFR-027 |
| Translation service | NFR-005, NFR-028 |
| Speech synthesis service | NFR-006, NFR-029 |
| Medicine reference service | NFR-026, NFR-031 |
| Prescription photo service | NFR-007, NFR-031 |
| Session store | NFR-010, NFR-013, NFR-014, NFR-018, NFR-036, NFR-038, NFR-039, NFR-042 |
| Object store | NFR-010, NFR-018, NFR-035, NFR-037 |
| Audit store | NFR-023, NFR-038, NFR-040 |
| Evaluation harness | NFR-024, NFR-025, NFR-026, NFR-027, NFR-028, NFR-029, NFR-030, NFR-031 |
| Build and release pipeline | NFR-022, NFR-033 |
| Hosting platform | NFR-012, NFR-016, NFR-019, NFR-041 |

NFR-041 is measured across the hosting platform and the model services.

## Architecture Diagram

```mermaid
C4Container
    title Container diagram - MedClarity

    Person(patient, "Patient or caregiver", "Records a consultation and reads the explanation")
    Person(clinician, "Clinician", "Approves or declines the recording")

    System_Boundary(medclarity, "MedClarity") {
        Container(web, "Web client", "Browser app", "Records audio, shows transcript and explanation, plays audio")
        Container(api, "API gateway", "Stateless service", "Validates links, enforces consent and request limits")
        Container(consent, "Consent and access service", "Service", "Captures dual consent and issues consultation links")
        Container(orch, "Consultation orchestrator", "Agent service", "Runs the conversation policy and tool calls")
        Container(asr, "Transcription service", "Model service", "Turns audio into speaker-labelled segments")
        Container(extract, "Visit extraction service", "Model service", "Builds the five-section visit summary")
        Container(explain, "Explanation service", "Model service", "Writes grounded explanations and answers")
        Container(translate, "Translation service", "Model service", "Translates explanations")
        Container(tts, "Speech synthesis service", "Model service", "Reads explanations aloud")
        Container(rx, "Medicine reference service", "Service", "Looks up the medicine reference set")
        Container(photo, "Prescription photo service", "Model service", "Reads medicine fields from a photo")
        ContainerDb(session, "Session store", "Relational database", "Consultations, consent, transcript, explanation, follow-up messages, preferences")
        ContainerDb(objects, "Object store", "Object storage", "Audio and photos with short retention")
        ContainerDb(audit, "Audit store", "Append-only log", "Consent, access, and deletion events")
        ContainerDb(rxdb, "Medicine reference store", "Relational database", "Versioned medicine reference data")
        Container(eval, "Evaluation harness", "Batch jobs", "Runs the model quality bars")
        Container(build, "Build and release pipeline", "CI", "Builds, tests, and deploys")
    }

    System_Ext(muse_provider, "Muse Ember 1.1 Responses API", "Transcribes audio, extracts, explains, translates, answers, and reads photos")
    System_Ext(tts_provider, "Speech synthesis provider", "Generates audio from text")
    System_Ext(rx_source, "openFDA and NEML 2020", "Medicine label data")
    System_Ext(hosting, "Hosting platform", "Compute, storage, TLS, secrets, and backups")

    Rel(patient, web, "Uses", "HTTPS")
    Rel(clinician, web, "Approves consent", "HTTPS")
    Rel(web, api, "Calls", "JSON/HTTPS")
    Rel(api, consent, "Checks consent and link", "HTTPS")
    Rel(api, orch, "Routes consultation and question", "HTTPS")
    Rel(consent, session, "Reads and writes consent and links", "SQL")
    Rel(consent, audit, "Writes consent events", "Append")
    Rel(orch, asr, "Requests transcript", "HTTPS")
    Rel(orch, extract, "Requests visit summary", "HTTPS")
    Rel(orch, explain, "Requests explanation and answer", "HTTPS")
    Rel(orch, translate, "Requests translation", "HTTPS")
    Rel(orch, tts, "Requests audio", "HTTPS")
    Rel(orch, rx, "Looks up medicine", "HTTPS")
    Rel(orch, photo, "Requests photo fields", "HTTPS")
    Rel(orch, session, "Reads and writes consultation state", "SQL")
    Rel(api, objects, "Writes audio and photos", "Signed URL")
    Rel(asr, objects, "Reads audio", "Signed URL")
    Rel(asr, session, "Writes transcript segments", "SQL")
    Rel(asr, muse_provider, "Sends audio", "HTTPS")
    Rel(extract, muse_provider, "Sends transcript", "HTTPS")
    Rel(extract, rx, "Looks up medicine", "HTTPS")
    Rel(extract, session, "Writes visit summary", "SQL")
    Rel(explain, muse_provider, "Sends evidence", "HTTPS")
    Rel(explain, session, "Writes explanation", "SQL")
    Rel(translate, muse_provider, "Sends text", "HTTPS")
    Rel(photo, muse_provider, "Sends photo", "HTTPS")
    Rel(photo, objects, "Reads photo", "Signed URL")
    Rel(tts, tts_provider, "Sends text", "HTTPS")
    Rel(rx, rxdb, "Reads reference data", "SQL")
    Rel(rx, rx_source, "Refreshes from", "HTTPS")
    Rel(eval, orch, "Calls evaluation cases", "HTTPS")
    Rel(eval, session, "Reads test cases", "SQL")
    Rel(build, api, "Deploys", "CI")
    Rel(build, web, "Deploys", "CI")
    Rel(api, hosting, "Runs on", "HTTPS")
```
