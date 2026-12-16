## FEAT-005: Explain the Visit with Transcript Evidence

**Priority:** P0
**Driver:** Folake Adebayo
**Effort:** M
**Depends On:** FEAT-004

**User Story:**
As Folake Adebayo, I want the clinician's words explained in plain language with the original quote, so that I can trust and understand the explanation.

**Description:**
The agent writes a plain-language explanation for each section of the visit, with the initial explanation version stored in en-NG. Every statement sits next to the transcript quote and timestamp it came from, or the medicine reference field it used. A statement the transcript or reference cannot support is left out. An Explanation replaces the visit summary in Consultation Chat once an Explanation version is ready; while the explanation is pending or failed, the visit summary remains visible in the Explanation view.

**Model Behavior:**
- **Input:** visit summary, transcript segments, and medicine reference records.
- **Output:** a plain-language explanation per section, with every statement linked to a segment identifier or reference field.
- **Output contract:** free text plus structured citations; each explanation version is pending, ready, or failed, and the client shows the quote and timestamp beside each ready statement. Reference citations belong to the Explanation and Message, never to a SummarySource. The visit summary remains visible when explanation generation is pending or failed; when ready, the Explanation replaces it.
- **Fallback:** unsupported statements are omitted; a section with no grounded content says the visit did not cover it using the matching empty-section copy; if the explanation fails, the version is failed and the client shows a retry control while the visit summary remains. A missing or unclear prescribed dose is never filled from reference data; where the reference supplies a dose it is presented as general medicine information with its own reference citation. When medicine name appears only in an unclear segment, no confirmed medicine item exists and it is excluded from the explanation; an unconfirmed dose is excluded from the explanation.
- **No usable speech:** when the recording has no usable speech, no explanation or escalation card is produced; the existing No usable speech notice with Retake recording and Upload another file is shown, matching FEAT-003 and FEAT-009.
- **Unverified medicine:** when the visit mentions a medicine with no unique reference match, the explanation uses the transcript only and marks the medicine as unverified, citing the transcript segment rather than a reference field.
- **Escalation boundary:** escalation cards belong to FEAT-009 follow-up interactions; no explanation state produces an escalation card.

**Acceptance Criteria:**
- **Given** a visit summary with grounded items
  **When** the explanation is shown
  **Then** every plain-language statement has a quote and timestamp or a reference field beside it.
- **Given** an Explanation version is ready
  **When** the patient views Consultation Chat
  **Then** the Explanation replaces the visit summary.
- **Given** explanation generation is pending or failed
  **When** the patient views Consultation Chat
  **Then** the visit summary remains visible and the explanation shows a retry control when failed.
- **Given** a statement has no supporting source
  **When** the explanation is built
  **Then** the statement is omitted and the section says the visit did not cover it using the matching empty-section copy.
- **Given** the patient taps a citation
  **When** the citation is selected
  **Then** the transcript line opens and the audio plays from that point.
- **Given** a dose is supported only by unclear segments
  **When** the explanation is built
  **Then** the unconfirmed dose is excluded from the explanation.
- **Given** a medicine name appears only in an unclear segment
  **When** the explanation is built
  **Then** no confirmed medicine item exists and the medicine is excluded from the explanation.
- **Given** a medicine has no unique reference match
  **When** the explanation is built
  **Then** the explanation uses the transcript only, cites the transcript segment, and marks the medicine as unverified.
- **Given** the reference entry has a dose but the visit's prescribed dose is missing or unclear
  **When** the explanation is built
  **Then** the reference dose is not used to fill in the missing or unclear prescribed dose; any reference dose shown is general medicine information with its own reference citation.
- **Given** transcription rejects a recording as no usable speech
  **When** processing ends
  **Then** no explanation or escalation card is produced and the existing No usable speech notice offers Retake recording and Upload another file.

**Edge Cases & Failure States:**
- The clinician's statement is ambiguous → the explanation quotes it and says the meaning is unclear, without presenting it as confirmed; escalation cards belong to FEAT-009 follow-up interactions.
- The visit mentions a medicine that is not in the reference set → the explanation uses the transcript only and marks the medicine as unverified.
- The visit is at the ten-minute cap and the last instruction is cut off → the explanation marks the ending as incomplete.
- The patient asks for more detail than the visit contains → the agent points to the missing part and offers escalation.
- Explanation generation fails → the version is marked failed, a retry control appears, and the visit summary remains in the Explanation view.
- The recording has no usable speech → no transcript or explanation exists and the patient is offered Retake recording or Upload another file instead of an escalation card.
