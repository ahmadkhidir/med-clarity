# Release & Rollout

## Release Overview

| Field | Value |
|---|---|
| Release cadence | One prototype release at Phase 1; fixes deploy only after staging checks and clinical review during the two-week test |
| Deployment model | Rolling replacement of the single production deployment, with flags controlling exposure |
| Release owner | Product lead |
| Change approval | Product lead and Clinical reviewer for every release; Privacy lead for consent, retention, or data changes |
| Pinned speech recognition, language, and photo model | Muse Ember 1.1 via the OpenAI-compatible Responses API |
| Pinned speech synthesis | Separate provider, pinned in the release manifest at the evaluated version |
| Production-grade condition | The Muse Ember pin counts as production-grade only after the NFR-024 bar is recorded on Nigerian English and English-Pidgin recordings in [nfr](nfr.md) |

## Environments & Promotion

```mermaid
flowchart LR
    Dev[Development] -->|Unit tests and secret scan pass| Staging[Staging]
    Staging -->|Acceptance criteria, NFR bars, and security scan pass| Prod[Production: 30-tester prototype]
    Prod -.->|Rollback trigger fires| Previous[Previous release]
```

| Environment | Purpose | Data | Promotion gate | Approver |
|---|---|---|---|---|
| Development | Build and unit tests | Synthetic audio and text, no personal data | Unit tests and secret scan pass | Engineering lead |
| Staging | Integration tests and model evaluation | Synthetic and consented recordings with identifiers removed | Acceptance criteria, NFR-024 to NFR-042 checks, and security scan pass | Product lead and Clinical reviewer |
| Production | 30-tester prototype | Consented recordings from testers in EU Frankfurt | Staging sign-off, consent protocol, and spend check | Product lead, Clinical reviewer, and Privacy lead |

## Rollout Phases & Feature Flags

| Phase | Audience | Duration | Exit criteria |
|---|---|---|---|
| Phase 1: Internal verification | Build team, 5 people | 3 days | All P0 acceptance criteria pass; 50-claim grounding audit at 95% or higher with zero unsupported claims; cost per visit at or below $0.10; no Critical or High security finding |
| Phase 2: Closed tester cohort | 20 to 30 patients and caregivers in Nigeria | 2 weeks | 50% external survey feedback participation; 70% teach-back comprehension; 80% task completion; 95% grounded explanation rate; spend at or below $10; no unresolved High risk |
| Phase 3: Test close | None; data read-only | 3 days | 100% of test consultations deleted within retention; external survey feedback reviewed; post-test report approved by Product lead and Clinical reviewer |

| Flag | Feature | Default | Rollout | Kill switch |
|---|---|---|---|---|
| `prototype_access` | FEAT-001 | Off | On for the 30 invited testers at Phase 2 start | Blocks new consent and recording; existing consultations read-only; maintenance notice shown |
| `prescription_photo` | FEAT-010 | Off | 0 to 50% of testers on day 5, 100% on day 8 if no safety issue | Hides Add prescription photo and the Prescription photo sheet |
| `consultation_history` | FEAT-011 | Off | On for internal testers on Phase 1 day 2; 100% at Phase 2 start | Hides History; Consultation Chat stays on the current consultation |
| `settings_preferences` | FEAT-012 | Off | On for internal testers on Phase 1 day 2; 100% at Phase 2 start | Settings shows defaults and disables writes |

Follow-up: remove `consultation_history` and `settings_preferences` at test close after a clean soak; remove `prescription_photo` after its 100% soak; `prototype_access` is removed when the prototype ends.

## Rollback & Roll-forward

| Trigger | Threshold | Action | Owner |
|---|---|---|---|
| R-011 Consent write missing or recording without both consents | 1 failure in 15 min | Disable `prototype_access`, pause recordings, delete affected audio, notify Privacy lead | Privacy lead |
| R-005 Unsupported or uncited explanation claim confirmed | 1 case in 1 hour | Disable explanation output, roll back a release if it caused the change, review 50 claims | Clinical reviewer |
| R-013 Wrong dose or instruction reported by a tester | 1 report in 1 hour | Pause the test, contact the tester, preserve the audit record, review | Clinical reviewer |
| R-005 Emergency phrase without the emergency card | 1 case in 1 hour | Disable follow-up, roll back if release-caused, review the classifier | Clinical reviewer |
| R-003 ASR word error rate on audit | >25% WER in 24 hours | Pause new recordings, roll back the last model or prompt change | Engineering lead |
| R-004 Missing medicine reports | 3 reports in 24 hours | Freeze transcript-only explanations, add missing reference entries | Clinical reviewer |
| R-009 Retention breach | 1 record past the 24-hour audio or 14-day transcript limit in 1 hour | Halt new recordings, run deletion, notify Privacy lead | Privacy lead |
| R-010 Flagged explanation unreviewed | >24 hours in the clinical review queue | Pause new recordings until the queue clears | Clinical reviewer |
| Service error rate | >5% of requests in 5 min | Roll back the release | Engineering lead |
| Explanation latency | p95 >20 s in 10 min | Roll back or shed load | Engineering lead |
| Availability | <99.0% in 24 hours | Roll back the release and notify testers | Engineering lead |
| R-015 Monthly spend | $10 reached in 24 hours | Disable `prototype_access` and switch to text-only | Product lead |
| Tester harm report | 1 report in 1 hour | Pause the test, preserve records, notify Privacy lead and Clinical reviewer | Product lead |

**Rollback procedure:** disable the flag first, then revert the deployment if the cause is the release. Flag kill switches take effect within 5 minutes; a deployment revert completes within 60 minutes. For data loss or corruption, halt writes and restore the session store from point-in-time backup, with a 1-hour RPO and a 4-hour RTO.

**Migrations:** the initial schema migration has a tested down-migration that removes test data and is signed off by the Product lead and Privacy lead. Later migrations must be backward-compatible for one release or have a tested down-migration; a one-way migration needs Release owner sign-off.

**Decision owner:** the on-call engineer may disable a flag or roll back without approval; a roll-forward requires the Release owner.

## Go-Live Checklist

- [ ] Every P0 feature passes its acceptance criteria in [features](features.md).
- [ ] The NFR-024 to NFR-031 model bars and the NFR-026 grounding audit are recorded by the evaluation harness in [architecture](architecture.md).
- [ ] The pinned Muse Ember 1.1 provider above matches the release manifest and [architecture](architecture.md), and the NFR-024 production-grade condition is recorded.
- [ ] Security review and dependency scan are clean per [nfr](nfr.md).
- [ ] Consent protocol, DPIA, and ethics review are approved per [nfr](nfr.md) and [risk-log](risk-log.md).
- [ ] Deletion jobs and retention periods are verified per [nfr](nfr.md).
- [ ] Rollback is rehearsed in staging per [architecture](architecture.md).
- [ ] Every High risk has a rollback trigger in this document and a mitigation in [risk-log](risk-log.md).
- [ ] Screens, flows, and schema match [screens](screens.md), [user-flow](user-flow.md), and [schema](schema.md).
- [ ] The $10 monthly cap and provider billing alerts are active per [nfr](nfr.md).
- [ ] Testers receive the consent and scope briefing from [overview](overview.md) and this document.
- [ ] Stakeholders are notified of the test window and rollback owner per this document.

## Communication

- **Release notes:** published in the tester WhatsApp group and emailed to the clinical partner before each deployment and at test close.
- **Status page:** no public status page; an in-app maintenance notice and a tester WhatsApp message are sent within 30 minutes of a SEV-1 outage.
- **Stakeholder updates:** Product lead, Clinical reviewer, and Privacy lead are told before each Phase 2 deployment and after any rollback; a written summary goes out within 24 hours.
- **Tester feedback:** collected through an external survey linked in tester communications (WhatsApp and email), not through an in-app screen, feature, entity, or API endpoint; the exported survey feedback follows NFR-039 in [nfr](nfr.md).
- **Post-release review:** within 48 hours of each phase close, the Product lead, Clinical reviewer, and Privacy lead review the phase against its exit criteria and track actions.
