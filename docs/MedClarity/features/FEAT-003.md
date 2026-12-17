## FEAT-003: Transcribe the Consultation with Speaker Labels

**Priority:** P0
**Driver:** Folake Adebayo
**Effort:** M
**Depends On:** FEAT-002

**User Story:**
As Folake Adebayo, I want a transcript that shows who said what, so that I can find the clinician's instructions.

**Description:**
The agent turns the recording into a transcript with a timestamp and a speaker label for each turn. The patient can tap a line to hear that part of the recording. A segment is marked unclear when speech recognition confidence is below 0.70 or when two speakers overlap; unclear lines keep the raw words the recognizer produced, clearly marked as unclear, and are never filled in or treated as confirmed. When transcription finds no usable speech, the patient sees "No usable speech" and can retake or upload another file on the same consultation.

**Model Behavior:**
- **Input:** consultation audio up to ten minutes, sent to the pinned provider as wav or mp3 `input_audio` parts; a recording in another accepted format is converted to wav or mp3 before the call.
- **Output:** transcript segments, each with a speaker label, start and end time, text, a confidence value from 0 to 1, and an unclear marker.
- **Output contract:** structured list of segments. A segment is unclear when its confidence is strictly below 0.70 or when speakers overlap; overlap labels the segment speaker as unclear and marks the segment unclear even when confidence is 0.70 or higher. The segment text holds the recognizer's raw words without correction or filling in, or an empty string when no words were recognized. The client shows every segment with its speaker and time; an unclear segment shows its raw words under an "Unclear" marker and a note that the words were not heard clearly, and the transcript line remains playable while audio is retained. The provider is Muse Ember 1.1 through the OpenAI-compatible Responses API, pinned in [architecture](../architecture.md) and [release](../release.md), and it returns the segments as structured JSON. Segment start and end times and confidence are model estimates, not measured alignments or signal values, and playback from a tapped line starts at the estimated start second. Provider speaker labels are normalized to clinician or patient before storage; speech that cannot be attributed to one speaker is stored with speaker unclear.
- **Fallback:** when processing finds no usable speech, the Recording is marked rejected with reason no_speech, no transcript segment is stored, the audio is deleted, and the Consultation returns to recording state awaiting a replacement. The patient sees "No usable speech" on Consultation Chat with Record again and Upload another file; either action returns to Record for the same consultation with the same consent and signed link. A replacement upload deletes the rejected Recording and creates the one Recording the consultation keeps. Reading the transcript after no usable speech reports that no transcript exists and is not retryable; transcription retry is offered only for a provider failure while audio is retained.

**Acceptance Criteria:**
- **Given** a usable recording
  **When** transcription completes
  **Then** every segment has a speaker label, a timestamp, and text.
- **Given** a segment has confidence below 0.70
  **When** the transcript is shown
  **Then** the segment is marked unclear with its raw words and a note that they were not heard clearly, and the explanation does not quote it as fact.
- **Given** two speakers overlap
  **When** the segment is stored
  **Then** the speaker is unclear and the segment is marked unclear even if confidence is 0.70 or higher.
- **Given** the patient taps a transcript line
  **When** the line is selected
  **Then** the audio plays from the segment estimated start second while audio remains; an unclear line keeps its marker and note.
- **Given** transcription finds no usable speech during processing
  **When** the failure is recorded
  **Then** the Recording has status rejected and reason no_speech, no transcript or explanation exists, the audio is deleted, and Consultation Chat shows "No usable speech" with Record again and Upload another file.
- **Given** a rejected recording on a consultation
  **When** the patient records again or uploads another file
  **Then** the same consultation, consent, and signed link are reused, the rejected Recording and its audio are replaced by the new attempt, and the Consultation returns to processing when the new audio is accepted.
- **Given** transcription failed because the provider was unavailable and audio is still retained
  **When** the patient retries within 24 hours
  **Then** transcription runs again; after no usable speech the retry is refused and the patient is offered a replacement recording instead.

**Edge Cases & Failure States:**
- Two speakers overlap → the segment is labelled unclear and marked unclear regardless of confidence, and is not assigned to one speaker.
- English and Pidgin alternate in one sentence → the segment is transcribed as heard and marked with reduced confidence; it is marked unclear if confidence falls below 0.70.
- A medicine name is unclear → the segment is marked unclear and the dose is not used in the explanation.
- The recording is shorter than three seconds → the app asks for a longer recording.
- Audio passes the upload speech check but transcription finds only noise or unintelligible speech → the no-usable-speech fallback applies.
- The patient retakes after no usable speech and the new recording also has no usable speech → the same consultation stays in recording state for another replacement.
- Consent is revoked while the patient is choosing a replacement → the consultation is deleted and no further recording is accepted.
- The 14-day retention period is measured from the most recent accepted recording, so accepting a replacement starts it again.
