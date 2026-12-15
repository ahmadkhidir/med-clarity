## FEAT-004: Extract the Clinician's Instructions

**Priority:** P0
**Driver:** Folake Adebayo
**Effort:** M
**Depends On:** FEAT-003

**User Story:**
As Folake Adebayo, I want the visit broken into the condition, tests, medicines, follow-up, and warning signs, so that I know what to act on.

**Description:**
The agent groups what the clinician said into five sections: the condition as stated, tests or investigations, medicines, follow-up, and warning signs. Each item points to the transcript line it came from. A section with nothing in the visit says so instead of being filled in.

**Model Behavior:**
- **Input:** transcript segments with speaker labels and confidence values.
- **Output:** a visit summary with five sections, each item linked to one or more segment identifiers.
- **Output contract:** structured summary; the client shows each item with its source line.
- **Fallback:** if a section has no supporting segment, it states that the visit did not cover it; if a dose sits in an unclear segment, it is marked unconfirmed and excluded from the explanation.

**Acceptance Criteria:**
- **Given** a transcript with clinician instructions
  **When** extraction completes
  **Then** the summary has the condition as stated, tests, medicines, follow-up, and warning signs, each linked to a segment.
- **Given** the clinician did not mention a medicine
  **When** the summary is shown
  **Then** the medicines section says no medicine was mentioned.
- **Given** a medicine dose appears only in an unclear segment
  **When** the summary is shown
  **Then** the dose is marked unconfirmed and the patient is asked to check the pack or the clinician.
- **Given** the clinician mentions a medicine by brand name
  **When** the summary is shown
  **Then** the brand name is kept and the generic name is shown only if a reference entry matches it.

**Edge Cases & Failure States:**
- Two medicines with similar names → both are listed with their source lines and the patient is asked to confirm the pack.
- The clinician corrects an earlier instruction → the later statement is shown and the earlier one is marked as corrected.
- The visit covers a test but no result → the test is listed with "result not in this visit."
- No clinician speech is detected → the summary is empty and the escalation card explains that the recording did not contain instructions.
