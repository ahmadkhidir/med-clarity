## FEAT-009: Escalate Unclear or Out-of-Scope Requests

**Priority:** P0
**Driver:** Folake Adebayo
**Effort:** S
**Depends On:** FEAT-005, FEAT-006

**User Story:**
As Folake Adebayo, I want to be told when the recording is unclear or the answer is not in the visit, so that I ask the clinician instead of guessing.

**Description:**
The agent checks whether a claim or question can be answered from the visit before it answers. When the transcript is unclear, the medicine is missing from the reference, or the question asks for a diagnosis or a dose change, it shows a short card with the reason and what to ask the clinician or pharmacist.

**Model Behavior:**
- **Input:** the question or claim, the transcript confidence and unclear markers, and the visit summary.
- **Output:** one classification: answerable, unclear, out_of_scope, or emergency, with a reason and the next step.
- **Output contract:** the agent reply stores its classification, reason, and next step so the client shows an escalation card for unclear and out_of_scope and an emergency card for emergency, and both cards remain available in conversation history; patient questions store null for all three.
- **Fallback:** when uncertain, classify as unclear and escalate rather than answer; when no transcript exists because the recording had no usable speech, no follow-up is accepted until a replacement recording is transcribed.

**Acceptance Criteria:**
- **Given** a transcript segment marked unclear
  **When** the explanation would rely on it
  **Then** the claim is marked unconfirmed and the escalation card appears.
- **Given** a question that the visit does not answer
  **When** the patient asks
  **Then** the agent says it cannot answer from this visit and shows what to ask the clinician.
- **Given** a question about stopping or changing a medicine
  **When** the patient asks
  **Then** the agent classifies it out of scope and shows the pharmacist or clinician action.
- **Given** an emergency phrase
  **When** it is detected
  **Then** the agent stops the explanation and shows the emergency card with the local emergency number.
- **Given** the recording has no usable speech
  **When** processing rejects it
  **Then** no explanation or escalation card is produced and the patient is offered a retake or another upload.

**Edge Cases & Failure States:**
- The classification is ambiguous → choose unclear and escalate.
- The patient insists on an answer → repeat the boundary once and keep the escalation card.
- The emergency card is dismissed → the card stays reachable at the top of the conversation.
- The clinician's instruction is unclear but the medicine reference is clear → explain the reference fact and mark the visit instruction as unconfirmed.
- The whole recording has no usable speech → there is no transcript to escalate from; the patient replaces the recording instead of receiving an escalation card.
