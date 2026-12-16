## FEAT-002: Capture a Consultation Recording

**Priority:** P0
**Driver:** Folake Adebayo
**Effort:** M
**Depends On:** FEAT-001

**User Story:**
As Folake Adebayo, I want to record my consultation in one tap, so that I can review what the clinician said when I get home.

**Description:**
The patient records the consultation in the browser with a visible recording indicator and a timer, or uploads an audio file captured elsewhere. Recording stops at ten minutes and the patient is told the limit. The app checks that speech is audible before it accepts the upload. A content validation failure on upload (no audible speech, audio longer than ten minutes, or unsupported content) creates a Recording with status rejected and the matching rejection reason; a transport or schema failure (file too large, unsupported MIME type, or malformed request) is rejected with 413, 415, or 422 respectively before any Recording is created. A consultation keeps one Recording: when its current recording is rejected, a retake or another upload replaces the rejected Recording and deletes its audio.

**Acceptance Criteria:**
- **Given** both consents are captured
  **When** the patient taps record
  **Then** a visible recording indicator and a timer appear.
- **Given** the consultation reaches ten minutes
  **When** the timer reaches the limit
  **Then** recording stops automatically and the patient sees that the limit was reached.
- **Given** the patient uploads an audio file longer than ten minutes
  **When** the file is selected
  **Then** a Recording is stored with status rejected and rejection reason too_long, and the ten-minute limit is stated.
- **Given** the patient uploads a file larger than the size limit, with an unsupported MIME type, or with a malformed request
  **When** the upload is sent
  **Then** it is rejected with 413, 415, or 422 respectively and no Recording is created.
- **Given** the microphone is denied
  **When** the patient taps record
  **Then** the app explains how to enable it and offers the upload path.
- **Given** the upload speech check finds no audible speech
  **When** the file is checked
  **Then** a Recording is stored with status rejected and rejection reason no_speech, and Record shows "No audible speech" with retake and upload options.
- **Given** the consultation has a rejected Recording
  **When** the patient retakes or uploads another file
  **Then** the rejected Recording and its audio are replaced on the same consultation with the same consent and signed link, and an accepted replacement moves the Consultation to processing.

**Edge Cases & Failure States:**
- Silence or background noise only → a Recording is stored with status rejected and reason no_speech, the patient sees "No audible speech" with retake and upload options, and the rejected attempt is replaced by the next upload.
- Unsupported audio content → a Recording is stored with status rejected and reason unsupported_format, and the patient can retake or upload another file, which replaces the rejected Recording.
- A usable recording is already being processed or is transcribed → a further upload is refused; only a rejected Recording can be replaced.
- Incoming call or app switch during recording → recording pauses and resumes when the patient returns, with a visible pause state.
- Upload fails → the patient can retry or record live.
- File MIME type is unsupported → the upload is rejected with 415 before any Recording exists; the app lists the accepted formats and offers live recording.
- Audio passes the upload speech check but transcription later finds no usable speech → the recording is rejected with reason no_speech and the replacement flow continues on the same consultation.
