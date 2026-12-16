## FEAT-009: Escalate Unclear or Out-of-Scope Requests

**Priority:** P0
**Driver:** Folake Adebayo
**Effort:** S
**Depends On:** FEAT-005, FEAT-006

**User Story:**
As Folake Adebayo, I want to be told when the recording is unclear or the answer is not in the visit, so that I ask the clinician instead of guessing.

**Description:**
The agent checks whether a claim or question can be answered from the visit before it answers. When the transcript is unclear, the medicine is missing from the reference, or the question asks for a diagnosis or a dose change, it shows a short card with the reason and what to ask the clinician or pharmacist. Escalation cards belong to follow-up interactions only: extraction failure, a transcript with no clinician instructions, a recording with no usable speech, explanation pending or failed, and ambiguous or incomplete explanation statements all show their own notice or wording and never an escalation card.

**Model Behavior:**
- **Input:** the question or claim, the transcript confidence and unclear markers, and the visit summary.
- **Output:** one classification: answerable, unclear, out_of_scope, or emergency, with a reason and the next step.
- **Output contract:** the agent reply stores its classification, reason, and next step so the client shows an escalation card for unclear and out_of_scope and an emergency card for emergency, and both cards remain available in conversation history; patient questions store null for all three. Reference citations belong to the Explanation and Message.
- **Fallback:** when uncertain, classify as unclear and escalate rather than answer; when no transcript exists because the recording had no usable speech, no explanation or escalation card is produced, the existing No usable speech notice shows Retake recording and Upload another file, and no follow-up is accepted until a replacement recording is transcribed. When a transcript exists but contains no clinician instructions, no Explanation is created or retained, reading the explanation reports not found (404), the no-clinician-instructions notice appears, and no escalation card is shown in this phase.

**Acceptance Criteria:**
- **Given** a follow-up answer would rely on a transcript segment marked unclear
  **When** the patient asks the question
  **Then** the answer is not presented as confirmed and the escalation card appears.
- **Given** a question that the visit does not answer
  **When** the patient asks
  **Then** the agent says it cannot answer from this visit and shows what to ask the clinician.
- **Given** a question about stopping or changing a medicine
  **When** the patient asks
  **Then** the agent classifies it out of scope and shows the pharmacist or clinician action.
- **Given** an emergency phrase
  **When** it is detected
  **Then** the agent stops the explanation and shows the emergency card with the local emergency number.
- **Given** a consultation whose recording was rejected for no usable speech
  **When** the patient views it
  **Then** the existing No usable speech notice shows Retake recording and Upload another file, and no explanation, follow-up, or escalation card appears.
- **Given** a consultation transcript that contains no clinician instructions
  **When** the patient views it
  **Then** no Explanation is created or retained, reading the explanation reports not found (404), the no-clinician-instructions notice appears in the Explanation view, the five sections are not fabricated, and no escalation card is shown in this phase.
- **Given** the explanation is pending or failed, or a statement is ambiguous or marked incomplete
  **When** the patient views Consultation Chat
  **Then** the explanation's own notice or wording appears and no escalation card is shown.

**Edge Cases & Failure States:**
- The classification is ambiguous → choose unclear and escalate.
- The patient insists on an answer → repeat the boundary once and keep the escalation card.
- The emergency card is dismissed → the card stays reachable at the top of the conversation.
- The clinician's instruction is unclear but the medicine reference is clear → explain the reference fact with its reference citation and mark the visit instruction as unconfirmed.
- The whole recording has no usable speech → there is no transcript to escalate from; the existing No usable speech notice offers Retake recording and Upload another file instead of an escalation card.
- Extraction fails or a transcript has no clinician instructions → the visit summary shows its own unavailable or no-instructions notice, no Explanation is created for a zero-item summary, and no escalation card appears.
- A follow-up answer relies on an unclear segment → the claim is marked unconfirmed and the escalation card appears.
- The escalations only occur on follow-up questions and claims, never on the visit summary, the explanation pending or failed states, or ambiguous or incomplete explanation statements.
