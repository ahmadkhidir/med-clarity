## Screen 4: Consultation Chat

**Route:** `/consultations/:consultationId`
**Device Classes:** All
**Purpose:** Show the consultation explanation, its evidence, the transcript, the audio, and the follow-up conversation.
**Visual Focus:** The explanation with its citations and evidence.
**Design note:** On Desktop the explanation and evidence share two panes; on Mobile, Phablet, and Tablet the evidence opens as a sheet over the chat. Citations stay beside each statement. FEAT-005 delivers the explanation list, citations, evidence, and explanation retry; the audio player belongs to FEAT-008, the language picker to FEAT-007, and the follow-up composer, message list, and prescription photo flow to FEAT-006, FEAT-009, and FEAT-010.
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
| Follow-up input | Input (Text input) | Accepts a question about the visit (FEAT-006) | All | none | READ[Screen state] |
| Send question | Button | Sends the question to the agent (FEAT-006) | All | Primary | WRITE[Message(text, language, role, kind, createdAt)] |
| Message list | Display | Shows questions, answers, refusals, escalation cards, and emergency cards (FEAT-006, FEAT-009) | All | none | READ[Message(role, kind, text, language, classification, reason, nextStep, createdAt)]; READ[MessageCitation(quote, quoteStartSeconds, referenceField)] |
| Prescription photo | Library: Prescription photo | Opens on Add prescription photo and blocks the chat until closed (FEAT-010) | All | Tertiary | READ[MedicineCheck(medicineName -> Slot.medicine-name, strength -> Slot.strength, printedDose -> Slot.printed-dose, status -> Slot.status, belongsToConsultation)] |
| Evidence sheet | Library: Evidence sheet | Opens on a citation tap on Mobile, Phablet, and Tablet and blocks the chat until closed; reference citations show the field quote with no play control or timestamp | Mobile, Phablet, Tablet | none | READ[ExplanationCitation(quote -> Slot.quote, quoteStartSeconds -> Slot.quote-start)]; READ[ExplanationCitation(referenceField)] |
| Evidence panel | Display | Shows the selected citation and audio on Desktop; reference citations show the field quote with no audio | Desktop | none | READ[ExplanationCitation(quote, quoteStartSeconds, quoteLanguage, referenceField)] |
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
| Screen | Visit summary | VisitSummary.status is ready and no Explanation version is ready, including when explanation generation is pending or failed | Explanation view shows the visit summary with sections in fixed order Condition, Tests, Medicines, Follow-up, Warning signs and items ordered by position; each item shows text, state label and note, source quote, and source timestamp; tapping a source opens Evidence with playback while audio is retained or the audio-expired copy after 24 hours; audio player, language picker, and follow-up composer are hidden; Transcript tab remains available; summary remains while explanation is pending or failed. |
| Screen | Extraction pending | VisitSummary.status is pending while queued or running | Processing steps Transcribing, Building the visit summary, and Writing the explanation with the Processing motion asset; no summary items, explanation, audio player, follow-up composer, or escalation card appear; Transcript tab remains readable; audio is playable while within 24 hours. |
| Screen | Extraction failed | VisitSummary.status is failed after bounded automatic retries are exhausted | "Visit summary unavailable" with Retry summary; no summary items, explanation, audio player, follow-up composer, or escalation card appear; Transcript tab remains readable; audio is playable while within 24 hours; retry returns to Extraction pending. |
| Screen | No clinician instructions | A transcript exists but no clinician instructions were found, so extraction is ready with zero items and no Explanation is created or retained | "No clinician instructions were found in this recording." in the Explanation view; reading the explanation reports not found (404); the five sections are not fabricated; no audio player, language picker, follow-up composer, or escalation card appears; Transcript tab remains available. |
| Screen | Explanation pending | VisitSummary.status is ready with one or more items and Explanation.status is pending after automatic queueing or Retry explanation | "Writing your explanation" with "The visit summary stays below until it is ready." appears above the still-visible visit summary; no partial explanation statements appear; Transcript tab remains available. |
| Screen | Explanation failed | Explanation.status is failed after bounded automatic retries are exhausted | "Explanation unavailable" with "The visit summary stays below. Try again to see the explanation." and Retry explanation appears above the still-visible visit summary; no partial explanation statements or escalation card appear; retry returns to Explanation pending. |
| Screen | Explanation | The explanation is ready | Explanation sections, statements, and citations replace the visit summary; empty sections use the shared empty-section copy; transcript and reference citations open Evidence; audio player, language picker, and follow-up composer do not appear in the FEAT-005 explanation state. |
| Screen | Transcript view | The Transcript tab is selected | Speaker-labelled segments with timestamps, raw words, and unclear markers. |
| Transcript line | Audio expired | A transcript line is tapped more than 24 hours after recording | "Audio expired. The transcript is kept for 14 days." |
| Summary source citation | Audio expired | A summary source citation is opened more than 24 hours after recording | Quote and timestamp remain and the existing audio-expired copy appears. |
| Screen | Follow-up answer | A cited answer is added | The answer appears with its citation; tapping the citation opens Evidence. |
| Screen | Escalated | The agent cannot ground a follow-up answer | Escalation banner with what to ask the clinician or pharmacist; escalation cards belong to follow-up interactions. |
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
| Message list | Reference answer | A question is outside the visit but inside the medicine reference | The answer cites the reference and is labelled general medicine information. |
| Message list | Unrelated question | The question is unrelated to the visit | The agent says it can only discuss this visit. |
| Prescription photo | Open | Add prescription photo is tapped | The photo upload and medicine fields. |
| Prescription photo | Unreadable | The photo is blurry or handwritten | A retake or manual entry message; no fields are guessed and no MedicineCheck is stored. |
| Prescription photo | Upload error | The upload fails | Retry message and no fields. |
| Delete confirmation | Open | Delete consultation is tapped | The dialog with Cancel and Delete. |
| Delete confirmation | Error | The deletion fails | Inline error with retry; the consultation stays. |
