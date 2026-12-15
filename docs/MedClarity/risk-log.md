# Risk Register

## Risk Assessment Scale

### Likelihood

| Score | Label | Definition |
|---|---|---|
| 1 | Rare | <5% chance in the project timeline |
| 2 | Unlikely | 5-20% |
| 3 | Possible | 20-50% |
| 4 | Likely | 50-80% |
| 5 | Almost Certain | >80% |

### Impact

| Score | Label | Definition |
|---|---|---|
| 1 | Negligible | Minor inconvenience |
| 2 | Minor | Manageable with existing resources |
| 3 | Moderate | Requires dedicated effort |
| 4 | Major | Threatens timeline or budget |
| 5 | Critical | Threatens viability or reputation |

### Risk Score

**Risk Score = Likelihood x Impact**

| Range | Severity | Action |
|---|---|---|
| 1-4 | Low | Monitor |
| 5-9 | Medium | Plan mitigation, monitor |
| 10-19 | High | Active mitigation, escalate |
| 20-25 | Critical | Immediate action, possible pivot |

## Risk Register

### Market

| ID | Risk | L | I | Score | Mitigation | Contingency | Owner |
|---|---|---|---|---|---|---|---|
| R-001 | A competitor with distribution, such as Afiya or Patiently, adds consultation recording and Nigerian-language output before the prototype finishes, removing the differentiation. | 3 | 3 | 9 | Keep the local 100-medicine reference, five-language output, and citation display as the differentiators. | Narrow to a pharmacy or community health worker channel where the competitor is absent, and deepen the local medicine reference. | Product lead |
| R-002 | Participating clinicians refuse to be recorded, so too few real consultations are captured for the two-week test. | 3 | 3 | 9 | Consent screen with a visible indicator, no change to clinician workflow, and simulated consultations for the first round. | Run the test with simulated consultations and consented recordings only, and recruit more clinics. | Product lead |

### Technical

| ID | Risk | L | I | Score | Mitigation | Contingency | Owner |
|---|---|---|---|---|---|---|---|
| R-003 | Speech recognition misses words in Nigerian accents and English-Pidgin code-switching, producing a transcript with wrong medicine names or doses. | 4 | 4 | 16 | NFR-024 bars word error rate at 15% or lower; FEAT-003 marks low-confidence segments unclear and blocks them from the explanation; the quote stays visible beside every explanation. | Pause explanation output for the affected recording, ask for a retake, and exclude the recording from the evaluation set. | Engineering lead |
| R-004 | The 100-medicine reference set misses medicines prescribed to testers, so the explanation is incomplete. | 4 | 3 | 12 | FEAT-004 lists the medicine from the transcript and marks it unverified when no reference match exists; the set comes from the Nigeria Essential Medicines List 2020. | Add the missing medicines from tester photos before the next round and mark affected explanations as transcript-only. | Clinical reviewer |
| R-005 | The explanation states a dose or instruction that the transcript or reference does not support, and a tester acts on it. | 2 | 5 | 10 | NFR-026 requires 95% grounded claims and zero unsupported claims; FEAT-005 drops unsupported statements; FEAT-009 escalates unclear segments; every claim shows its source. | Pause the test, contact the tester and the clinical reviewer, preserve the audit record, and review the incident before restarting. | Clinical reviewer |
| R-006 | Text inside a transcript or prescription photo contains instructions that make the agent call the wrong tool or reach another consultation. | 2 | 4 | 8 | NFR-020 treats transcript and photo text as untrusted data, never as instructions; NFR-015 and NFR-021 scope every link to one consultation; the orchestrator has a fixed tool allowlist. | Revoke consultation links, delete affected records, patch the policy, and rerun the NFR-020 fuzz test. | Engineering lead |
| R-007 | The speech, language, or speech-synthesis provider is unavailable or retires the pinned model, stopping transcription or explanation. | 3 | 3 | 9 | Model identifiers and versions are pinned; the degradation table in nfr.md defines the user-facing behavior; transcription retries through a queue. | Serve the transcript or text-only path, notify testers, and restore service on a supported pinned version. | Engineering lead |
| R-008 | A silent provider model update changes extraction or explanation quality below the NFR-024 to NFR-031 bars without a release. | 2 | 4 | 8 | Model versions are pinned at the evaluated version; the evaluation harness reruns the bars before any upgrade; no upgrade during the two-week test. | Roll back to the previous pinned version and rerun the evaluation bars before reopening the test. | Engineering lead |
| R-009 | Consultation audio or transcript is kept by a provider for training or remains stored past the 24-hour and 14-day limits. | 2 | 5 | 10 | NFR-032, NFR-035, NFR-036, NFR-037, and NFR-038 set consent, retention, and deletion; provider terms require no training and no retention; the prototype stores data in EU Frankfurt. | Revoke provider access, delete the data, assess whether a breach notice is required, and notify the NDPC within 72 hours if it is. | Privacy lead |

### Operational

| ID | Risk | L | I | Score | Mitigation | Contingency | Owner |
|---|---|---|---|---|---|---|---|
| R-010 | No clinician is on call during the test, so a wrong explanation reaches a tester before the team reviews it. | 4 | 3 | 12 | Pre-test audit of 50 claims under NFR-026; FEAT-009 escalation; testers are told the output is a prototype and must be checked with a clinician; flagged outputs reach the clinical reviewer within one day. | Pause the test, have the clinical reviewer inspect all flagged outputs, and brief testers on the correction. | Clinical reviewer |

### Legal & Compliance

| ID | Risk | L | I | Score | Mitigation | Contingency | Owner |
|---|---|---|---|---|---|---|---|
| R-011 | A consultation is recorded without valid clinician consent or without an NDPA lawful basis, creating a privacy breach. | 2 | 5 | 10 | FEAT-001 captures dual consent before recording; NFR-032 requires a DPIA and privacy notice; NFR-038 keeps the consent record; the ethics review covers the test protocol. | Delete the recording and transcript within 24 hours, pause recordings, and report to the NDPC within 72 hours if the breach threshold is met. | Privacy lead |
| R-012 | NAFDAC classifies the product as a medical device despite the explain-only boundary, blocking public launch. | 2 | 4 | 8 | The non-goals remove diagnosis and dose advice; a legal memo and classification opinion under NFR-033 are required before public launch. | Pause public launch, seek classification, or narrow the product to the informational scope NAFDAC accepts. | Product lead |
| R-013 | A wrong explanation contributes to harm and creates legal liability and reputational damage. | 2 | 5 | 10 | The boundary in overview.md and the features prevents diagnosis and dose advice; NFR-026 grounding; source display; the review queue covers detection; consent records and audit trail remain. | Pause the test, preserve records, notify the clinical reviewer and privacy lead, and respond to the affected tester. | Privacy lead |
| R-014 | The MedClarity name conflicts with Medusind's medical billing software or the cardiac imaging company, forcing a rename or legal challenge. | 4 | 2 | 8 | Use MedClarity as a working name only; run a trademark search under dependency D7 before public launch; keep the name in one place for a rename. | Rename before public launch and update the product documents and web domain. | Product lead |

### Financial

| ID | Risk | L | I | Score | Mitigation | Contingency | Owner |
|---|---|---|---|---|---|---|---|
| R-015 | A provider price increase or a usage spike from long recordings breaks the $10 monthly ceiling. | 3 | 3 | 9 | NFR-041 caps monthly cost at $10; per-request ceilings in NFR-024 to NFR-031; 10-minute recording cap; one model provider; weekly billing check. | Pause new recordings or switch the explanation to a cheaper pinned model; the kill switch stops spend at the cap. | Product lead |

## Review Cadence

- Weekly: every High and Critical risk (score 10 or more): R-003, R-004, R-005, R-009, R-010, R-011, R-013.
- Monthly: the full register with stakeholders.
- Per milestone: re-assess before the pre-test audit, at the end of the two-week test, and before public launch.
