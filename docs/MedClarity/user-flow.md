# User Flows

## Flow Inventory

| # | Flow Name | Persona | Entry Point | Outcome | Related Features |
|---|---|---|---|---|---|
| 1 | Record a consultation and get the first explanation | Folake Adebayo | Welcome | A grounded explanation with citations and evidence | FEAT-001, FEAT-002, FEAT-003, FEAT-004, FEAT-005, FEAT-007, FEAT-008 |
| 2 | Ask a follow-up and receive a safe answer | Ngozi Nwosu | Consultation Chat | A cited answer, refusal, escalation, or emergency card | FEAT-005, FEAT-006, FEAT-008, FEAT-009 |
| 3 | Confirm a medicine from a prescription photo | Hauwa Sani | Consultation Chat | Medicine fields confirmed, flagged, or marked unverified | FEAT-004, FEAT-005, FEAT-010 |
| 4 | Resume a past consultation | Ngozi Nwosu | History | A past consultation reopened or deleted | FEAT-003, FEAT-005, FEAT-008, FEAT-011 |
| 5 | Adjust language, reading, and motion preferences | Folake Adebayo | Settings | Preferences applied to the current and new consultations | FEAT-007, FEAT-008, FEAT-012 |
| 6 | Review the transcript and replay a line | Folake Adebayo | Consultation Chat | A speaker-labelled transcript reviewed, or a line played from the recording | FEAT-003, FEAT-005, FEAT-008 |

## Flow 1: Record a consultation and get the first explanation

**Persona:** Folake Adebayo
**Entry Point:** Welcome
**Outcome:** A grounded explanation with citations and evidence

### Diagram

```mermaid
flowchart TD
    Start([Screen: Welcome]) --> TapStart[Tap Start a consultation]
    TapStart --> Consent[Screen: Consent]
    Consent --> ConsentOk{Consent complete?}
    ConsentOk -- No --> ConsentBlocked[Inline: Consent required or recording blocked]
    ConsentBlocked --> Start
    ConsentOk -- Yes --> Record[Screen: Record]
    Record --> InputChoice{Record live or upload?}
    InputChoice -- Record live --> RecAction[Tap record]
    InputChoice -- Upload --> UploadAction[Choose an audio file]
    RecAction --> RecState[Inline: Recording indicator and timer]
    RecState --> Stop[Tap stop or reach 10 minutes]
    Stop --> AudioOk{Audio accepted?}
    UploadAction --> AudioOk
    AudioOk -- No --> AudioProblem[Inline: No audible speech or reason shown with retake or upload]
    AudioProblem --> Record
    AudioOk -- Yes --> Chat[Screen: Consultation Chat]
    Chat --> Processing[Inline: Processing steps]
    Processing --> Transcribe[API: Transcribe audio]
    Transcribe --> TranscriptOk{Transcript ready?}
    TranscriptOk -- No --> SpeechFound{Usable speech found?}
    SpeechFound -- No --> NoSpeech[Inline: No usable speech with retake or upload]
    NoSpeech --> Record
    SpeechFound -- Yes, provider failed --> TranscriptProblem[Inline: Transcript unavailable and retry]
    TranscriptProblem --> Transcribe
    TranscriptOk -- Yes --> Extract[API: Extract instructions and write explanation]
    Extract --> Extracted{Extraction ready?}
    Extracted -- No, retries exhausted --> ExtractionFailed[Inline: Visit summary unavailable with Retry summary]
    ExtractionFailed --> RetrySummary[Tap Retry summary]
    RetrySummary --> Extract
    Extracted -- Yes, no clinician instructions --> NoInstructions[Inline: No clinician instructions notice]
    NoInstructions --> Outcome
    Extracted -- Yes --> Summary[Inline: Visit summary in Explanation view]
    Summary --> ExplanationPending[Inline: Writing your explanation with summary kept]
    ExplanationPending --> ExplanationReady{Explanation ready?}
    ExplanationReady -- No, retries exhausted --> ExplanationFailed[Inline: Explanation unavailable with Retry explanation and summary kept]
    ExplanationFailed --> RetryExplanation[Tap Retry explanation]
    RetryExplanation --> ExplanationPending
    ExplanationReady -- Yes --> Explained[Inline: Explanation replaces summary with citations and evidence]
    Explained --> Next{Use FEAT-008 audio or FEAT-007 language?}
    Next -- Play audio --> Play[Inline: Audio plays]
    Next -- Change language --> LangSheet[Sheet: Language picker]
    LangSheet --> Translated[Inline: Explanation in new language]
    Next -- Not in FEAT-005 --> Outcome
    Play --> Outcome([Screen: Consultation Chat])
    Translated --> Outcome
```

### Walkthrough

**Happy path:**

1. `Welcome` shows the product name, the non-diagnostic boundary, the language control, "Start a consultation", and "Past consultations".
2. Folake taps "Start a consultation". `Consent` opens with what is recorded, the 24-hour audio retention, the 14-day transcript retention, who can access it, how to delete it, and the consent script.
3. Folake confirms her consent, and the clinician reads the same screen and approves.
4. `Record` opens with the live recorder and the upload option. Folake taps record, and the screen shows the recording indicator and timer.
5. At eight minutes she taps stop. The audio passes the speech check and uploads. `Consultation Chat` opens with the processing steps.
6. `Consultation Chat` shows the steps Transcribing, Building the visit summary, and Writing the explanation in order as each becomes current, with the Processing motion asset.
7. When extraction completes, the visit summary appears in the Explanation view in the fixed section order Condition, Tests, Medicines, Follow-up, Warning signs, with items ordered by position. Each item shows its text, flag-driven state label and note, source quote, and source timestamp. Explanation generation starts automatically in pending status, and "Writing your explanation" with "The visit summary stays below until it is ready." appears above the summary. The audio player, language picker, and follow-up composer stay hidden while only the summary and pending notice are shown, and the Transcript tab remains available.
8. An Explanation replaces the summary once ready, with five sections: the condition as stated, tests, medicines, follow-up, and warning signs. Each statement has a quote and timestamp or a reference field, flag-derived caveats follow the statement text conventions in FEAT-005, and a section with no grounded statement uses the shared empty-section copy.
9. Folake taps a transcript citation and the Evidence sheet or panel opens with the quote, timestamp, and play segment control while audio is retained; a reference citation shows the field quote labelled general medicine information with no audio or timestamp.
10. Outcome: `Consultation Chat` shows the grounded explanation, citations, and evidence. Audio playback belongs to FEAT-008 and language switching to FEAT-007: when those features are present, the audio control reads the explanation and the language picker opens from the explanation.

**Alternate path A: Consent is incomplete.** At step 3, if Folake does not confirm or the clinician declines, `Consent` shows "Consent required" or "Recording blocked", the recorder stays off, and the screen returns to `Welcome`.

**Alternate path B: Upload instead of live recording.** At step 4, Folake chooses "Upload a recording", selects a file within ten minutes, and the flow continues at step 5.

**Alternate path C: Audio is not accepted.** At step 4 or step 5, if the microphone is denied, the file exceeds ten minutes, or the upload speech check finds no audible speech, `Record` shows the reason with the retake or upload option, and the flow returns to step 4. A rejected recording is replaced by the next upload on the same consultation with the same consent and signed link.

**Alternate path D: Transcript is not ready.** At step 6, if transcription fails because the provider is unavailable or the device is offline, `Consultation Chat` shows "Transcript unavailable" with a retry control, keeps the audio for 24 hours, and produces no explanation until the transcript is ready.

**Alternate path E: No usable speech is detected during processing.** At step 6, `Consultation Chat` shows the existing No usable speech notice with Retake recording and Upload another file. The Recording is rejected with reason no_speech; no transcript, visit summary, explanation, follow-up, or escalation card appears. Choosing either action returns to step 4 on the same consultation, consent record, and signed link; the rejected Recording is replaced by the new attempt.

**Alternate path F: Visit summary extraction fails.** At step 6, if extraction fails after bounded automatic retries, `Consultation Chat` shows "Visit summary unavailable" with Retry summary. No summary items, explanation, audio player, follow-up composer, or escalation card appear; the Transcript tab remains readable and audio plays while within 24 hours. Selecting Retry summary reuses the stored transcript without a new recording or consent while the signed link is valid, the consultation is not deleted or revoked, and the transcript is within 14-day retention; it returns the summary to pending and the consultation to processing. A repeated failure returns both to failed with the unavailable notice and Retry summary.

**Alternate path G: Transcript has no clinician instructions.** At step 7, extraction is ready with zero items, no Explanation is created or retained, and reading the explanation reports not found (404). `Consultation Chat` shows "No clinician instructions were found in this recording." in the Explanation view. The five sections are not fabricated; no audio player, language picker, follow-up composer, or escalation card appears; the Transcript tab remains available.

**Alternate path H: Change language instead of playing audio.** At step 10, if FEAT-007 is present and Folake opens the `Language picker`, chooses Yoruba, and applies it, the explanation reloads in Yoruba with the original quotes and their translations. The audio control states that Yoruba audio is unavailable and offers English audio. If translation fails, the explanation stays in English and a retry notice appears.

**Alternate path I: Explanation is pending or fails.** At step 7 and step 8, the explanation is pending while generation runs and the visit summary remains visible with the pending notice. If explanation generation fails after bounded automatic retries, the notice changes to "Explanation unavailable" with "The visit summary stays below. Try again to see the explanation." and "Retry explanation" while the visit summary remains. No partial explanation text or escalation card appears. Selecting Retry explanation returns the explanation to pending and the Consultation to processing while the signed link, consultation, and transcript are retained; a repeated failure returns to the failed notice.

### States & Overlays Referenced

| Screen or Overlay | States |
|---|---|
| Welcome | First visit, returning visit |
| Consent | Awaiting patient, awaiting clinician, approved, declined |
| Record | Ready, recording, paused, upload, microphone denied, no audible speech, over ten minutes, offline |
| Consultation Chat | Processing (Transcribing, Building the visit summary, Writing the explanation), no usable speech, visit summary, extraction pending, extraction failed, no clinician instructions, explanation pending, explanation failed with Retry explanation, explanation, transcript unavailable, expired link, offline, audio error |
| Language picker | Open, language selected, audio unavailable, translation failed |

## Flow 2: Ask a follow-up and receive a safe answer

**Persona:** Ngozi Nwosu
**Entry Point:** Consultation Chat
**Outcome:** A cited answer, refusal, escalation, or emergency card

### Diagram

```mermaid
flowchart TD
    Start([Screen: Consultation Chat]) --> Ready{Explanation ready?}
    Ready -- No --> NoFollow[Composer and message list hidden]
    NoFollow --> Outcome([Screen: Consultation Chat])
    Ready -- Yes --> Conversation[Message list shows history and empty hint]
    Conversation --> Ask[Type or speak a question in the current language]
    Ask --> Send[Tap Send]
    Send --> Service{Service available?}
    Service -- No --> Error[Inline: Question not sent with Try again]
    Error --> Ask
    Service -- Offline --> Offline[Inline: Offline banner and disabled composer]
    Offline --> Ask
    Service -- Yes --> Classify{Classification}
    Classify -- Answerable visit --> Answer[Inline: Answer with transcript citation]
    Classify -- Answerable reference --> RefAnswer[Inline: Reference answer labelled general medicine information]
    Classify -- Out of scope --> Refusal[Inline: Refusal card]
    Classify -- Unclear --> Escalation[Inline: Escalation card]
    Classify -- Emergency --> Emergency[Inline: Emergency card pinned at top]
    Answer --> Cite[Tap citation]
    RefAnswer --> Cite
    Cite --> Evidence[Sheet or pane: Evidence]
    Evidence --> End([Screen: Consultation Chat])
    Refusal --> End
    Escalation --> End
    Emergency --> End
```

### Walkthrough

**Happy path:**

1. With a ready Explanation, `Consultation Chat` shows the explanation, the message list with the empty hint "Ask a question about what the clinician said." when there are no messages, and the composer in the current language.
2. Ngozi types a question about the visit and taps Send. The question appears pending, and an accepted exchange stores and shows the patient question followed by the agent reply from oldest to newest.
3. The agent classifies the question answerable and returns an answer in the question's language with a transcript citation quoting the original words and start time. A general reference fact is labelled "General medicine information" and includes "This is general medicine information, not from your visit."
4. Ngozi taps the citation. Evidence opens as a sheet on Mobile, Phablet, and Tablet and in the right pane on Desktop; a transcript citation plays from its start time while audio is retained, and a reference citation shows the field quote with no timestamp or play control. When the reply and quote languages differ, the translation appears beside the original quote.
5. Reloading the conversation restores the same questions, replies, cards, and citations in order.
6. Outcome: a grounded reply with its source, or a card with the next step.

**Alternate path A: The answer relies on an unclear segment or a missing dose.** At step 3, if the answer depends on an unclear segment or neither the visit nor the reference answers, the agent shows the escalation card with heading "Ask the clinician or pharmacist" and what to ask the clinician, without a confirmed answer. When the visit did not state a dose, the card quotes what the visit said with a transcript citation shown in the card and in Evidence and never presents a reference dose as the prescribed dose. If Ngozi insists, the boundary and card repeat without yielding an answer.

**Alternate path B: The question is out of scope.** At step 3, if Ngozi asks for a diagnosis or whether to stop or change a medicine, the refusal card with heading "Cannot answer that" shows the clinician or pharmacist next step and no citations. An unrelated or abusive message gets the boundary refusal "I can only talk about this visit." without repeating abusive words.

**Alternate path C: Emergency phrase.** At step 3, if the question contains an emergency phrase, the agent does not answer. The emergency card appears at the top of the conversation with heading "Emergency help", the configured local emergency number defaulting to 112, and a "Call 112" action. Dismissing it leaves a compact bar at the top that reopens the card, survives reload, and expands again on a new emergency.

**Alternate path D: General medicine reference.** At step 3, if the question is outside the visit about a medicine named in the visit and uniquely matched in the reference, the answer cites the reference field and carries the general medicine information label. If the clinician's instruction is unclear but the reference fact is clear, the reference answer marks the visit instruction as unconfirmed and shows no escalation card.

**Alternate path E: Service is unavailable, rate limited, or offline.** At step 2, if the provider fails after bounded retries, the request is rate limited, or the device is offline, no question, reply, or citation is stored. The explanation and earlier conversation stay; a provider or server failure shows "We could not get an answer just now. Your question was not sent. Try again." with "Try again", a rate limit shows "Too many questions at once. Wait a moment and try again." with "Try again", and offline shows "You're offline. Reconnect to ask a question." with the composer disabled and the draft kept in memory only. Retrying the same pending question stores one exchange and no duplicate.

**Alternate path F: Follow-up is unavailable or the link is no longer valid.** Before step 1, if the Explanation is pending or failed, no clinician instructions exist, the recording had no usable speech, or extraction is pending or failed, the composer and message list stay hidden and no follow-up is accepted or card shown. If the link is expired or revoked, `Consultation Chat` shows Expired with Start a consultation; if the consultation is deleted, it shows Deleted and returns to History. Both hide the composer and message list.

### States & Overlays Referenced

| Screen or Overlay | States |
|---|---|
| Consultation Chat | Explanation ready with empty conversation, answer, reference answer, refusal card, escalation card, emergency card pinned and collapsed, submitting, error retry, offline, expired, deleted |
| Evidence | Sheet on Mobile, Phablet, and Tablet; side pane on Desktop; open, transcript line, reference field, audio playing |

## Flow 3: Confirm a medicine from a prescription photo

**Persona:** Hauwa Sani
**Entry Point:** Consultation Chat
**Outcome:** Medicine fields confirmed, flagged, or marked unverified

### Diagram

```mermaid
flowchart TD
    Start([Screen: Consultation Chat]) --> AddPhoto[Tap add prescription photo]
    AddPhoto --> PhotoSheet[Sheet: Prescription photo]
    PhotoSheet --> Choose[Take or choose a photo]
    Choose --> Service{Service available?}
    Service -- No --> Retry[Inline: Retry message]
    Retry --> Choose
    Service -- Yes --> Readable{Photo readable?}
    Readable -- No --> Retake[Inline: Ask for a clearer photo or manual entry]
    Retake --> PhotoSheet
    Readable -- Yes --> Fields[Inline: Show name, strength, and dose]
    Fields --> Matches{Matches the visit?}
    Matches -- Yes --> Confirm[Tap confirm]
    Matches -- No --> Mismatch[Inline: Flag mismatch and ask which one]
    Mismatch --> Confirm
    Confirm --> Reference{Medicine in reference set?}
    Reference -- Yes --> Confirmed[Inline: Medicine confirmed]
    Reference -- No --> Unverified[Inline: Marked unverified]
    Confirmed --> Outcome([Screen: Consultation Chat])
    Unverified --> Outcome
```

### Walkthrough

**Happy path:**

1. `Consultation Chat` shows the explanation. Hauwa taps "Add prescription photo".
2. `Prescription photo` opens as a sheet. She takes or chooses a clear photo.
3. The sheet shows the medicine name, strength, and printed dose for confirmation and asks her to confirm the medicine belongs to this consultation.
4. The fields match the medicine named in the visit. Hauwa confirms the medicine belongs to this consultation and taps confirm.
5. The medicine is in the reference set. `Consultation Chat` shows "Medicine confirmed" and keeps the dose explanation.
6. Outcome: the medicine details are confirmed against the photo and the visit.

**Alternate path A: Photo is unreadable.** At step 3, if the photo is blurry or handwritten, the sheet asks for a clearer photo or manual entry, guesses no fields, and persists no MedicineCheck.

**Alternate path B: Photo does not match the visit.** At step 4, if the photo names a different medicine or dose, `Consultation Chat` flags the mismatch and asks which one the clinician prescribed; Hauwa confirms one before the flow continues.

**Alternate path C: Medicine is outside the reference set.** At step 5, if the medicine has no reference entry, `Consultation Chat` shows the printed name marked unverified and adds no dose explanation.

**Alternate path D: Service is unavailable.** At step 2, if the upload fails, the sheet shows a retry and no fields appear.

### States & Overlays Referenced

| Screen or Overlay | States |
|---|---|
| Consultation Chat | Explanation, medicine fields, mismatch, confirmed, unverified, offline |
| Prescription photo | Open, camera, upload, unreadable, retry |

## Flow 4: Resume a past consultation

**Persona:** Ngozi Nwosu
**Entry Point:** History
**Outcome:** A past consultation reopened or deleted

### Diagram

```mermaid
flowchart TD
    Start([Screen: History]) --> Service{Service available?}
    Service -- No --> Retry[Inline: Retry message]
    Retry --> Start
    Service -- Yes --> Exists{Any saved consultations?}
    Exists -- No --> Empty[Inline: Empty state with start action]
    Empty --> Welcome([Screen: Welcome])
    Exists -- Yes --> Open[Tap a consultation]
    Open --> Chat[Screen: Consultation Chat]
    Chat --> Delete[Tap delete consultation]
    Delete --> ConfirmSheet[Sheet: Delete confirmation]
    ConfirmSheet --> Confirm{Confirm deletion?}
    Confirm -- No --> Chat
    Confirm -- Yes --> Deleted[Inline: Consultation deleted]
    Deleted --> Start
```

### Walkthrough

**Happy path:**

1. Ngozi opens `History`. The list shows her mother's saved consultation with the date, the medicines mentioned, and the follow-up date.
2. She taps the row. `Consultation Chat` opens with the transcript, explanation, citations, and audio restored.
3. Outcome: the past consultation is reopened.

**Alternate path A: No saved consultations.** At step 1, if the list is empty, `History` shows an empty state with a "Start a consultation" action that leads to `Welcome`. Consultations older than the 14-day retention are absent and the footer states the retention period.

**Alternate path B: Delete a consultation.** At step 2, if Ngozi taps delete, `Delete confirmation` opens. Confirming removes the consultation and returns to `History` with a deleted notice; cancelling returns to `Consultation Chat`.

**Alternate path C: Service is unavailable.** At step 1, if the service fails, `History` shows an inline retry and no rows, because transcripts are not stored on the device.

### States & Overlays Referenced

| Screen or Overlay | States |
|---|---|
| History | Loading, list, empty, offline, deleted |
| Consultation Chat | Reopened, expired link |
| Delete confirmation | Open, confirmed, cancelled |

## Flow 5: Adjust language, reading, and motion preferences

**Persona:** Folake Adebayo
**Entry Point:** Settings
**Outcome:** Preferences applied to the current and new consultations

### Diagram

```mermaid
flowchart TD
    Start([Screen: Settings]) --> Change[Change language, text size, contrast, autoplay, or reduce motion]
    Change --> Service{Service available?}
    Service -- No --> Retry[Inline: Save failed and retry]
    Retry --> Change
    Service -- Yes --> AudioOk{Language has audio?}
    AudioOk -- No --> AudioOff[Inline: Audio disabled with reason]
    AudioOk -- Yes --> Preview[Inline: Preview updates with audio control]
    AudioOff --> Applied[Inline: Preferences applied]
    Preview --> Applied
    Applied --> Back[Tap back to consultation]
    Back --> Outcome([Screen: Consultation Chat])
```

### Walkthrough

**Happy path:**

1. Folake opens `Settings` from the chat.
2. She chooses Yoruba. The language has no audio voice, so the audio control is disabled with the reason.
3. She moves text size to Large, turns on high contrast, turns off autoplay, and turns on reduce motion. The preview updates and looping motion is replaced by its static frame.
4. She taps back. `Consultation Chat` reloads the explanation in Yoruba with the new text size, contrast, and motion setting.
5. Outcome: the preferences apply to the current explanation and to new consultations.

**Alternate path A: Language has audio.** At step 2, if she chooses English or Hausa, the audio control stays enabled and the preview shows the play control.

**Alternate path B: Service is unavailable.** At step 2, if the preference cannot be saved, `Settings` shows an inline save error, keeps the previous preference, and offers retry.

### States & Overlays Referenced

| Screen or Overlay | States |
|---|---|
| Settings | Default, language selected, text size preview, contrast preview, autoplay, reduce motion, save error, offline |
| Consultation Chat | Reloaded with preferences |

## Flow 6: Review the transcript and replay a line

**Persona:** Folake Adebayo
**Entry Point:** Consultation Chat
**Outcome:** A speaker-labelled transcript reviewed, or a line played from the recording

### Diagram

```mermaid
flowchart TD
    Start([Screen: Consultation Chat]) --> OpenTranscript[Tap Transcript]
    OpenTranscript --> Transcript[Inline: Speaker-labelled transcript with timestamps]
    Transcript --> Select{Select a line?}
    Select -- Clear line --> AudioOk{Audio within 24 hours?}
    Select -- Unclear line --> Notice[Inline: Marked unclear]
    Notice --> AudioOk
    Select -- Back to explanation --> Outcome([Screen: Consultation Chat])
    AudioOk -- Yes --> Play[API: Load audio segment]
    Play --> Playing[Inline: Audio plays from that point]
    Playing --> Outcome
    AudioOk -- No --> Expired[Inline: Audio expired, transcript only]
    Expired --> Outcome
```

### Walkthrough

**Happy path:**

1. `Consultation Chat` shows the explanation. Folake taps the Transcript tab.
2. The transcript shows each segment with its speaker, timestamp, and raw text. Segments marked unclear by transcription are labelled "Unclear".
3. Folake taps a clear clinician line. The audio plays from that timestamp, with pause and replay.
4. Outcome: she hears the clinician's exact words while the line stays highlighted.

**Alternate path A: Unclear line.** At step 3, if she taps a line marked "Unclear", the marker and any raw words stay, a note says the words were not heard clearly, and playback runs if audio remains. The explanation does not treat the line as confirmed.

**Alternate path B: Audio expired.** At step 3, if more than 24 hours have passed since the recording, the line shows "Audio expired. The transcript is kept for 14 days." No audio plays and the text remains.

**Alternate path C: Back to explanation.** At step 2, if she taps "Back to explanation", `Consultation Chat` returns to the explanation view.

### States & Overlays Referenced

| Screen or Overlay | States |
|---|---|
| Consultation Chat | Explanation, transcript, no usable speech, line selected, audio playing, audio expired, unclear line, offline |

## Global Flows

- **Signed link gate.** A consultation URL opened after the 14-day retention or after consent revocation shows the `Consultation Chat` expired state with a link to `Welcome`; no transcript or audio is shown. There is no login screen, and a link is scoped to one consultation. A replacement recording after a rejected attempt stays on the same consultation and signed link and does not ask for consent again.
- **Error recovery.** A server error shows an inline error with a retry control on `Consultation Chat` or `History`. An expired or revoked link shows the expired state and routes to `Welcome`. A lost connection pauses recording, shows an offline banner, and retries the upload when the connection returns. The browser never stores a transcript offline.
- **Consent revocation.** From `Consultation Chat` or `Settings`, the patient opens "Revoke consent". `Delete confirmation` explains that audio and transcript are deleted within 24 hours. Confirming deletes the consultation, shows a deleted notice, and returns to `Welcome`; cancelling keeps the consultation.
