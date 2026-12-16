## Screen 4: Consultation Chat

**Route:** `/consultations/:consultationId`
**Device Classes:** All
**Purpose:** Show the consultation explanation, its evidence, the transcript, the audio, and the follow-up conversation.
**Visual Focus:** The explanation with its citations, and the follow-up composer.
**Design note:** On Desktop the explanation and evidence share two panes; on Mobile, Phablet, and Tablet the evidence opens as a sheet over the chat. Citations stay beside each statement.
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
| Processing status | Feedback | Shows transcribing, summarizing, and explaining steps | All | none | READ[Consultation(status)] |
| No usable speech notice | Display | Says the recording had no usable speech and no explanation can be made | All | none | READ[Recording(status, rejectionReason)] |
| Retake recording | Button | Returns to Record to record a replacement on this consultation | All | Secondary | Static |
| Upload another file | Button | Returns to Record to upload a replacement on this consultation | All | Secondary | Static |
| Explanation list | Display | Shows the explanation sections and statements | All | none | READ[ExplanationStatement(section, text, position)]; READ[ExplanationCitation(quote, quoteStartSeconds, referenceField)] |
| Evidence citation | Button | Opens the evidence for a statement | All | Secondary | READ[ExplanationCitation(quote, quoteStartSeconds)] |
| Transcript list | Display | Shows speaker-labelled segments with timestamps | All | none | READ[TranscriptSegment(speaker, startSeconds, endSeconds, text, unclear)] |
| Transcript line | Button | Plays the recording from the line and shows the unclear marker | All | Secondary | READ[TranscriptSegment(startSeconds, endSeconds, unclear)] |
| Audio player | Library: Audio player | Plays the explanation in the current audio language | All | Secondary | READ[Explanation(language -> Slot.label)] |
| Language picker | Library: Language picker | Opens from the explanation to switch language | All | Tertiary | READ[Screen state] |
| Follow-up input | Input (Text input) | Accepts a question about the visit | All | none | READ[Screen state] |
| Send question | Button | Sends the question to the agent | All | Primary | WRITE[Message(text, language, role, kind, createdAt)] |
| Message list | Display | Shows questions, answers, refusals, escalation cards, and emergency cards | All | none | READ[Message(role, kind, text, language, classification, reason, nextStep, createdAt)]; READ[MessageCitation(quote, quoteStartSeconds, referenceField)] |
| Prescription photo | Library: Prescription photo | Opens on Add prescription photo and blocks the chat until closed | All | Tertiary | READ[MedicineCheck(medicineName -> Slot.medicine-name, strength -> Slot.strength, printedDose -> Slot.printed-dose, status -> Slot.status, belongsToConsultation)] |
| Evidence sheet | Library: Evidence sheet | Opens on a citation tap on Mobile, Phablet, and Tablet and blocks the chat until closed | Mobile, Phablet, Tablet | none | READ[ExplanationCitation(quote -> Slot.quote, quoteStartSeconds -> Slot.quote-start)] |
| Evidence panel | Display | Shows the selected citation and audio on Desktop | Desktop | none | READ[ExplanationCitation(quote, quoteStartSeconds, quoteLanguage)] |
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
| Screen | Processing | Processing has started and the explanation is not ready | Processing steps with the Processing motion asset and a note that the explanation will appear. |
| Screen | No usable speech | Transcription finds no usable speech during processing, so the Recording is rejected with reason no_speech | "No usable speech" notice with Retake recording and Upload another file; no transcript, explanation, or follow-up appears. |
| Screen | Explanation | The explanation is ready | Explanation sections, citations, audio player, and follow-up composer. |
| Screen | Transcript view | The Transcript tab is selected | Speaker-labelled segments with timestamps, raw words, and unclear markers. |
| Transcript line | Audio expired | A transcript line is tapped more than 24 hours after recording | "Audio expired. The transcript is kept for 14 days." |
| Screen | Follow-up answer | A cited answer is added | The answer appears with its citation; tapping the citation opens Evidence. |
| Screen | Escalated | The agent cannot ground an answer | Escalation banner with what to ask the clinician or pharmacist. |
| Screen | Emergency | An emergency phrase is detected | Emergency card with the local emergency number. |
| Screen | Expired | The link is past 14 days or revoked | Expired notice with Start a consultation. |
| Screen | Offline | The connection is lost | Offline banner; transcript and audio unavailable; retry. |
| Screen | Deleted | The consultation is deleted | Deleted notice and a return to History. |
| Screen | Photo mismatch | The photo differs from the visit | Mismatch flag and a choice of which medicine the clinician prescribed. |
| Screen | Photo unverified | The medicine is outside the reference set | Printed name marked unverified; no dose explanation added. |
| Processing status | Loading | Transcription, extraction, or explanation is running | The current step and a progress indicator. |
| Audio player | Playing | Audio is playing | Pause control, progress, and highlighted sentence. |
| Audio player | Paused | Audio is paused | Play control and current position. |
| Audio player | Error | Audio cannot be generated | Text remains and a retry control appears. |
| Audio player | Autoplay blocked | The device blocks autoplay | The play control is visible and the audio waits for a tap. |
| Audio player | Long explanation | The explanation exceeds one audio part | Playback continues in parts with the next part queued. |
| Evidence sheet | Open | A citation is tapped on Mobile, Phablet, or Tablet | The quote, timestamp, and play segment control. |
| Evidence sheet | Audio expired | The cited audio is older than 24 hours | The quote remains and the audio control says expired. |
| Language picker | Open | The language picker is opened | Five language options with the current one selected. |
| Language picker | Translation failed | The translation request fails | The English explanation stays and a retry notice appears. |
| Language picker | Audio unavailable | The chosen language has no audio voice | The picker notes that audio is unavailable and offers English audio. |
| Transcript line | Unclear | A line is marked unclear by transcription | The line keeps its Unclear marker and raw words, a note says the words were not heard clearly, and playback runs if audio remains. |
| Explanation list | Empty section | A section has no grounded item | The section says the visit did not cover it. |
| Explanation list | Unsupported claim omitted | A claim has no source | The statement is omitted and the section says the visit did not cover it. |
| Explanation list | Unconfirmed dose | A dose appears only in an unclear segment | The dose is marked unconfirmed and the patient is asked to check the pack or clinician. |
| Message list | Reference answer | A question is outside the visit but inside the medicine reference | The answer cites the reference and is labelled general medicine information. |
| Message list | Unrelated question | The question is unrelated to the visit | The agent says it can only discuss this visit. |
| Prescription photo | Open | Add prescription photo is tapped | The photo upload and medicine fields. |
| Prescription photo | Unreadable | The photo is blurry or handwritten | A retake or manual entry message; no fields are guessed and no MedicineCheck is stored. |
| Prescription photo | Upload error | The upload fails | Retry message and no fields. |
| Delete confirmation | Open | Delete consultation is tapped | The dialog with Cancel and Delete. |
| Delete confirmation | Error | The deletion fails | Inline error with retry; the consultation stays. |
