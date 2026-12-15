## FEAT-003: Transcribe the Consultation with Speaker Labels

**Priority:** P0
**Driver:** Folake Adebayo
**Effort:** M
**Depends On:** FEAT-002

**User Story:**
As Folake Adebayo, I want a transcript that shows who said what, so that I can find the clinician's instructions.

**Description:**
The agent turns the recording into a transcript with a timestamp and a speaker label for each turn. The patient can tap a line to hear that part of the recording. Lines the agent could not hear clearly are marked as unclear instead of being filled in.

**Model Behavior:**
- **Input:** consultation audio up to ten minutes.
- **Output:** transcript segments, each with a speaker label, start and end time, text, and a confidence value.
- **Output contract:** structured list of segments; the client shows each segment with its speaker, time, and an unclear marker when confidence is below the threshold.
- **Fallback:** if no speech is detected or the audio cannot be processed, the patient sees "no usable speech" and can retake or upload another file; no explanation is produced from that recording.

**Acceptance Criteria:**
- **Given** a usable recording
  **When** transcription completes
  **Then** every segment has a speaker label, a timestamp, and text.
- **Given** a segment is below the confidence threshold
  **When** the transcript is shown
  **Then** the segment is marked unclear and the explanation does not quote it as fact.
- **Given** the patient taps a transcript line
  **When** the line is selected
  **Then** the audio plays from that point.
- **Given** the recording contains no speech
  **When** transcription runs
  **Then** the patient sees "no usable speech" and can retake.

**Edge Cases & Failure States:**
- Two speakers overlap → the segment is marked unclear rather than assigned to one speaker.
- English and Pidgin alternate in one sentence → the segment is transcribed as heard and marked with reduced confidence.
- A medicine name is unclear → the segment is marked unclear and the dose is not used in the explanation.
- The recording is shorter than three seconds → the app asks for a longer recording.
