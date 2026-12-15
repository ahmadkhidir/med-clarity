## FEAT-006: Answer Follow-up Questions from the Visit

**Priority:** P0
**Driver:** Ngozi Nwosu
**Effort:** M
**Depends On:** FEAT-005

**User Story:**
As Ngozi Nwosu, I want to ask what a term or instruction meant, so that I can explain it to my mother.

**Description:**
The patient or caregiver can ask a question about the visit, and the agent answers from the transcript, the explanation, and the medicine reference. It shows the source beside the answer. A question the visit cannot answer gets a refusal and a prompt to ask the clinician or pharmacist.

**Model Behavior:**
- **Input:** the patient's question, the transcript, the explanation, and medicine reference records.
- **Output:** an answer with a citation, or a refusal with a classification, reason, and next step.
- **Output contract:** free text plus citation; the agent reply stores its classification, reason, and next step so the escalation action remains available in conversation history, while the patient question stores null for all three.
- **Fallback:** if the answer is not in the visit or the reference, refuse and escalate; the agent does not fill the gap from general knowledge.

**Acceptance Criteria:**
- **Given** a question about a term used in the visit
  **When** the patient asks
  **Then** the answer cites the transcript line or reference field.
- **Given** a question about a dose that the visit did not state
  **When** the patient asks
  **Then** the agent refuses, quotes what the visit did say, and offers the escalation card.
- **Given** a question about whether to stop a medicine
  **When** the patient asks
  **Then** the agent refuses and directs the patient to the clinician or pharmacist.
- **Given** a question in Pidgin
  **When** the agent answers
  **Then** the answer is in Pidgin and the citation stays in the original language.

**Edge Cases & Failure States:**
- Question is outside the visit but inside the medicine reference → answer with the reference citation and label it as general medicine information.
- Question is a diagnosis request → refuse and escalate.
- Question contains an emergency phrase → switch to the emergency card.
- Question is abusive or unrelated → answer that the agent can only discuss this visit.
