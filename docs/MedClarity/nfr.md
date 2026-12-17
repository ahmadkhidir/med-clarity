# Non-Functional Requirements

## NFR Overview

> This document states the quality levels the product must meet. The levels are requirements; achieving them is the implementer's decision.

Availability, performance, security, privacy, accessibility, and model quality are in scope. Horizontal autoscaling and offline use are waived because the prototype runs one region for 30 testers, and the browser requires a connection to record and explain. The monthly cost ceiling is $10.

## Performance & Scalability

| ID | Operation class | Metric | Target (p50 / p95 / p99) | Load assumption |
|---|---|---|---|---|
| NFR-001 | Consultation upload and transcription | Time from recording stop to transcript ready | 45 s / 120 s / 180 s | 10 concurrent 10-minute recordings on a 3G upload |
| NFR-002 | Visit summary extraction | Time from transcript ready to summary ready | 5 s / 12 s / 20 s | 10 concurrent transcripts of 10 minutes |
| NFR-003 | Explanation first render | Time from summary ready to explanation visible | 4 s / 10 s / 15 s | 10 concurrent explanations |
| NFR-004 | Follow-up answer | Time from question sent to answer visible | 3 s / 8 s / 12 s | 20 concurrent questions |
| NFR-005 | Translation | Time from language choice to translated explanation visible | 3 s / 8 s / 12 s | 10 concurrent translations |
| NFR-006 | Audio generation | Time from play to audio start | 4 s / 10 s / 15 s | 10 concurrent audio requests |
| NFR-007 | Prescription photo extraction | Time from photo upload to fields visible | 3 s / 8 s / 12 s | 5 concurrent photos |
| NFR-008 | First page load | Time to interactive on a 3G connection | 2 s / 5 s / 8 s | 30 testers on a mid-range Android phone |

| ID | Capacity | Target |
|---|---|---|
| NFR-009 | Peak concurrency | 10 concurrent recordings without degradation |
| NFR-010 | Data volume | 5 GB at launch, 2x over 12 months |
| NFR-011 | Scaling trigger | 20 concurrent recordings, scale to 40 |

## Availability & Reliability

| ID | Availability target | Monthly error budget | Measurement |
|---|---|---|---|
| NFR-012 | 99.0% during scheduled test windows | 7 h 12 min | Uptime check every 5 minutes, monthly report |

| ID | Objective | Target |
|---|---|---|
| NFR-013 | RTO | 4 hours |
| NFR-014 | RPO | 1 hour |

**Degradation:**

| Failure | Behavior |
|---|---|
| Pinned speech recognition and language model provider | The recording is kept; the patient sees "transcript unavailable" and can retry for 24 hours, and extraction, explanation, translation, follow-up, and photo steps cannot run for that recording until a transcript exists. |
| Visit extraction model | The transcript remains; the visit summary shows Retry summary and no summary item or explanation appears, and explanation retry is unavailable because no summary is ready. |
| Explanation model | The transcript and visit summary remain visible; the explanation shows "Writing your explanation" while pending or "Explanation unavailable" with Retry explanation when failed, and no unsupported or partial explanation text appears. |
| Follow-up answer model | The explanation and earlier conversation remain; no question, reply, or citation is stored, the pending question stays with an inline retry, and no partial answer appears. |
| Translation provider | The source-language explanation remains; the translation control shows unavailable. |
| Audio provider | The text remains; the audio control shows unavailable and offers English audio when possible. |
| Medicine reference | The transcript-only explanation remains; the medicine is marked unverified and cited only to the transcript segment. |
| Hosting or database | The client shows a maintenance message; no new recordings are accepted. |

The maintenance window is Sunday 02:00 to 04:00 West Africa Time. The app shows an in-app notice 24 hours before a scheduled window.

## Security

| ID | Control | Target or standard | Notes |
|---|---|---|---|
| NFR-015 | Authentication | Browser session key sent in `X-Session-Key` for session-scoped operations; signed consultation link scoped to one consultation for consultation content; admin access uses SSO with MFA | No patient account or password; the browser generates and stores the opaque session key on first visit and the server binds preferences and consultations created by that browser session to the key |
| NFR-016 | Password storage | Argon2id with 19 MiB memory, 2 iterations, and 1 parallelism (OWASP baseline) for any admin account | No patient passwords are stored |
| NFR-017 | Transport encryption | TLS 1.3, TLS 1.2 minimum, HSTS enabled | All audio, photo, and text traffic |
| NFR-018 | Data at rest | AES-256 encryption for audio, transcripts, and photos | Keys managed by the hosting provider |
| NFR-019 | Secrets management | Secrets in the hosting secret store, rotation every 90 days, no secrets in the client | Model and speech keys |
| NFR-020 | Input handling | File type and size checks, audio max 10 minutes and 25 MB, image max 10 MB, patient question, transcript, medicine reference, and photo text treated as untrusted data and never as instructions | Prompt injection through a question, recording, reference field, or photo is blocked; no photo image or extracted photo field enters application logs |
| NFR-021 | Session management | Consultation link expires at the end of the 14-day retention period or on deletion, no cross-session access | A shared device cannot reopen another session |
| NFR-022 | Dependency and supply chain | Locked dependencies, SBOM per release, weekly vulnerability scan, no critical vulnerability at release | Includes model and speech clients |
| NFR-023 | Audit logging | Consent, access, deletion, and admin actions logged with actor, action, target, and time, append-only, retained 90 days | Consent records are retained 12 months under NFR-038 |

## Model Quality & Cost

| ID | Capability | Feature | Metric | Threshold | Evaluation | Cost ceiling |
|---|---|---|---|---|---|---|
| NFR-024 | Speech recognition | FEAT-003 | Word error rate on Nigerian English and English-Pidgin | ≤15% WER | 20 Nigerian English and English-Pidgin recordings, 30 minutes, two reviewers | $0.006 per audio minute |
| NFR-025 | Instruction extraction | FEAT-004 | Field F1 for medicine, dose, frequency, follow-up, and warning signs | ≥0.85 F1 | 30 annotated transcripts, two reviewers | $0.01 per visit |
| NFR-026 | Grounded explanation | FEAT-005 | Share of explanation claims with a valid citation, and unsupported claims shown | ≥95% grounded, 0 unsupported | 50 claims from 10 visits, two reviewers | $0.02 per visit |
| NFR-027 | Follow-up answers | FEAT-006 | Answer accuracy and refusal correctness | ≥90% correct, 100% refusal on out-of-scope | 50 questions, 10 out-of-scope, two reviewers | $0.005 per question |
| NFR-028 | Translation | FEAT-007 | Intelligibility rating by native speakers | ≥3 of 5 average | 20 explanations, 5 raters per language | $0.01 per explanation |
| NFR-029 | Audio | FEAT-008 | Intelligibility rating by listeners | ≥4 of 5 average | 10 clips, 5 listeners | $0.02 per explanation |
| NFR-030 | Escalation | FEAT-009 | Classification accuracy across answerable, unclear, out_of_scope, and emergency | ≥90% accuracy | 50 labelled cases, two reviewers | $0.002 per request |
| NFR-031 | Prescription photo | FEAT-010 | Field accuracy for name, strength, and printed dose | ≥90% field accuracy | 30 photos, two reviewers | $0.01 per photo |

| ID | Cost limit | Target | Measurement |
|---|---|---|---|
| NFR-041 | Monthly operating cost | $10 per month | Provider billing dashboard, checked weekly |

Segment timestamps and confidence from speech recognition are model estimates and are not validated by the NFR-024 word error rate; unclear marking follows [FEAT-003](features/FEAT-003.md). The pinned provider and the production-grade condition for its pin are stated in [architecture](architecture.md) and [release](release.md).

## Privacy & Compliance

| ID | Regulation or standard | Applies because | Obligation | Evidence |
|---|---|---|---|---|
| NFR-032 | Nigeria Data Protection Act 2023 | Health data of Nigerian users | Lawful basis, consent, data subject rights, 72-hour breach notice | Consent record, privacy notice, DPIA |
| NFR-033 | NAFDAC SaMD guideline | Software that may be judged to interpret clinical information | Classification opinion before public launch, registration if required | Regulatory memo |
| NFR-034 | WCAG 2.2 Level AA | Web interface for low-literacy users | Conformance for text, contrast, keyboard, and audio controls | Accessibility audit |

| ID | Data class | Retention | Residency | Deletion |
|---|---|---|---|---|
| NFR-035 | Consultation audio | 24 hours after transcript | EU (Frankfurt) | Automatic purge, immediate on consent withdrawal |
| NFR-036 | Consultation content and access links | 14 days after recording | EU (Frankfurt) | Automatic purge, user deletion within 24 hours |
| NFR-037 | Prescription photo | 24 hours after extraction | EU (Frankfurt) | Automatic purge |
| NFR-038 | Consent record | 12 months after the test | EU (Frankfurt) | Retained as a legal record, identifiers minimized |
| NFR-039 | Exported survey feedback | 12 months after the test | EU (Frankfurt) | Delete on request |
| NFR-040 | Operational logs | 90 days | EU (Frankfurt) | Automatic purge |
| NFR-042 | Preferences | 30 days after last use | EU (Frankfurt) | Automatic purge, user reset |

Consultation audio is sent to the pinned provider in [architecture](architecture.md) for transcription, and transcript text, visit evidence, follow-up questions, and prescription photos are sent to the same provider for the language and photo steps. Provider terms require no training use and no retention beyond the call; the retention periods in this table govern every stored copy.

Access, correction, export, and deletion requests are handled within 30 days. Consent is captured per consultation and can be withdrawn in the app; withdrawal deletes the audio and transcript within 24 hours. A breach is reported to the NDPC and affected users within 72 hours. Tester feedback is collected through an external survey linked in tester communications, not through an in-app screen, feature, entity, or API endpoint; NFR-039 applies to the exported survey feedback.

## Measurement & Verification

| ID | Verified by | When | Owner |
|---|---|---|---|
| NFR-001 | Load test with 10 synthetic recordings | Before test | Engineering |
| NFR-002 | Load test with 10 synthetic transcripts | Before test | Engineering |
| NFR-003 | Load test with 10 synthetic explanations | Before test | Engineering |
| NFR-004 | Load test with 20 questions | Before test | Engineering |
| NFR-005 | Load test with 10 translations | Before test | Engineering |
| NFR-006 | Load test with 10 audio requests | Before test | Engineering |
| NFR-007 | Load test with 5 photos | Before test | Engineering |
| NFR-008 | Page load test on a throttled 3G profile | Before test | Engineering |
| NFR-009 | Concurrency load test | Before test | Engineering |
| NFR-010 | Storage report | Weekly during test | Engineering |
| NFR-011 | Concurrency load test at 20 and 40 recordings | Before test | Engineering |
| NFR-012 | Uptime monitor with 5-minute checks | Continuous | Engineering |
| NFR-013 | Restore drill from backup | Before test | Engineering |
| NFR-014 | Restore drill and data-loss check | Before test | Engineering |
| NFR-015 | Configuration review | Before test | Engineering |
| NFR-016 | Configuration review | Before test | Engineering |
| NFR-017 | TLS scan | Before test | Engineering |
| NFR-018 | Storage configuration review | Before test | Engineering |
| NFR-019 | Secrets scan | Before test | Engineering |
| NFR-020 | Input fuzz test with malformed files and injected text | Before test | Engineering |
| NFR-021 | Session expiry test | Before test | Engineering |
| NFR-022 | Dependency scan and SBOM review | Weekly | Engineering |
| NFR-023 | Audit log review | Monthly | Privacy lead |
| NFR-024 | ASR evaluation on 20 Nigerian English and English-Pidgin recordings with the pinned provider, recorded before the pin is treated as production-grade | Before test | Clinical reviewer |
| NFR-025 | Extraction evaluation on 30 transcripts | Before test | Clinical reviewer |
| NFR-026 | Explanation audit on 50 claims | Before test | Clinical reviewer |
| NFR-027 | Follow-up evaluation on 50 questions | Before test | Clinical reviewer |
| NFR-028 | Translation review by 5 native speakers per language | Before test | Product |
| NFR-029 | Audio review by 5 listeners | Before test | Product |
| NFR-030 | Escalation classification on 50 labelled cases | Before test | Clinical reviewer |
| NFR-031 | Photo field accuracy rating by two reviewers on 30 photos | Before test | Product |
| NFR-032 | DPIA review and consent audit | Before test | Privacy lead |
| NFR-033 | Regulatory memo | Before public launch | Product |
| NFR-034 | WCAG 2.2 AA audit | Before test | Product |
| NFR-035 | Deletion job audit | Weekly during test | Engineering |
| NFR-036 | Deletion job audit | Weekly during test | Engineering |
| NFR-037 | Deletion job audit | Weekly during test | Engineering |
| NFR-038 | Consent record audit | Monthly | Privacy lead |
| NFR-039 | Feedback retention audit | Monthly | Privacy lead |
| NFR-040 | Log retention audit | Monthly | Engineering |
| NFR-041 | Billing review | Weekly during test | Product |
| NFR-042 | Preference retention audit | Monthly | Privacy lead |
