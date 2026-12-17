## FEAT-001: Capture Dual Consent for the Recording

**Priority:** P0
**Driver:** Dr. Tunde Balogun
**Effort:** S
**Depends On:** None

**User Story:**
As Dr. Tunde Balogun, I want to see and approve what is recorded before the visit starts, so that I can protect my patients and myself.

**Description:**
Before the recorder starts, the patient sees a short consent screen that names what is recorded, how long it is kept, who can hear it, and how to delete it. The screen names the pinned provider in [architecture](../architecture.md) as the recipient of the recording audio and, when the patient uses them, the prescription photo and the follow-up question. The screen shows the empty or awaiting state and no consent record exists until the patient confirms. Confirming creates the consent record with method screen. The patient then asks the clinician to read or listen to the same screen, and the clinician approves or declines in the app; if the clinician approves after spoken consent, the method becomes mixed. Recording stays off until both approvals are captured. A decline ends the attempt without starting the recorder.

**Acceptance Criteria:**
- **Given** a patient starts a new consultation
  **When** the consent screen appears
  **Then** it states what is recorded, the retention period, who can access it, and how to delete it.
- **Given** the patient confirms their consent
  **When** the clinician approves the same screen
  **Then** both approvals are stored with the consultation and the recorder becomes available.
- **Given** the clinician declines
  **When** the patient returns to the recorder
  **Then** the recorder stays off and the screen states that no recording can be made without the clinician's approval.
- **Given** the patient revokes consent after a recording
  **When** the revocation is confirmed
  **Then** the recording is deleted and the consultation cannot be reopened.

**Edge Cases & Failure States:**
- Clinician cannot read the screen → the patient plays the spoken consent summary before approval.
- Clinician approves verbally but does not tap the screen → the patient taps Clinician approve after the spoken approval, and the consent method becomes mixed.
- Patient declines → no recording is made and the screen returns to the welcome state.
- Consent screen is closed before approval → the recorder remains off and the consent attempt expires.
