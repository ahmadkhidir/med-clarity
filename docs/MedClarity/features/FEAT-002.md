## FEAT-002: Capture a Consultation Recording

**Priority:** P0
**Driver:** Folake Adebayo
**Effort:** M
**Depends On:** FEAT-001

**User Story:**
As Folake Adebayo, I want to record my consultation in one tap, so that I can review what the clinician said when I get home.

**Description:**
The patient records the consultation in the browser with a visible recording indicator and a timer, or uploads an audio file captured elsewhere. Recording stops at ten minutes and the patient is told the limit. The app checks that speech is audible before it accepts the recording.

**Acceptance Criteria:**
- **Given** both consents are captured
  **When** the patient taps record
  **Then** a visible recording indicator and a timer appear.
- **Given** the consultation reaches ten minutes
  **When** the timer reaches the limit
  **Then** recording stops automatically and the patient sees that the limit was reached.
- **Given** the patient uploads an audio file longer than ten minutes
  **When** the file is selected
  **Then** the file is rejected with the ten-minute limit stated.
- **Given** the microphone is denied
  **When** the patient taps record
  **Then** the app explains how to enable it and offers the upload path.

**Edge Cases & Failure States:**
- Silence or background noise only → the recording is rejected with "no audible speech" and the patient can retake.
- Incoming call or app switch during recording → recording pauses and resumes when the patient returns, with a visible pause state.
- Upload fails → the patient can retry or record live.
- File format is unsupported → the app lists the accepted formats and offers live recording.
