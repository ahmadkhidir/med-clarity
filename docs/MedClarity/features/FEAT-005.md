## FEAT-005: Explain the Visit with Transcript Evidence

**Priority:** P0
**Driver:** Folake Adebayo
**Effort:** M
**Depends On:** FEAT-004

**User Story:**
As Folake Adebayo, I want the clinician's words explained in plain language with the original quote, so that I can trust and understand the explanation.

**Description:**
The agent writes a plain-language explanation for each section of the visit, with one initial explanation version stored in en-NG. Every statement sits next to the transcript quote and timestamp it came from, or the medicine reference field it used. A statement the transcript or reference cannot support is left out, and a section with no grounded statement shows the shared empty-section copy from [FEAT-004](FEAT-004.md). An Explanation replaces the visit summary in Consultation Chat once ready. While the explanation is pending or failed, the visit summary remains visible in the Explanation view with the pending or failed notice.

FEAT-005 delivers the explanation list, statements, citations and evidence, and Retry explanation. The audio player is delivered by [FEAT-008](FEAT-008.md), the language picker by [FEAT-007](FEAT-007.md), and the follow-up composer, message flow, reply kinds, classifications, and cards by [FEAT-006](FEAT-006.md) with [FEAT-009](FEAT-009.md).

**Model Behavior:**
- **Input:** a ready visit summary, transcript segments, and medicine reference records.
- **Output:** one en-NG explanation version with plain-language statements grouped in the five sections and every statement linked to at least one transcript segment or medicine reference field.
- **Lifecycle:** when `VisitSummary.status` becomes `ready` with one or more items, one initial en-NG `Explanation` is created in `pending` status and generation is queued automatically; the same consultation and language never get a duplicate generation job. A ready summary with zero items creates no Explanation and retains none. `Explanation.status` moves from `pending` to `ready` when generation succeeds and to `failed` only after bounded automatic retries are exhausted. A failed version keeps no statements, and no partial statement is stored or published. `Consultation.status` is `processing` while the visit summary or a pending explanation is unresolved, `ready` when the summary is ready with zero items or the explanation is ready with no later processing step pending, and `failed` when the visit summary or explanation fails after bounded retries.
- **Automatic and patient retries:** the explanation service automatically retries transient model failures with bounded exponential backoff, including timeout, rate limit, provider unavailable, refusal, and malformed or schema-invalid output. After failure, Consultation Chat shows "Explanation unavailable" with "Retry explanation" while the visit summary remains. Retry is allowed only when the Explanation is failed, the VisitSummary is ready with at least one item, the signed link is valid, the consultation is not deleted or revoked, and the transcript is within its 14-day retention. Retry returns the Explanation to `pending` and the Consultation to `processing`; a repeated failure returns both to `failed`. When the summary is ready with zero items, no Explanation exists, reading the explanation reports not found (404), and the No clinician instructions notice is shown.
- **Output contract:** free text plus structured citations. Each ready statement has at least one citation. A transcript citation shows the quote and timestamp beside the statement; a medicine-reference citation shows the reference field quote without audio or timestamp and labels the statement as general medicine information. `ExplanationStatement` keeps its section, text, and position fields with no added flags or enums; summary flag rules, ambiguity, and incomplete-ending warnings are carried in the plain-language statement text using the fixed conventions below.
- **Provider output:** structured JSON from Muse Ember 1.1 through the OpenAI-compatible Responses API (pinned in [architecture](../architecture.md)), validated against this output contract before any statement is stored; malformed or schema-invalid output follows the retry rule below.
- **Summary flag conventions:** each summary flag and matched generic name appears in the Explanation through these statement rules:
  - `unconfirmed_dose`: the statement names the medicine without a dose and includes "The dose was not clear in this recording. Check the medicine pack or ask the clinician." A dose value is never stated, and reference data never supplies the prescribed dose.
  - `corrected_instruction`: the earlier corrected item and the later unflagged item become one statement in the section of the later item, using "The clinician first said [earlier instruction], then corrected it later to [later instruction]." and citing both source segments. The superseded instruction is never a standalone explanation statement.
  - `result_not_in_visit`: the statement names the test and includes "The result is not in this visit."
  - `similar_medicine_name`: each affected medicine statement names its medicine and includes "This name is similar to another medicine mentioned in this recording. Check the medicine pack or ask the clinician which one to take."
  - `unverified_medicine`: the statement uses the transcript only, cites the transcript segment, includes "This medicine is not in the medicine reference. Check the pack or ask the clinician.", and has no reference citation.
  - `genericName`: when the spoken name is a brand and matches one reference entry, the statement uses "BrandName (generic: GenericName)". When the spoken name is already the generic name, no redundant generic label appears.
- **Ambiguity and incomplete ending:** an ambiguous clinician statement becomes a statement using "The clinician's meaning here is unclear. Ask the clinician to explain it." with its source quote as evidence and no confirmed claim. When the ten-minute cap cuts off the last instruction, the trailing statement includes "The recording ended before this instruction was finished. Check with the clinician before acting on it." and the instruction is not presented as complete. Neither case produces an escalation card.
- **Transcript grounding:** a transcript citation references an existing segment from the same consultation, its quote equals the stored segment text verbatim, and `quoteStartSeconds` equals the segment's `startSeconds` exactly. An unclear segment is cited only for a statement that uses the fixed ambiguity or unconfirmed wording; its raw words stay marked Unclear in the transcript and evidence and are never presented as confirmed fact. An unclear segment never supports a confirmed instruction, a dose value, or a confirmed medicine item; a medicine name that appears only in an unclear segment is excluded from the explanation.
- **Medicine-reference grounding:** a medicine-reference citation references a MedicineReference uniquely matched to a medicine item in the visit summary, using `referenceField` `uses`, `warnings`, or `dose`. The quote equals the field text verbatim; for `warnings` it equals one warning entry. `segmentId` and `quoteStartSeconds` are null, and the evidence has no timestamp, play control, or audio-expired copy. Reference data never fills a missing or unclear prescribed dose; any reference dose appears only as a separate statement labelled general medicine information with its own reference citation. A medicine with no unique reference match is explained from the transcript only.
- **Fallback:** unsupported statements are omitted; a section with no grounded statement uses the shared empty-section copy from [FEAT-004](FEAT-004.md). While the explanation is pending, the visit summary remains with "Writing your explanation" and "The visit summary stays below until it is ready." While it is failed, the visit summary remains with "Explanation unavailable", "The visit summary stays below. Try again to see the explanation.", and "Retry explanation". The explanation ready state for FEAT-005 shows the explanation sections, statements, and citations and no audio player, language picker, or follow-up composer.
- **No usable speech:** when the recording has no usable speech, no transcript, visit summary, explanation, or escalation card is produced; the existing No usable speech notice with Retake recording and Upload another file is shown, matching [FEAT-003](FEAT-003.md) and [FEAT-009](FEAT-009.md).
- **Escalation boundary:** escalation, refusal, and emergency cards belong to [FEAT-009](FEAT-009.md) follow-up interactions delivered with [FEAT-006](FEAT-006.md); no pending, failed, ambiguous, incomplete, empty, or no-instructions explanation state produces a card.

**Acceptance Criteria:**
- **Given** a visit summary becomes ready with one or more items
  **When** explanation generation starts
  **Then** one en-NG Explanation is pending, the Consultation is processing, the visit summary remains visible, and "Writing your explanation" with "The visit summary stays below until it is ready." appears above it.
- **Given** an Explanation version is ready
  **When** the patient views Consultation Chat
  **Then** the Explanation replaces the visit summary with statements in section order, every statement has a quote and timestamp or a reference field beside it, and no audio player, language picker, or follow-up composer appears in the FEAT-005 explanation state.
- **Given** a statement cites a transcript segment
  **When** the citation is selected
  **Then** the quote and timestamp open Evidence, the transcript line opens, and audio plays from the segment start while audio is retained or the audio-expired copy appears after 24 hours.
- **Given** a statement cites a medicine reference field
  **When** the citation is selected
  **Then** the evidence shows the reference field quote labelled general medicine information with no timestamp, play control, or audio-expired copy.
- **Given** a transcript citation is validated
  **When** the citation is checked
  **Then** the segment belongs to the same consultation, the quote equals the stored segment text verbatim, and the citation start time equals the segment start time.
- **Given** a statement relies on an unclear transcript segment
  **When** the explanation is built
  **Then** the statement uses the fixed ambiguity wording, cites that segment, presents no confirmed claim, and does not support a confirmed instruction, dose value, or confirmed medicine item.
- **Given** a statement has no supporting source
  **When** the explanation is built
  **Then** the statement is omitted and a section left with no statement shows the shared fixed empty-section copy.
- **Given** explanation generation is pending or failed
  **When** the patient views Consultation Chat
  **Then** the visit summary remains visible, no partial explanation text appears, and the failed state shows "Explanation unavailable" with "Retry explanation".
- **Given** an Explanation is failed, the VisitSummary is ready with at least one item, and the signed link, consultation, and transcript are retained
  **When** the patient selects Retry explanation
  **Then** the Explanation returns to pending, the Consultation returns to processing, and a repeated failure returns both to failed.
- **Given** explanation retry is requested after the link expires, the consultation is deleted or revoked, the transcript is past 14-day retention, or the summary is not ready
  **When** retry is attempted
  **Then** retry is not allowed and the explanation stays failed or absent.
- **Given** explanation generation encounters a transient model failure
  **When** the failure is retryable
  **Then** the service retries with bounded exponential backoff and marks the Explanation and Consultation failed only after retries are exhausted.
- **Given** the visit summary has `unconfirmed_dose`
  **When** the explanation is built
  **Then** the statement names the medicine without a dose and includes "The dose was not clear in this recording. Check the medicine pack or ask the clinician."
- **Given** the visit summary has `corrected_instruction`
  **When** the explanation is built
  **Then** one statement pairs the earlier and later instructions using "The clinician first said [earlier instruction], then corrected it later to [later instruction].", cites both sources, and the superseded instruction is not standalone.
- **Given** the visit summary has `result_not_in_visit`
  **When** the explanation is built
  **Then** the statement names the test and includes "The result is not in this visit."
- **Given** the visit summary has `similar_medicine_name`
  **When** the explanation is built
  **Then** each affected statement names its medicine and includes "This name is similar to another medicine mentioned in this recording. Check the medicine pack or ask the clinician which one to take."
- **Given** a medicine has no unique reference match
  **When** the explanation is built
  **Then** the explanation uses the transcript only, cites the transcript segment, includes "This medicine is not in the medicine reference. Check the pack or ask the clinician.", and marks the medicine as unverified.
- **Given** the visit summary has a matched `genericName` for a spoken brand name
  **When** the explanation is built
  **Then** the statement uses "BrandName (generic: GenericName)", while a spoken generic name gets no redundant generic label.
- **Given** the reference entry has a dose but the visit's prescribed dose is missing or unclear
  **When** the explanation is built
  **Then** the reference dose is not used to fill the missing or unclear prescribed dose; any reference dose shown is a separate statement labelled general medicine information with its own reference citation.
- **Given** the clinician's statement is ambiguous
  **When** the explanation is built
  **Then** the statement uses "The clinician's meaning here is unclear. Ask the clinician to explain it.", cites the source quote, and no escalation card appears.
- **Given** the ten-minute cap cuts off the last instruction
  **When** the explanation is built
  **Then** the trailing statement includes "The recording ended before this instruction was finished. Check with the clinician before acting on it." and is not presented as complete.
- **Given** the visit summary is ready with zero items because the transcript has no clinician instructions
  **When** the patient views Consultation Chat or reads the explanation
  **Then** no Explanation is created or retained, reading the explanation reports not found (404), "No clinician instructions were found in this recording." appears in the Explanation view, no five sections or escalation card appear, and the Transcript tab remains available.
- **Given** transcription rejects a recording as no usable speech
  **When** processing ends
  **Then** no transcript, visit summary, explanation, or escalation card is produced and the existing No usable speech notice offers Retake recording and Upload another file.

**Edge Cases & Failure States:**
- Explanation pending after a ready summary with items → the visit summary stays visible with "Writing your explanation" and no partial explanation text.
- Explanation generation fails after bounded automatic retries → the version is failed, "Explanation unavailable" and Retry explanation appear, and the visit summary remains.
- Explanation retry is requested after expiry, revocation, deletion, 14-day transcript retention, or before a ready non-empty summary exists → retry is refused and no pending explanation starts.
- A medicine name appears only in an unclear segment → no confirmed medicine item exists and the medicine is excluded from the explanation.
- A dose is supported only by unclear segments → the unconfirmed dose is excluded and no reference dose fills it.
- A medicine has no unique reference match → the explanation cites only the transcript and marks the medicine as unverified.
- A reference dose is shown as general medicine information → it has its own reference citation and never replaces the visit's missing or unclear prescribed dose.
- The clinician's statement is ambiguous → the fixed ambiguity wording appears with the source quote and no escalation card.
- The visit reaches the ten-minute cap and the last instruction is cut off → the fixed incomplete-ending wording appears and the instruction is not presented as complete.
- The visit summary is ready with zero items → no Explanation exists, reading the explanation reports not found (404), and the No clinician instructions notice appears without an escalation card.
- The recording has no usable speech → no transcript or explanation exists and the patient is offered Retake recording or Upload another file instead of a card.
