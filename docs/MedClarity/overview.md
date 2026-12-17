# MedClarity

**One-liner:** MedClarity records a doctor-patient consultation with consent and explains what the clinician said in plain language, in the patient's language, including the medicines and next steps.
**Version:** 1.0.0
**Interfaces:** Web

## Overview

MedClarity is a web chat agent for patients and caregivers in Nigeria. The patient records a consultation in the browser, with the clinician's consent, or uploads a recording. The agent transcribes the conversation, separates the clinician's instructions from the patient's questions, and explains what the clinician said about the condition, the tests, the medicines, the follow-up, and the warning signs in plain language. It answers follow-up questions only from the transcript and a medicine reference, reads the explanation aloud in English and Hausa, and directs the patient back to the clinician when the recording is unclear or the question goes beyond what was said.

## The Problem

Patients in Nigeria leave a consultation with instructions they heard once, in medical vocabulary, and often in a second language. Patients forget 37% to 80% of medical information immediately, and remember half of what they do recall incorrectly (https://pmc.ncbi.nlm.nih.gov/articles/PMC10714701/). The medicine is part of the same gap: only 38% of 277 Nigerian patients with hypertension were adherent to their medication (https://nigerianmedjournal.org/index.php/nmj/article/view/1288), and the dose, timing, and warning signs are spoken once and printed on a label the patient may not read.

**How it's solved today:** Patients ask the clinician to repeat, bring a relative to the visit, record a voice memo on their phone, translate a written note with Google Translate (https://translate.google.com/), or rely on memory. These routes capture words but do not explain the medical terms or connect the medicines to the rest of the instructions.

## The Solution

The agent turns the recording into a structured visit: a transcript, the clinician's instructions, the medicines mentioned, and the follow-up plan. It explains each part in plain language, with a timestamp and quote from the transcript or a reference field for every claim, and answers questions such as what a term meant or when to take a medicine. It refuses diagnosis, dose changes, and treatment advice, sends the patient back to the clinician when the recording is unclear or the answer is not in the transcript, and can confirm medicine names from a prescription photo.

## Market & Competition

**Alternatives today:**
- Patiently, an iOS app that records visits and summarizes them in plain language (https://apps.apple.com/si/app/patiently-doctor-visit-notes/id6748413070).
- Medcorder, an app that records, transcribes, and shares medical appointments (https://medcorder.com/).
- Visit Digest, a visit recorder with a plain-language summary and a consent prompt (https://visitdigest.com).
- Hedy AI, a patient-side assistant that answers questions about a visit transcript (https://hedy.ai/patient-ai-tool).
- Afiya (HubPharm Africa), a WhatsApp health assistant in Nigeria with medication guidance (https://hubpharmafrica.com/afiya).

The visit recorders are built around English and do not use a Nigerian medicine reference. Afiya covers medication questions in a chat but not the consultation record. None of the listed products combines a consultation recording, Nigerian-language output, and a local medicine reference on the web.

**Demand signal:** In a survey of 300 patients at two teaching hospitals in southeast Nigeria, satisfaction with doctor communication was low, and the doctors' authoritarian style was the main contributor (https://aps.journals.ac.za/pub/article/view/1498).

**Platform/regulatory exposure:** The Nigeria Data Protection Act 2023 governs the consultation recording, transcript, and medicine data (https://www.ndpc.gov.ng/). NAFDAC's Software as a Medical Device guideline applies if the product is judged to interpret rather than explain (https://meddeviceguide.com/blog/software-as-medical-device-samd-regulation-compared-global-guide).

## Target Audience

**Primary:** Patients and caregivers in Nigeria who have just had a consultation and need to understand the clinician's instructions.
**Secondary:** Community health workers who review a patient's consultation explanation during follow-up visits or home visits.
**Not for:** Clinicians seeking a scribe, anyone seeking a diagnosis or a dose change, emergency care, patients who cannot consent, recordings made without the clinician's consent, and users outside Nigeria.

The prototype is tested with 20 to 30 patients and caregivers in Nigeria, using simulated consultations and, where both parties consent, real visits. Caregivers are in scope because they often manage the medicine and the follow-up.

## Success Metrics & KPIs

| Metric | Definition | Baseline | Target | Timeframe | Measurement Spec |
|---|---|---|---|---|---|
| Recall comprehension | Share of testers who correctly restate the condition in the clinician's words, one medicine instruction, and one follow-up step after using the agent | unknown | 70% | End of the two-week test | [release](release.md) |
| Grounded explanation rate | Share of audited explanation claims that trace to a transcript segment or reference field, with every unsupported claim suppressed | unknown | 95% | Pre-test audit | [nfr](nfr.md) |
| Task completion | Share of recordings that produce a usable explanation without human help | unknown | 80% | Two-week test | [release](release.md) |
| Feedback participation | Share of invited testers who complete at least two recordings and complete the external feedback survey linked in tester communications | unknown | 50% | Two-week test | [release](release.md) |

## SWOT Analysis

### Strengths
- Every explanation sits next to the transcript quote it came from, so the patient can check the clinician's words.
- The agent covers the whole visit, including the condition, tests, medicines, and follow-up, rather than a label alone.
- The web client needs no install and runs in a low-end Android browser.
- Five output languages and Hausa audio address the language gap at low marginal cost.

### Weaknesses
- Speech recognition for Nigerian accents and English-Pidgin code-switching will miss words.
- A clinician can refuse to be recorded, which removes the product for that visit.
- The 100-medicine reference set covers a small share of the products prescribed in Nigerian clinics.
- The prototype has no clinician on call, so a wrong explanation can reach a tester before the team sees it.

### Opportunities
- Community clinics and pharmacies can distribute the agent after the prototype (unverified).
- NAFDAC and NDPC compliance can become a trust signal for later clinic sales (https://meddeviceguide.com/blog/software-as-medical-device-samd-regulation-compared-global-guide).
- Discharge summaries, referrals, and lab results are a later expansion, and competitors already explain them (https://nuvela.app/what-does-discharge-summary-mean).
- Aggregated, anonymized communication gaps can serve public health partners (unverified).

### Threats
- NAFDAC could classify the product as a medical device despite the explain-only boundary (https://meddeviceguide.com/blog/software-as-medical-device-samd-regulation-compared-global-guide).
- A wrong explanation that contributes to harm creates liability and reputational damage (unverified).
- A competitor with distribution can add consultation recording and Nigerian languages, as Patiently and Hedy AI already record and explain visits (https://apps.apple.com/si/app/patiently-doctor-visit-notes/id6748413070).
- A speech or model price increase can break the $10 monthly ceiling (https://cekura.ai/blogs/whisper-api-pricing).
- The MedClarity name is already used by Medusind for medical billing software and by a cardiac imaging company (https://www.findemr.com/medclarity, https://www.linkedin.com/company/medclarity).

## Scope

**In scope:**
- Consented consultation audio in English or Nigerian Pidgin, up to 10 minutes, recorded in the browser or uploaded.
- A transcript with speaker separation and timestamps.
- An explanation of the condition as stated, the tests, the medicines, the follow-up, and the warning signs.
- Follow-up questions answered from the transcript and the medicine reference.
- Explanations in English, Nigerian Pidgin, Hausa, Yoruba, and Igbo text.
- Audio playback in English and Hausa.
- An optional prescription photo to confirm medicine names and doses.
- A saved consultation history and reading preferences.

**Out of scope (for now):**
- Real-time interpretation during the visit.
- Clinician-side notes, scribes, or clinic dashboards.
- Discharge summaries, lab results, referral letters, and vaccination records.
- Handwritten prescriptions.
- Input audio in Hausa, Yoruba, or Igbo.
- Output languages beyond the five listed, and audio beyond English and Hausa.
- Native iOS and Android apps.

**Explicit non-goals:**
- Diagnosing a condition, giving a prognosis, or interpreting symptoms.
- Telling a patient to start, stop, or change a dose.
- Recommending a treatment or an alternative medicine.
- Replacing the clinician or the pharmacist.
- Recording a consultation without the consent of both the patient and the clinician.
- Emergency or urgent care.

## Assumptions & Dependencies

| # | Assumption | Risk if false | Validated? |
|---|---|---|---|
| A1 | Speech recognition reaches 85% word accuracy on Nigerian English and English-Pidgin code-switching. | The transcript misses medicine names or instructions; the quote display and unclear-segment refusal limit the damage. | No; measured in the pre-test audit. |
| A2 | Testers can obtain clinician consent for recorded visits, or accept simulated consultations. | Few real recordings and weaker feedback. | No. |
| A3 | A 10-minute recording costs under $0.10 to transcribe and explain. | The monthly cap is reached before the test ends. | No. |
| A4 | Model translation into Pidgin, Yoruba, and Igbo is intelligible enough for testers to judge. | Language feedback is unusable. | No. |
| A5 | The MedClarity name is available for use in Nigeria. | A rename before public launch. | No. |
| A6 | The prototype stays under $10 per month. | The service is paused at the cap. | No. |

| # | Dependency | Type | Blocks | Status |
|---|---|---|---|---|
| D1 | Speech recognition provider | Vendor | Prototype build | Selected: Muse Ember 1.1 via the OpenAI-compatible Responses API |
| D2 | Multimodal model provider | Vendor | Prototype build | Selected: Muse Ember 1.1 via the OpenAI-compatible Responses API |
| D3 | Hausa speech synthesis | Vendor | Audio feature | Free tier only |
| D4 | openFDA labels and the Nigeria Essential Medicines List 2020 | Data | Medicine reference | Available |
| D5 | Consent protocol, ethics review, and NDPA review | Legal | Tester recordings | Open |
| D6 | NAFDAC classification of the product | Legal | Public launch | Open |
| D7 | Trademark clearance for the MedClarity name | Legal | Public launch | Open |

## Documentation

| Document | Purpose |
|---|---|
| [overview](overview.md) | Product definition, market, scope, and success metrics |
| [user-personas](user-personas.md) | Who the product serves and what blocks them |
| [features](features.md) | What the product does, by priority |
| [nfr](nfr.md) | Quality targets, model bars, privacy, and cost ceiling |
| [architecture](architecture.md) | System components, data stores, and integrations |
| [risk-log](risk-log.md) | Scored risks and mitigations |
| [branding](branding.md) | Brand, design tokens, and accessibility |
| [user-flow](user-flow.md) | Screen names and the six user journeys |
| [schema](schema.md) | Entities, fields, relationships, and personal-data marks |
| [screens](screens.md) | Screen inventory, navigation, and component library |
| [release](release.md) | Prototype rollout, feature flags, rollback triggers, and go-live checklist |
