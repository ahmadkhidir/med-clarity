## FEAT-011: Resume a Past Consultation

**Priority:** P1
**Driver:** Ngozi Nwosu
**Effort:** S
**Depends On:** FEAT-005

**User Story:**
As Ngozi Nwosu, I want to reopen my mother's past consultation, so that I can check the plan before the next appointment.

**Description:**
The patient or caregiver sees a list of past consultations with the date, the medicines mentioned, and the next follow-up. Opening one restores the transcript, explanation, and audio. A consultation can be deleted before its retention period ends.

**Acceptance Criteria:**
- **Given** at least one past consultation
  **When** the history opens
  **Then** each row shows the date, the medicines mentioned, and the follow-up date.
- **Given** a past consultation
  **When** the patient opens it
  **Then** the transcript, explanation, citations, and audio are restored.
- **Given** the patient deletes a consultation
  **When** deletion is confirmed
  **Then** the consultation disappears from the list and cannot be reopened.
- **Given** a consultation is older than the retention period
  **When** the history opens
  **Then** it is absent and a notice states the retention period.

**Edge Cases & Failure States:**
- No past consultations → an empty state explains how to start one.
- The consultation is still processing → the row shows "processing" and opens when ready.
- The device is offline → the list shows saved rows and opening a row says the transcript is unavailable.
- The history is opened on a shared device → the list requires the same browser session key that created it.
