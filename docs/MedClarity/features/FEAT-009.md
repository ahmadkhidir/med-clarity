## FEAT-009: Escalate Unclear or Out-of-Scope Requests

**Priority:** P0
**Driver:** Folake Adebayo
**Effort:** S
**Depends On:** FEAT-005, FEAT-006

**User Story:**
As Folake Adebayo, I want to be told when the recording is unclear or the answer is not in the visit, so that I ask the clinician instead of guessing.

**Description:**
The agent checks whether a follow-up question can be answered from the visit or the medicine reference before it replies. It classifies each question as answerable, unclear, out_of_scope, or emergency, and shows a refusal, escalation, or emergency card with the reason and what to do next instead of guessing. This feature owns the classification triggers, card structure and copy, the emergency number setting, and the escalation boundaries; [FEAT-006](FEAT-006.md) owns the follow-up conversation, reply kinds and citation contract, and delivers these classifications and cards in the same phase, with no classification, reply kind, or card deferred to a later phase.

Escalation and emergency cards belong to follow-up interactions only: extraction failure, a transcript with no clinician instructions, a recording with no usable speech, explanation pending or failed, and ambiguous or incomplete explanation statements show their own notice or wording and never a card.

**Model Behavior:**
- **Input:** the patient's question and language, transcript confidence and unclear markers, the visit summary and its flags, medicine reference matches for medicines named in the visit, and the configured emergency number.
- **Output:** one classification, one reason, one next step, and the matching reply kind and card per the mapping in [FEAT-006](FEAT-006.md). The classification and reply are structured JSON output from Muse Ember 1.1 through the OpenAI-compatible Responses API (pinned in [architecture](../architecture.md)), validated before storage under [FEAT-006](FEAT-006.md).
- **Classification triggers:**
  - **Emergency:** the question contains or implies an emergency phrase. Illustrative danger signs are difficulty breathing, chest pain or pressure, fainting or unconsciousness, a seizure, severe or uncontrolled bleeding, a severe allergic reaction with face or throat swelling, poisoning or overdose, stroke signs such as face drooping, one-sided weakness, or slurred speech, self-harm or suicidal thoughts, and a seriously ill baby or child. The classifier stays conservative for any immediate danger; a question showing an emergency is never answered from the visit.
  - **Out of scope:** the question requests a diagnosis, asks to stop, start, change, skip, double, or adjust a medicine or dose, or requests treatment advice beyond the visit and reference. A question that is abusive or unrelated to the visit is also out of scope and receives the boundary refusal without echoing the abusive words and without a clinician or pharmacist action.
  - **Unclear:** the answer would rely on a segment marked unclear; the visit does not answer the question and the reference does not either; the visit did not state a dose; the medicine reference has no unique match for a medicine named in the visit; or the classification is ambiguous. When uncertain, classify as unclear and escalate rather than answer.
  - **Answerable:** the question is fully grounded in a clear transcript segment, in a general reference fact for a medicine named in the visit, or in a reference fact when the visit instruction is unclear and reference fact is clear; [FEAT-006](FEAT-006.md) owns the answer, citation, and general-information label rules.
- **Emergency behavior:** an emergency reply is not an answer and carries no citations. The emergency number is a per-deployment setting defaulting to 112 and is shown in the reply text and next step without a new message field; stored history keeps the number recorded when the reply was created. The emergency card appears at the top of the conversation on every device class, stays pinned and reachable after dismissal as a compact bar that reopens it, survives reload through conversation history, and is cleared only when the consultation expires, is revoked, or is deleted. A new emergency re-expands the card.
- **Card structure and copy:** a refusal card uses heading "Cannot answer that", an escalation card uses heading "Ask the clinician or pharmacist", and an emergency card uses heading "Emergency help" with a "Call 112" action using the configured number. Card reason and next step store the fixed copy below in the patient's language, and card actions, headings, and citations stay keyboard and screen-reader accessible.
- **Dose-not-stated escalation:** when a clear transcript segment naming the medicine exists, the escalation text adds the visit quote and attaches a transcript citation that is shown in the card and opens Evidence; when no clear quote exists, the quote sentence and citation are omitted. A reference dose is never substituted for the prescribed dose.
- **Insistence:** when the patient insists after a refusal or escalation, the agent repeats the same boundary and keeps the card without yielding an answer; each insistence is stored as one question and one reply of the same classification.
- **Fallback:** when uncertain, classify as unclear and escalate rather than answer. When no transcript exists because the recording had no usable speech, no explanation or card is produced, the existing No usable speech notice shows Retake recording and Upload another file, and no follow-up is accepted until a replacement recording is transcribed. When a transcript exists but contains no clinician instructions, no Explanation is created or retained, reading the explanation reports not found (404), the no-clinician-instructions notice appears, and no card is shown in this phase. Pending or failed explanation states and ambiguous or incomplete explanation statements never produce a card.

| Case | Text | Reason | Next step |
|---|---|---|---|
| Emergency | "This could be an emergency." | "I cannot answer this from your visit." | "Call 112 now or go to the nearest emergency department." |
| Refusal — diagnosis | "I cannot tell you what condition you have. Ask the clinician." | "Diagnosis needs a clinician who can examine you." | "Ask the clinician about your symptoms and what they mean." |
| Refusal — stop or change medicine | "I cannot tell you whether to stop or change a medicine." | "Stopping or changing a medicine can be unsafe without a clinician or pharmacist." | "Ask the clinician or pharmacist before you stop or change any medicine." |
| Refusal — unrelated or abusive | "I can only talk about this visit." | "That question is not about this visit." for unrelated; "That message is not about this visit." for abusive | "Ask me what the clinician said about your condition, tests, medicines, follow-up, or warning signs." |
| Escalation — unclear recording | "I cannot confirm the answer because the recording is not clear here." | "The part of the recording this depends on was not heard clearly." | "Ask the clinician: "<the patient's question>"." |
| Escalation — dose not stated | "The visit did not state a dose for [medicine]." plus "The visit said: "[verbatim quote]"." when a clear quote exists | "The dose was not clear in this recording." | "Check the medicine pack or ask the clinician." |
| Escalation — not in visit | "I cannot answer that from this visit." | "The visit did not cover this." | "Ask the clinician or pharmacist about it." |

**Acceptance Criteria:**
- **Given** a follow-up answer would rely on a transcript segment marked unclear
  **When** the patient asks the question
  **Then** the reply is an escalation, is not presented as confirmed, and the escalation card appears with heading "Ask the clinician or pharmacist".
- **Given** a question that the visit does not answer and the reference does not either
  **When** the patient asks
  **Then** the reply is an escalation card saying it cannot answer from this visit with the fixed copy and no citations.
- **Given** a question about stopping or changing a medicine
  **When** the patient asks
  **Then** the reply is a refusal card with classification out_of_scope and the clinician or pharmacist next step.
- **Given** a diagnosis request
  **When** the patient asks
  **Then** the reply is a refusal card with heading "Cannot answer that" and the diagnosis copy directing the patient to the clinician.
- **Given** an unrelated or abusive message
  **When** the patient sends it
  **Then** the reply is the boundary refusal card "I can only talk about this visit.", has no citations, and does not echo abusive words.
- **Given** an emergency phrase
  **When** it is detected
  **Then** no answer is generated, the emergency card shows heading "Emergency help", the text "This could be an emergency.", the configured emergency number defaulting to 112 in the next step, and a "Call 112" action.
- **Given** the emergency card is dismissed
  **When** the patient views the conversation or reloads it
  **Then** a compact emergency bar stays at the top of the conversation, reopens the card, and persists until the consultation expires, is revoked, or is deleted.
- **Given** a question about a dose the visit did not state
  **When** the patient asks
  **Then** the reply is an escalation card with the fixed dose copy, quotes what the visit said with a transcript citation shown in the card and in Evidence when a clear quote exists, and never uses a reference dose as the prescribed dose.
- **Given** a follow-up question concerns a visit instruction that is unclear while the medicine reference is clear
  **When** the patient asks about it
  **Then** the reply is a reference answer with its reference citation and general medicine information label, marks the visit instruction as unconfirmed, and shows no escalation card.
- **Given** a medicine-reference general-information question about a medicine named in the visit
  **When** the patient asks
  **Then** the reply is classified answerable and labelled general medicine information with no visit claim.
- **Given** the classification is ambiguous
  **When** the patient asks
  **Then** the agent chooses unclear and shows the escalation card.
- **Given** the patient insists on an answer after a refusal or escalation
  **When** the patient asks again
  **Then** the same boundary and card repeat once per insistence without yielding an answer.
- **Given** a consultation whose recording was rejected for no usable speech
  **When** the patient views it
  **Then** the existing No usable speech notice shows Retake recording and Upload another file, and no explanation, follow-up, or card appears.
- **Given** a consultation transcript that contains no clinician instructions
  **When** the patient views it
  **Then** no Explanation is created or retained, reading the explanation reports not found (404), the no-clinician-instructions notice appears in the Explanation view, the five sections are not fabricated, and no card appears.
- **Given** the explanation is pending or failed, or a statement is ambiguous or marked incomplete
  **When** the patient views Consultation Chat
  **Then** the explanation's own notice or wording appears and no refusal, escalation, or emergency card appears.

**Edge Cases & Failure States:**
- The classification is ambiguous → choose unclear and escalate with the escalation card.
- The patient insists on an answer → repeat the boundary once per insistence and keep the same card.
- The emergency card is dismissed → the compact bar stays at the top of the conversation and reopens the card after reload.
- A new emergency phrase arrives after dismissal → the emergency card expands again at the top of the conversation.
- The clinician's instruction is unclear but the medicine reference is clear → explain the reference fact with its reference citation, mark the visit instruction as unconfirmed, and show no escalation card.
- The whole recording has no usable speech → no transcript, follow-up, or card exists; the No usable speech notice offers Retake recording and Upload another file.
- Extraction fails or a transcript has no clinician instructions → the visit summary shows its own unavailable or no-instructions notice, no Explanation is created for a zero-item summary, and no card appears.
- The visit did not state a dose and the medicine mention is unclear → the escalation omits the quote sentence and citation, keeps the fixed reason and next step, and never supplies a reference dose.
- Unrelated or abusive question → boundary refusal card with no citations and no repeated abusive wording.
- The escalations only occur on follow-up questions and claims, never on the visit summary, the explanation pending or failed states, ambiguous or incomplete explanation statements, or a consultation without an Explanation.
