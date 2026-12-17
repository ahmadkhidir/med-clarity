## FEAT-006: Answer Follow-up Questions from the Visit

**Priority:** P0
**Driver:** Ngozi Nwosu
**Effort:** M
**Depends On:** FEAT-005

**User Story:**
As Ngozi Nwosu, I want to ask what a term or instruction meant, so that I can explain it to my mother.

**Description:**
Once an Explanation is ready, the patient or caregiver can ask a follow-up question in Consultation Chat and receive a grounded reply in the conversation. The agent answers from the transcript, the explanation, and the medicine reference, keeps the source beside the reply, and shows every reply in the patient's language while source quotes stay in their original language. The conversation stores the patient question, the agent reply, and the reply citations in order and survives reloads until retention or deletion.

FEAT-006 delivers the complete follow-up conversation in its phase: the composer, message list, reply kinds, every classification, and the refusal, escalation, and emergency cards, with no classification, reply kind, or card deferred to a later phase. [FEAT-009](FEAT-009.md) owns the classification triggers, card copy, and escalation boundaries that this feature applies. A follow-up is accepted only when an Explanation is ready; when the explanation is pending, failed, absent, had no clinician instructions, or the recording had no usable speech, the follow-up composer and message list do not appear.

**Model Behavior:**
- **Input:** the patient's question and language, the ready Explanation, same-consultation transcript segments with confidence and unclear markers, visit summary flags and matched generic names, medicine reference records for medicines named in the visit, and the configured emergency number.
- **Output:** one agent reply carrying a kind, a classification, a reason, a next step, a language, and citations, stored with the patient question as one conversation exchange.
- **Provider output:** structured JSON from Muse Ember 1.1 through the OpenAI-compatible Responses API (pinned in [architecture](../architecture.md)), validated for reply kind, classification, reason, next step, and citations before storage; malformed output follows the fallback rule below.
- **Reply mapping:** a patient message is a question with null classification, reason, and next step. An agent reply maps one classification to one kind: answerable to answer, out_of_scope to refusal, unclear to escalation, and emergency to emergency. Every agent reply stores a non-null reason; nextStep is null on an answer and non-null on a refusal, escalation, or emergency reply.
- **Answer citations:** every answer carries at least one citation. A transcript citation references an existing segment from the same consultation, quotes the stored segment text verbatim, and sets its start time equal to the segment start. A reference citation references a MedicineReference uniquely matched to a medicine named in the visit, uses referenceField `uses`, `warnings`, or `dose`, quotes the selected field text verbatim (one warning entry for `warnings`), and carries no segment, timestamp, or audio. A visit answer stores reason "Answered from this visit."; a reference-only answer stores reason "Answered from the medicine reference only."; a mixed answer stores reason "Answered from this visit and the medicine reference."
- **Reference general-information answers:** a question outside the visit but inside the reference for a medicine named in the visit is answered with its reference citation and the label "General medicine information", and the reply includes "This is general medicine information, not from your visit." Reference data never answers what the clinician prescribed or supplies a missing or unclear prescribed dose.
- **Unclear segments and unconfirmed doses:** an unclear segment is never cited as confirmed support and its raw words are never presented as fact. When a visit instruction is unclear but a matching reference fact is clear, the reply is an answer with the reference citation, states "The recording was not clear about what the clinician said. This is general medicine information, not from your visit.", and does not present the visit instruction as confirmed. When a dose is not stated in the visit, including an unconfirmed dose, the reply never answers with a reference dose as the prescribed dose; [FEAT-009](FEAT-009.md) classifies and escalates it.
- **Original-language quotes:** the answer text, reason, and next step are in the question's language. A citation quote always remains in its original language: the stored transcript text verbatim, or the English reference field. `quoteLanguage` records the original transcript quote's language and is null for a reference field; `quoteTranslation` carries the translation into the reply language when the languages differ and is null otherwise. Medicine names, doses, and units keep their source form.
- **Language and copy:** every patient-visible string, including card copy and fixed conventions, appears in the question's language with the same meaning as the canonical English wording in [FEAT-009](FEAT-009.md).
- **Persistence and ordering:** an accepted request stores the patient question, the agent reply, and the reply citations together; a failed request stores none of them. The conversation is ordered from oldest to newest, with a patient question before its reply. An empty conversation returns an empty message list and shows the hint "Ask a question about what the clinician said." A repeated retry of the same pending question, identified by its client request token, does not store a second exchange.
- **Prerequisites and access:** a follow-up is accepted only with a valid signed link or owning session and while consent is granted and the consultation is not expired, revoked, or deleted. Missing or invalid credentials, an unavailable consultation, a consent state that blocks follow-up, an unready explanation, and expired, revoked, or deleted links each fail without storing a message, and the client shows the matching notice instead of the composer.
- **Fallback:** if the model provider fails, times out, rate-limits, refuses, or returns malformed output after bounded automatic retries within the follow-up latency budget, no question or reply is stored and the explanation and earlier conversation stay. The question remains visible with an inline retry and no partial answer appears. A request rate limit also stores nothing and shows an inline retry. When offline, the composer is disabled and any typed draft remains in memory only; no question, answer, transcript, or conversation is stored offline. Error copy is "We could not get an answer just now. Your question was not sent. Try again." with "Try again" for provider or server failures, "Too many questions at once. Wait a moment and try again." with "Try again" for rate limits, and "You're offline. Reconnect to ask a question." when offline.

**Acceptance Criteria:**
- **Given** a ready Explanation and an empty conversation
  **When** the patient views Consultation Chat
  **Then** the follow-up composer and message list appear with the empty hint "Ask a question about what the clinician said."
- **Given** a question about a term used in the visit
  **When** the patient asks
  **Then** the reply is an answer with a transcript citation showing the quote verbatim and its start time, stored after the patient question.
- **Given** a question outside the visit about a medicine named in the visit and uniquely matched in the reference
  **When** the patient asks
  **Then** the reply is an answer with a reference citation labelled "General medicine information", includes "This is general medicine information, not from your visit.", and has no timestamp or play control.
- **Given** a question about a dose that the visit did not state
  **When** the patient asks
  **Then** the reply is an escalation with the fixed dose-not-stated copy, quotes what the visit did say with a transcript citation when a clear quote exists, offers the escalation card, and never states a reference dose as the prescribed dose.
- **Given** a question in Pidgin
  **When** the agent answers
  **Then** the reply is in Pidgin, the citation quote stays in its original language, and quoteLanguage records that language.
- **Given** a question in Yoruba, Hausa, or Igbo whose source quote is in another language
  **When** the agent answers
  **Then** the reply is in the question's language, the quote stays in its original language, and its translation appears beside it.
- **Given** the clinician's instruction is unclear but the medicine reference is clear
  **When** the patient asks
  **Then** the reply is a reference answer that marks the visit instruction as unconfirmed and does not present it as fact.
- **Given** the model provider fails or times out after bounded retries
  **When** the patient asks a question
  **Then** no question, reply, or citation is stored, the explanation and earlier conversation remain, "We could not get an answer just now. Your question was not sent. Try again." appears with "Try again", and retrying stores one question and one reply.
- **Given** the request is rate limited
  **When** the patient asks a question
  **Then** no message is stored and "Too many questions at once. Wait a moment and try again." appears with "Try again".
- **Given** the connection is lost while the patient composes a question
  **When** the patient views Consultation Chat
  **Then** "You're offline. Reconnect to ask a question." appears, the composer is disabled, the draft stays in memory only, and no question is stored offline.
- **Given** the Explanation is pending or failed, the recording had no usable speech, the transcript has no clinician instructions, or extraction is pending or failed
  **When** the patient views Consultation Chat
  **Then** no follow-up composer or message list appears, no follow-up is accepted, and no escalation or emergency card appears.
- **Given** the conversation has messages
  **When** the patient reloads Consultation Chat
  **Then** the patient questions, agent replies, kinds, classifications, reasons, next steps, and citations appear in the same oldest-to-newest order.
- **Given** the signed link is expired or revoked or the consultation is deleted
  **When** the patient tries to view or send a follow-up
  **Then** the Expired notice with Start a consultation or the Deleted notice with a return to History appears, the composer is hidden, and no message is stored.

**Edge Cases & Failure States:**
- Answer depends on a clear segment and a reference field → the reply cites both and labels the reference portion general medicine information.
- Medicine named in the visit has no unique reference match → no reference citation is used; a transcript-grounded answer is given when available, otherwise the question is classified unclear and escalated.
- Medicine reference is unavailable → the answer uses the transcript only when grounded and never invents a reference fact.
- A dose appears only in an unclear segment → the unconfirmed dose is not answered, no reference dose fills it, and [FEAT-009](FEAT-009.md) escalates it.
- Visit instruction is unclear and no clear reference fact exists → the reply is not a confirmed answer and is escalated.
- Provider failure after bounded retries → no message is stored, the question stays with inline retry, and the existing explanation stays.
- Response is lost after the exchange was stored → retrying the same pending question with its request token returns the stored exchange and stores no duplicate.
- Request rate limit → no message is stored, the inline rate-limit copy appears with retry, and the client waits before retrying.
- Empty, over-limit, or unsupported-language question → the request is rejected and no message is stored, while the composer keeps the text for correction.
- Empty conversation → the message list shows no bubbles and the hint "Ask a question about what the clinician said." while the composer remains available.
- Expired, revoked, or deleted consultation while composing → the Expired or Deleted state replaces the composer and no message is stored.
- Consultation deletion or 14-day retention → stored messages and citations are deleted with the consultation content.
- Offline send attempt → no question is stored or queued for automatic send; the draft stays in memory only.
