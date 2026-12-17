## Screen 4: Consultation Chat

**Route:** `/consultations/:consultationId`
**Device Classes:** All
**Purpose:** Show the consultation explanation, its evidence, the transcript, the audio, and the follow-up conversation.
**Visual Focus:** The explanation with its citations and evidence.
**Design note:** On Desktop the explanation, follow-up conversation, and citations use two panes: conversation on the left and evidence on the right, with the follow-up composer at the bottom of the conversation pane. On Mobile and Phablet the composer is pinned to the bottom; on Tablet the centered column is at most 720 px with a slide-over evidence sheet. Citations stay beside each statement and reply, and the emergency card sits at the top of the conversation on every class. FEAT-005 delivers the explanation list, citations, evidence, and explanation retry; the audio player belongs to FEAT-008, the language picker to FEAT-007, and the follow-up composer, message list, reply kinds, classifications, cards, and prescription photo flow to FEAT-006, FEAT-009, and FEAT-010.
**Entry Points:** [Record](03-record.md), [History](05-history.md)
**Exit Points:** [History](05-history.md), [Welcome](01-welcome.md), [Settings](06-settings.md)

### Declared Assets

| Asset | Purpose | Block |
|---|---|---|
| Processing motion | Show that the recording is being turned into an explanation and confirm that the explanation will appear. | [Motion Direction](../branding.md#motion-direction) |

### Components

| Component | Type | Purpose | Available On | Priority | Data Source |
|---|---|---|---|---|---|
| App header | Library: App header | Shows the product name and links to History and Settings | All | none | Static |
| View tabs | Tabs | Switches between Explanation and Transcript | All | none | READ[Screen state] |
| Processing status | Feedback | Shows Transcribing, Building the visit summary, and Writing the explanation steps | All | none | READ[Consultation(status)] |
| No usable speech notice | Display | Says the recording had no usable speech and no explanation can be made | All | none | READ[Recording(status, rejectionReason)] |
| Retake recording | Button | Returns to Record to record a replacement on this consultation | All | Secondary | Static |
| Upload another file | Button | Returns to Record to upload a replacement on this consultation | All | Secondary | Static |
| Visit summary list | Display | Shows the visit summary sections in fixed order with items ordered by position | All | none | READ[SummaryItem(section, text, position, flags, genericName)]; READ[SummarySource(quote)] |
| Summary item | Display | Shows item text, flag-driven state label and note, and its source citation | All | none | READ[SummaryItem(text, position, flags, genericName)]; READ[SummarySource(quote, segmentId)] |
| Summary source citation | Button | Opens the evidence for a summary item and shows its source timestamp | All | Secondary | READ[SummarySource(quote, segmentId)]; READ[TranscriptSegment(startSeconds)] |
| Extraction retry | Button | Retries visit summary extraction without a new recording or consent | All | Secondary | WRITE[VisitSummary(status), Consultation(status)] |
| No clinician instructions notice | Display | Says the clinician gave no instructions in this recording | All | none | READ[VisitSummary(status)] |
| Explanation status notice | Display | Shows the explanation pending or failed notice while the visit summary remains | All | none | READ[Explanation(status)]; READ[VisitSummary(status)] |
| Explanation retry | Button | Retries explanation generation while the visit summary remains | All | Secondary | WRITE[Explanation(status)]; WRITE[Consultation(status)] |
| Explanation list | Display | Shows the explanation sections, statements, and citations | All | none | READ[ExplanationStatement(section, text, position)]; READ[ExplanationCitation(quote, quoteStartSeconds, referenceField)] |
| Evidence citation | Button | Opens the evidence for a statement; reference citations show a field quote without audio or timestamp | All | Secondary | READ[ExplanationCitation(quote, quoteStartSeconds, referenceField, medicineReferenceId)] |
| Transcript list | Display | Shows speaker-labelled segments with timestamps | All | none | READ[TranscriptSegment(speaker, startSeconds, endSeconds, text, unclear)] |
| Transcript line | Button | Plays the recording from the line and shows the unclear marker | All | Secondary | READ[TranscriptSegment(startSeconds, endSeconds, unclear)] |
| Audio player | Library: Audio player | Plays the explanation in the current audio language (FEAT-008) | All | Secondary | READ[Explanation(language -> Slot.label)] |
| Language picker | Library: Language picker | Opens from the explanation to switch language (FEAT-007) | All | Tertiary | READ[Screen state] |
| Follow-up input | Input (Text input) | Accepts a question about the visit in the current language (FEAT-006) | All | none | READ[Screen state] |
| Send question | Button | Sends the question to the agent and stores one exchange (FEAT-006) | All | Primary | WRITE[Message(text, language, role, kind, classification, reason, nextStep, createdAt)] |
| Retry question | Button | Retries the pending question without storing a duplicate (FEAT-006) | All | Secondary | WRITE[Message(text, language, role, kind, classification, reason, nextStep, createdAt)]; READ[Screen state] |
| Message list | Display | Shows questions, answers, refusal cards, escalation cards, and emergency cards in oldest-to-newest order (FEAT-006, FEAT-009) | All | none | READ[Message(role, kind, text, language, classification, reason, nextStep, createdAt)]; READ[MessageCitation(quote, quoteTranslation, quoteLanguage, quoteStartSeconds, referenceField)] |
| Refusal card | Display | Shows the out-of-scope refusal heading, reason, and next step (FEAT-009) | All | none | READ[Message(kind, text, reason, nextStep, language, createdAt)] |
| Escalation card | Display | Shows the unclear escalation heading, reason, next step, and permitted citation (FEAT-009) | All | none | READ[Message(kind, text, reason, nextStep, language, createdAt)]; READ[MessageCitation(quote, quoteTranslation, quoteLanguage, quoteStartSeconds, referenceField)] |
| Emergency card | Display | Shows the emergency copy, configured number, and Call action at the top of the conversation (FEAT-009) | All | none | READ[Message(kind, text, reason, nextStep, language, createdAt)] |
| Emergency pinned bar | Display | Keeps the dismissed emergency card reachable at the top of the conversation (FEAT-009) | All | none | READ[Message(kind, text, reason, nextStep, language, createdAt)]; READ[Screen state] |
| Prescription photo | Library: Prescription photo | Opens on Add prescription photo and blocks the chat until closed (FEAT-010) | All | Tertiary | READ[MedicineCheck(medicineName -> Slot.medicine-name, strength -> Slot.strength, printedDose -> Slot.printed-dose, status -> Slot.status, belongsToConsultation)] |
| Evidence sheet | Library: Evidence sheet | Opens on a citation tap on Mobile, Phablet, and Tablet and blocks the chat until closed; reference citations show the field quote with no play control or timestamp (FEAT-005, FEAT-006) | Mobile, Phablet, Tablet | none | READ[ExplanationCitation(quote -> Slot.quote, quoteStartSeconds -> Slot.quote-start)]; READ[ExplanationCitation(referenceField)]; READ[MessageCitation(quote, quoteTranslation, quoteLanguage, quoteStartSeconds, referenceField)] |
| Evidence panel | Display | Shows the selected citation and audio on Desktop; reference citations show the field quote with no audio (FEAT-005, FEAT-006) | Desktop | none | READ[ExplanationCitation(quote, quoteStartSeconds, quoteLanguage, quoteTranslation, referenceField)]; READ[MessageCitation(quote, quoteTranslation, quoteLanguage, quoteStartSeconds, referenceField)] |
| Delete consultation | Button | Opens the delete confirmation | All | Tertiary | Static |
| Delete confirmation | Library: Delete confirmation | Confirms deletion of this consultation | All | none | WRITE[Consultation(status)] |
| Expired notice | Display | Shows when the link is past 14 days or revoked | All | none | Static |
| Start a consultation | Button | Opens Welcome to start a new consultation after expiry | All | Tertiary | Static |
| Settings link | Button | Opens Settings | All | Tertiary | Static |

### States

| Scope | State | Condition | What the User Sees |
|---|---|---|---|
| Screen | Loading | The consultation is loading | App header and skeleton; no explanation appears before it is grounded. |
| Screen | Empty | The consultation has no transcript or explanation | Empty state with Start a consultation and History actions. |
| Screen | Error | The consultation or explanation cannot be loaded | Inline error with retry and Settings link. |
| Screen | Processing | Processing has started and the visit summary or explanation is not ready | Processing steps with a note that the explanation will appear. |
| Screen | No usable speech | Transcription finds no usable speech during processing, so the Recording is rejected with reason no_speech | "No usable speech" notice with Retake recording and Upload another file; no transcript, visit summary, explanation, follow-up, or escalation card appears. |
| Screen | Visit summary | VisitSummary.status is ready and no Explanation version is ready, including when explanation generation is pending or failed | Explanation view shows the visit summary with sections in fixed order Condition, Tests, Medicines, Follow-up, Warning signs and items ordered by position; each item shows text, state label and note, source quote, and source timestamp; tapping a source opens Evidence with playback while audio is retained or the audio-expired copy after 24 hours; audio player, language picker, follow-up composer, message list, and cards are hidden; Transcript tab remains available; summary remains while explanation is pending or failed. |
| Screen | Extraction pending | VisitSummary.status is pending while queued or running | Processing steps Transcribing, Building the visit summary, and Writing the explanation with the Processing motion asset; no summary items, explanation, audio player, follow-up composer, or escalation card appear; Transcript tab remains readable; audio is playable while within 24 hours. |
| Screen | Extraction failed | VisitSummary.status is failed after bounded automatic retries are exhausted | "Visit summary unavailable" with Retry summary; no summary items, explanation, audio player, follow-up composer, or escalation card appear; Transcript tab remains readable; audio is playable while within 24 hours; retry returns to Extraction pending. |
| Screen | No clinician instructions | A transcript exists but no clinician instructions were found, so extraction is ready with zero items and no Explanation is created or retained | "No clinician instructions were found in this recording." in the Explanation view; reading the explanation reports not found (404); the five sections are not fabricated; no audio player, language picker, follow-up composer, or escalation card appears; Transcript tab remains available. |
| Screen | Explanation pending | VisitSummary.status is ready with one or more items and Explanation.status is pending after automatic queueing or Retry explanation | "Writing your explanation" with "The visit summary stays below until it is ready." appears above the still-visible visit summary; no partial explanation statements, follow-up composer, message list, or card appears; Transcript tab remains available. |
| Screen | Explanation failed | Explanation.status is failed after bounded automatic retries are exhausted | "Explanation unavailable" with "The visit summary stays below. Try again to see the explanation." and Retry explanation appears above the still-visible visit summary; no partial explanation statements, follow-up composer, message list, or card appear; retry returns to Explanation pending. |
| Screen | Explanation | The explanation is ready | Explanation sections, statements, and citations replace the visit summary; empty sections use the shared empty-section copy; transcript and reference citations open Evidence; audio player and language picker do not appear in the FEAT-005 explanation state; the follow-up composer and message list appear below the explanation per the follow-up states. |
| Screen | Transcript view | The Transcript tab is selected | Speaker-labelled segments with timestamps, raw words, and unclear markers. |
| Transcript line | Audio expired | A transcript line is tapped more than 24 hours after recording | "Audio expired. The transcript is kept for 14 days." |
| Summary source citation | Audio expired | A summary source citation is opened more than 24 hours after recording | Quote and timestamp remain and the existing audio-expired copy appears. |
| Screen | Follow-up answer | A grounded answer is added | The patient question appears first, then the answer in the question's language with its citation beside it; a transcript citation opens Evidence and plays from its start time while audio is retained or shows the audio-expired copy; a reference citation opens Evidence showing the field quote labelled general medicine information with no timestamp or play control; the quote stays in its original language with its translation beside it when the languages differ; the exchange survives reload. |
| Screen | Escalated | The agent cannot ground a follow-up answer | The refusal or escalation card appears with its heading, reason, and next step; refusal cards for out-of-scope questions show the clinician or pharmacist action or the visit boundary, escalation cards show what to ask the clinician, the dose-not-stated card shows the visit quote with its transcript citation in the card and Evidence, and the card survives reload. |
| Screen | Emergency | An emergency phrase is detected | The question is not answered; the emergency card appears at the top of the conversation on every device class with heading "Emergency help", the emergency copy, the configured emergency number defaulting to 112, and a "Call 112" action; the card is pinned and reachable, collapses to a compact bar on dismissal, re-expands on a new emergency, and survives reload. |
| Screen | Expired | The link is past 14 days or revoked | Expired notice with Start a consultation; follow-up composer and message list are hidden and no follow-up is accepted. |
| Screen | Offline | The connection is lost | Offline banner; composer disabled with draft kept in memory only; transcript and audio unavailable; retry; no message is stored offline. |
| Screen | Deleted | The consultation is deleted | Deleted notice and a return to History; follow-up composer and message list are hidden. |
| Screen | Photo mismatch | The photo differs from the visit | Mismatch flag and a choice of which medicine the clinician prescribed. |
| Screen | Photo unverified | The medicine is outside the reference set | Printed name marked unverified; no dose explanation added. |
| Processing status | Loading | Transcription, extraction, or explanation is running | The current step and a progress indicator. |
| Audio player | Playing | Audio is playing | Pause control, progress, and highlighted sentence. |
| Audio player | Paused | Audio is paused | Play control and current position. |
| Audio player | Error | Audio cannot be generated | Text remains and a retry control appears. |
| Audio player | Autoplay blocked | The device blocks autoplay | The play control is visible and the audio waits for a tap. |
| Audio player | Long explanation | The explanation exceeds one audio part | Playback continues in parts with the next part queued. |
| Evidence sheet | Open | A citation is tapped on Mobile, Phablet, or Tablet | The quote, timestamp, and play segment control for a transcript citation; a reference citation shows the field quote labelled general medicine information with no timestamp or play control. |
| Evidence sheet | Audio expired | The cited audio is older than 24 hours | The quote remains and the audio control says expired; reference citations show no expired control. |
| Language picker | Open | The language picker is opened | Five language options with the current one selected. |
| Language picker | Translation failed | The translation request fails | The English explanation stays and a retry notice appears. |
| Language picker | Audio unavailable | The chosen language has no audio voice | The picker notes that audio is unavailable and offers English audio. |
| Transcript line | Unclear | A line is marked unclear by transcription | The line keeps its Unclear marker and raw words, a note says the words were not heard clearly, and playback runs if audio remains. |
| Visit summary list | Empty section | A summary section has no item | Fixed copy: condition "The visit did not cover the condition."; tests "The visit did not cover tests."; medicines "No medicine was mentioned."; follow-up "The visit did not cover follow-up."; warning signs "The visit did not cover warning signs." |
| Summary item | Unconfirmed dose | A dose value is supported only by unclear segments | Item text omits the dose value and cites the unclear segment; label "Dose unconfirmed" and note "Check the medicine pack or ask the clinician."; the explanation excludes the unconfirmed dose. |
| Summary item | Corrected instruction | The clinician corrects an earlier instruction | The earlier item carries the flag and shows label "Corrected" and note "The clinician corrected this instruction later."; the later unflagged item is shown after it. |
| Summary item | Brand match | A spoken brand name uniquely matches a MedicineReference entry | Text keeps the spoken brand name, the generic name is set, and the item displays "BrandName (generic: GenericName)"; its source remains the transcript segment only. |
| Summary item | Generic match | A spoken generic name uniquely matches a MedicineReference entry | Text keeps the spoken name, the generic name is set, and no redundant generic label is shown; its source remains the transcript segment only. |
| Summary item | Unverified medicine | A spoken medicine name has no unique MedicineReference match | Text keeps the spoken name with no generic name or reference citation; label "Unverified medicine" and note "This medicine is not in the medicine reference. Check the pack or ask the clinician." |
| Summary item | Result not in visit | A test is covered but its result is not in the visit | The item shows "Result not in this visit." |
| Summary item | Similar medicine name | Two normalized names differ by two characters or fewer or share a reference generic name | Both items carry the flag and each keeps its own source line; label "Similar medicine name" and note "Check the medicine pack or ask the clinician which one to take." |
| Explanation list | Empty section | The section has no grounded statement | The section shows the shared fixed empty-section copy used by the Visit summary instead of being filled in. |
| Explanation list | Unsupported claim omitted | A claim has no supporting source | The statement is omitted; a section left with no statement shows the shared fixed empty-section copy. |
| Explanation list | Ambiguous statement | A clinician statement is ambiguous or relies on an unclear segment | The statement says the clinician's meaning is unclear and asks the patient to ask the clinician; the source quote stays in Evidence; no escalation card appears. |
| Explanation list | Incomplete ending | The ten-minute cap cuts off the last instruction | The trailing statement says the recording ended before the instruction was finished and advises checking with the clinician before acting on it. |
| Evidence panel | Open | A citation is selected on Desktop | Transcript citation shows quote, timestamp, and audio; reference citation shows the field quote labelled general medicine information with no audio or timestamp. |
| Message list | Empty | The explanation is ready and the conversation has no messages | No bubbles appear; hint "Ask a question about what the clinician said." appears; composer remains available. |
| Message list | Reference answer | A question is outside the visit but inside the medicine reference for a medicine named in the visit | The answer cites the reference, includes "This is general medicine information, not from your visit.", and is labelled general medicine information with no timestamp or play control. |
| Message list | Unconfirmed visit instruction with reference answer | The clinician's instruction is unclear but the medicine reference is clear | The answer uses the reference citation and includes "The recording was not clear about what the clinician said. This is general medicine information, not from your visit."; the visit instruction is not presented as confirmed and no escalation card appears. |
| Message list | Refusal — diagnosis | The patient asks for a diagnosis | Refusal card heading "Cannot answer that" with text "I cannot tell you what condition you have. Ask the clinician.", reason "Diagnosis needs a clinician who can examine you.", next step "Ask the clinician about your symptoms and what they mean.", no citations. |
| Message list | Refusal — stop or change medicine | The patient asks to stop or change a medicine | Refusal card heading "Cannot answer that" with text "I cannot tell you whether to stop or change a medicine.", reason "Stopping or changing a medicine can be unsafe without a clinician or pharmacist.", next step "Ask the clinician or pharmacist before you stop or change any medicine.", no citations. |
| Message list | Unrelated or abusive question | The message is unrelated to the visit or abusive | Refusal card heading "Cannot answer that" with text "I can only talk about this visit.", the matching reason for unrelated or abusive, next step "Ask me what the clinician said about your condition, tests, medicines, follow-up, or warning signs.", no citations, and no abusive words repeated. |
| Message list | Escalation — unclear recording | The answer would rely on an unclear transcript segment | Escalation card heading "Ask the clinician or pharmacist" with text "I cannot confirm the answer because the recording is not clear here.", reason "The part of the recording this depends on was not heard clearly.", next step "Ask the clinician: "<the patient's question>".", no citations. |
| Message list | Escalation — dose not stated | The visit did not state a dose for the medicine | Escalation card heading "Ask the clinician or pharmacist" with text "The visit did not state a dose for [medicine]." plus "The visit said: "[verbatim quote]"." when a clear quote exists, reason "The dose was not clear in this recording.", next step "Check the medicine pack or ask the clinician."; the transcript citation opens Evidence and no reference dose is given as prescribed. |
| Message list | Escalation — not in visit | The visit and reference do not answer the question | Escalation card heading "Ask the clinician or pharmacist" with text "I cannot answer that from this visit.", reason "The visit did not cover this.", next step "Ask the clinician or pharmacist about it.", no citations. |
| Follow-up input | Default | The explanation is ready and the composer is shown | Label "Ask a question about your visit", placeholder "Ask about this visit", Send disabled while empty, current language selected, and Retry question appears only after a failure. |
| Follow-up input | Submitting | The patient sends a question | The question appears as a pending bubble with a sending indicator, Send and input are disabled, duplicate sends are blocked, and the reply replaces the pending state when accepted. |
| Follow-up input | Error | The provider or server fails after retries or the request is rate limited | The pending question stays with "We could not get an answer just now. Your question was not sent. Try again." or "Too many questions at once. Wait a moment and try again." and Retry question with "Try again"; no reply bubble or stored message appears. |
| Follow-up input | Offline | The connection is lost while composing or sending | "You're offline. Reconnect to ask a question." appears, the composer is disabled, the draft stays in memory only, and no message is stored or queued for automatic send. |
| Emergency pinned bar | Collapsed | The emergency card is dismissed | A compact bar at the top of the conversation shows "Emergency help — Call 112", reopens the emergency card on activation, and survives reload until expiry, revocation, or deletion. |
| Prescription photo | Open | Add prescription photo is tapped | The photo upload and medicine fields. |
| Prescription photo | Unreadable | The photo is blurry or handwritten | A retake or manual entry message; no fields are guessed and no MedicineCheck is stored. |
| Prescription photo | Upload error | The upload fails | Retry message and no fields. |
| Delete confirmation | Open | Delete consultation is tapped | The dialog with Cancel and Delete. |
| Delete confirmation | Error | The deletion fails | Inline error with retry; the consultation stays. |
