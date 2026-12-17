## FEAT-004: Extract the Clinician's Instructions

**Priority:** P0
**Driver:** Folake Adebayo
**Effort:** M
**Depends On:** FEAT-003

**User Story:**
As Folake Adebayo, I want the visit broken into the condition, tests, medicines, follow-up, and warning signs, so that I know what to act on.

**Description:**
The agent groups what the clinician said into five sections: the condition as stated, tests or investigations, medicines, follow-up, and warning signs. A section with nothing in the visit says so instead of being filled in, using the empty-section copy shared by the Visit summary and Explanation. The visit summary is patient-visible in Consultation Chat while `VisitSummary.status` is `ready` and no Explanation version is ready, including when explanation generation is pending or failed; [FEAT-005](FEAT-005.md) owns the explanation lifecycle and replaces the summary once an Explanation is ready.

The summary shows its sections in the fixed order Condition, Tests, Medicines, Follow-up, Warning signs, with items ordered by `position` inside each section. Each `SummaryItem` shows its text, the state label and note driven by its flags, the source quote, and the source timestamp from the linked `TranscriptSegment`. Tapping a source opens the Evidence sheet or panel with playback while audio is retained, and the existing audio-expired copy once more than 24 hours have passed. While only the summary is shown, the audio player and follow-up composer are hidden and the Transcript tab remains available.

`SummaryItem.text` carries item content only; patient-visible labels and notes are driven by its flags:

| Flag | Label | Note |
|---|---|---|
| `unconfirmed_dose` | Dose unconfirmed | Check the medicine pack or ask the clinician. |
| `corrected_instruction` | Corrected | The clinician corrected this instruction later. |
| `result_not_in_visit` | Result not in visit. | |
| `similar_medicine_name` | Similar medicine name | Check the medicine pack or ask the clinician which one to take. |
| `unverified_medicine` | Unverified medicine | This medicine is not in the medicine reference. Check the pack or ask the clinician. |

Multiple flags may apply to one item. The Explanation applies the statement text conventions in [FEAT-005](FEAT-005.md) to these flags and matched generic names. A corrected instruction puts `corrected_instruction` on the earlier item and shows the later, unflagged item after it. A result that is not in the visit carries `result_not_in_visit`. The state label and note for `result_not_in_visit` is "Result not in this visit."

**Model Behavior:**
- **Input:** transcript segments with speaker labels, timestamps, confidence values, and unclear markers, plus the medicine reference records for medicine name matching.
- **Output:** a visit summary with five sections, each item linked to a transcript segment by a `SummarySource`; each item carries its content, position, flags, and, for a matched medicine, its generic name.
- **Output contract:** structured summary; the client shows each item with its text, flag-driven state label and note, and its source quote and timestamp. The summary is shown in the Explanation view while `VisitSummary.status` is `ready` and no Explanation version is ready; an Explanation replaces it once ready; the summary remains if explanation generation is pending or failed. A ready summary with one or more items starts the explanation lifecycle in [FEAT-005](FEAT-005.md); a ready summary with zero items creates no Explanation. While only the summary is shown, no audio player, language picker, or follow-up composer appears, and the Transcript tab remains available.
- **Provider output:** structured JSON from Muse Ember 1.1 through the OpenAI-compatible Responses API (pinned in [architecture](../architecture.md)), validated against this output contract before storage; malformed or schema-invalid output follows the retry rule below.
- **Section copy when empty:** the Visit summary and Explanation share this fixed copy: condition "The visit did not cover the condition."; tests "The visit did not cover tests."; medicines "No medicine was mentioned."; follow-up "The visit did not cover follow-up."; warning signs "The visit did not cover warning signs."
- **Extraction state:** `VisitSummary.status` is `pending` while queued or running, `ready` when extraction completes including an empty summary, and `failed` after bounded automatic retries are exhausted. `Consultation.status` is `processing` while extraction is pending, `failed` when extraction fails, and `ready` when the summary is ready with zero items or with no later processing step pending, such as a pending initial explanation. [FEAT-005](FEAT-005.md) owns explanation failure and retry states. The client shows the Processing motion asset with the steps Transcribing, Building the visit summary, and Writing the explanation while processing.
- **Automatic retries:** the extraction service automatically retries transient model failures with bounded exponential backoff, including timeout, rate limit, provider unavailable, refusal, and malformed or schema-invalid output. No partial summary is stored or published.
- **Patient retry:** after extraction fails, Consultation Chat shows "Visit summary unavailable" with a "Retry summary" control. Retry reuses the stored transcript without a new recording or consent, and is allowed only while the signed link is valid, the consultation is not deleted or revoked, and the transcript is within its 14-day retention. Retry returns the summary to `pending` and the consultation to `processing`; repeated failure returns both to `failed`.
- **While extraction is pending or failed:** no summary items, explanation, audio player, follow-up composer, or escalation card appear; the Transcript tab remains readable and audio is playable while within 24 hours.
- **Medicine name matching:** normalize the spoken medicine name by trimming, lowercasing, collapsing spaces, and ignoring surrounding punctuation, then match it exactly against `MedicineReference.genericName` or `brandNames`. Strength, form, and dose tokens are not part of the name match. No entry or multiple entries matching the same name means there is no reference match.
- **Matched medicine:** the item keeps the spoken name, sets `genericName`, and displays "BrandName (generic: GenericName)" when the brand was spoken; a spoken generic name gets no redundant generic label. The source line remains the transcript segment only; reference citations belong to Explanation and Message, not SummarySource.
- **Unmatched medicine:** the item keeps the spoken name, carries `unverified_medicine`, and has no generic name or reference citation. The later explanation uses the transcript only and marks the medicine as unverified. Reference data never fills in a missing or unclear prescribed dose; any reference dose is general medicine information with its own reference citation.
- **Unclear-segment dose exclusion:** a dose is an amount, strength, frequency, timing, or duration. When a dose value is supported only by unclear segments (confidence below 0.70 or speaker overlap), it is never placed in a confirmed summary item or explained as fact: the medicine item carries `unconfirmed_dose` and omits the dose value, and its source points to the unclear segment whose source line keeps the Unclear marker, raw words, and note; the patient sees the unconfirmed-dose copy and the explanation excludes the unconfirmed dose. When the same dose is also supported by a clear segment, it is confirmed and carries no flag. When the medicine name appears only in an unclear segment, no confirmed medicine item is produced; any unconfirmed medicine entry cites the unclear segment and is excluded from the explanation.
- **Similar medicine names:** two medicine names match the similar-name rule when their normalized names (case, spaces, and punctuation ignored) differ by two characters or fewer or share the same reference generic name. Both items carry `similar_medicine_name`, and each keeps its own source line.
- **No usable speech:** when no usable speech is found, no extraction, summary, explanation, or escalation card is produced; the existing No usable speech notice with Retake recording and Upload another file is shown.
- **Transcript with no clinician instructions:** extraction is `ready` with zero items and no Explanation is created or retained. Reading the explanation reports not found (404). Consultation Chat shows "No clinician instructions were found in this recording." in the Explanation view; the five sections are not fabricated, the Transcript tab remains, no audio player, language picker, or follow-up composer appears, and no escalation card appears in this phase. Escalation cards belong to [FEAT-009](FEAT-009.md) follow-up interactions.

**Acceptance Criteria:**
- **Given** a transcript with clinician instructions
  **When** extraction completes
  **Then** the summary has the fixed section order Condition, Tests, Medicines, Follow-up, Warning signs, with items ordered by position and each item linked to a transcript segment.
- **Given** the visit summary is ready and no Explanation version is ready, including when explanation generation is pending or fails
  **When** the patient views Consultation Chat
  **Then** the visit summary appears in the Explanation view with each item's text, state label and note, source quote, and source timestamp, the audio player, language picker, and follow-up composer are hidden, and the Transcript tab remains available.
- **Given** the Explanation version is ready
  **When** the patient views Consultation Chat
  **Then** the Explanation replaces the visit summary.
- **Given** the patient taps a summary source citation
  **When** the citation is selected
  **Then** the Evidence sheet or panel opens with playback while audio is retained, and shows the existing audio-expired copy after 24 hours.
- **Given** the clinician did not mention a medicine
  **When** the summary is shown
  **Then** the medicines section says "No medicine was mentioned." and each other empty section states that the visit did not cover it using its fixed copy.
- **Given** a medicine dose appears only in an unclear segment
  **When** the summary is shown
  **Then** the medicine item carries `unconfirmed_dose`, omits the dose value, shows "Dose unconfirmed" with "Check the medicine pack or ask the clinician.", cites the unclear segment, and the explanation excludes the unconfirmed dose.
- **Given** a medicine dose is also supported by a clear segment
  **When** the summary is shown
  **Then** the dose is confirmed and the item carries no unconfirmed-dose flag.
- **Given** the clinician mentions a medicine by brand name and exactly one reference entry matches the normalized name
  **When** the summary is shown
  **Then** the item keeps the spoken brand name, sets the generic name, and displays "BrandName (generic: GenericName)."
- **Given** the clinician mentions a medicine by generic name and exactly one reference entry matches the normalized name
  **When** the summary is shown
  **Then** the item keeps the spoken name, sets the generic name, and shows no redundant generic label.
- **Given** a spoken medicine name has no reference match or more than one reference match
  **When** the summary is shown
  **Then** the item keeps the spoken name, carries `unverified_medicine` with its label and note, has no generic name or reference citation, and the explanation uses the transcript only and marks the medicine as unverified.
- **Given** extraction encounters a transient model failure
  **When** the failure is retryable
  **Then** the extraction service retries with bounded exponential backoff, stores and publishes no partial summary, and marks `VisitSummary` and `Consultation` failed only after retries are exhausted.
- **Given** extraction has failed
  **When** the patient views Consultation Chat
  **Then** "Visit summary unavailable" and Retry summary appear with no summary items, explanation, audio player, follow-up composer, or escalation card, while the Transcript tab remains readable and audio plays while within 24 hours.
- **Given** extraction has failed for a consultation whose signed link is valid, not deleted or revoked, and whose transcript is within 14-day retention
  **When** the patient selects Retry summary
  **Then** the stored transcript is reused without a new recording or consent, the summary returns to pending, and the consultation returns to processing; a repeated failure returns both to failed.
- **Given** the recording has no usable speech
  **When** processing rejects it
  **Then** no extraction, summary, explanation, or escalation card is produced and the existing No usable speech notice shows Retake recording and Upload another file.
- **Given** a transcript exists but contains no clinician instructions
  **When** extraction completes
  **Then** the summary is ready with zero items, no Explanation is created or retained, reading the explanation reports not found (404), Consultation Chat shows "No clinician instructions were found in this recording." in the Explanation view, no five sections, audio player, language picker, follow-up composer, or escalation card appear, and the Transcript tab remains available.

**Edge Cases & Failure States:**
- A medicine name appears only in an unclear segment → no confirmed medicine item is produced; any unconfirmed medicine entry cites the unclear segment and is excluded from the explanation.
- A medicine is matched to the reference → the summary source remains the transcript segment only; reference citations appear in the Explanation or Message, never on a SummarySource.
- Two medicines have similar normalized names, differing by two characters or fewer or sharing a reference generic name → both items carry `similar_medicine_name`, show "Similar medicine name" with "Check the medicine pack or ask the clinician which one to take.", and each keeps its own source line.
- The clinician corrects an earlier instruction → the earlier item carries `corrected_instruction` with "Corrected" and "The clinician corrected this instruction later.", and the later unflagged item is shown after it.
- The visit covers a test but no result → the test item carries `result_not_in_visit` with "Result not in this visit."
- One item has more than one applicable state → every applicable flag is stored and each label and note is shown.
- The recording has no usable speech → no extraction, summary, explanation, or escalation card is produced; the No usable speech notice offers Retake recording and Upload another file, matching FEAT-003 and FEAT-009.
- A transcript exists with no clinician instructions → the summary is ready with zero items, no Explanation exists, reading the explanation reports not found (404), and the no-clinician-instructions notice appears; no escalation card appears in this phase.
- Retry summary is requested after the link expires, the consultation is deleted or revoked, or the transcript is past 14-day retention → retry is not allowed.
- A patient retries after repeated extraction failure → the summary and consultation return to failed with the unavailable notice and Retry summary control.
