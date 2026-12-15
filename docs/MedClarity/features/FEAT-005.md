## FEAT-005: Explain the Visit with Transcript Evidence

**Priority:** P0
**Driver:** Folake Adebayo
**Effort:** M
**Depends On:** FEAT-004

**User Story:**
As Folake Adebayo, I want the clinician's words explained in plain language with the original quote, so that I can trust and understand the explanation.

**Description:**
The agent writes a plain-language explanation for each section of the visit, with the initial explanation version stored in en-NG. Every statement sits next to the transcript quote and timestamp it came from, or the medicine reference field it used. A statement the transcript or reference cannot support is left out.

**Model Behavior:**
- **Input:** visit summary, transcript segments, and medicine reference records.
- **Output:** a plain-language explanation per section, with every statement linked to a segment identifier or reference field.
- **Output contract:** free text plus structured citations; each explanation version is pending, ready, or failed, and the client shows the quote and timestamp beside each ready statement.
- **Fallback:** unsupported statements are omitted; a section with no grounded content says the visit did not cover it; if the explanation fails, the version is failed and the client shows a retry control; if the whole visit is too unclear, the agent shows the escalation card and produces no explanation.

**Acceptance Criteria:**
- **Given** a visit summary with grounded items
  **When** the explanation is shown
  **Then** every plain-language statement has a quote and timestamp or a reference field beside it.
- **Given** a statement has no supporting source
  **When** the explanation is built
  **Then** the statement is omitted and the section says the visit did not cover it.
- **Given** the patient taps a citation
  **When** the citation is selected
  **Then** the transcript line opens and the audio plays from that point.
**Edge Cases & Failure States:**
- The clinician's statement is ambiguous → the explanation quotes it and says the meaning is unclear, with an escalation action.
- The visit mentions a medicine that is not in the reference set → the explanation uses the transcript only and marks the medicine as unverified.
- The visit is at the ten-minute cap and the last instruction is cut off → the explanation marks the ending as incomplete.
- The patient asks for more detail than the visit contains → the agent points to the missing part and offers escalation.
