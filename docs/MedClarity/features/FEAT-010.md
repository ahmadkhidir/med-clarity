## FEAT-010: Confirm a Medicine from a Prescription Photo

**Priority:** P1
**Driver:** Hauwa Sani
**Effort:** M
**Depends On:** FEAT-004

**User Story:**
As Hauwa Sani, I want to check a medicine name and dose against the prescription photo, so that I confirm the right product.

**Description:**
The patient or health worker photographs the prescription or medicine pack. The agent reads the medicine name, strength, and printed dose, shows them for confirmation, and compares them with the medicine named in the visit. The user must confirm the medicine belongs to this consultation before the check can be confirmed; rejected, unreadable, or handwritten photos return a validation response with no MedicineCheck persisted, and another patient's medicine details are not stored. A mismatch is flagged before the explanation relies on it.

**Model Behavior:**
- **Input:** a prescription or medicine pack photo.
- **Output:** medicine name, strength, printed dose, and a confidence value.
- **Output contract:** structured fields; the client shows each field for confirmation, records whether the user confirmed the medicine belongs to this consultation, and compares it with the visit summary.
- **Fallback:** a blurry, unreadable, rejected, or handwritten photo returns a validation response and asks for a retake or manual entry with no MedicineCheck persisted; a medicine outside the reference set is shown as unverified, never guessed.

**Acceptance Criteria:**
- **Given** a clear prescription photo
  **When** the photo is processed
  **Then** the medicine name, strength, and printed dose appear for confirmation.
- **Given** the photo names a different medicine from the visit
  **When** the comparison runs
  **Then** the mismatch is flagged and the patient is asked which one the clinician prescribed.
- **Given** a blurry photo
  **When** the fields cannot be read
  **Then** the app asks for a retake or manual entry and no MedicineCheck is persisted.
- **Given** the user has not confirmed the medicine belongs to this consultation
  **When** the user tries to confirm the fields
  **Then** confirmation is blocked and the medicine details are not stored.
- **Given** a medicine outside the reference set
  **When** the photo is read
  **Then** the printed name is shown as unverified and no dose explanation is added.

**Edge Cases & Failure States:**
- Handwritten prescription → the app rejects it with a validation response, persists no MedicineCheck, and asks for the printed pack or a typed entry.
- Multiple medicines in one photo → each is listed separately for confirmation.
- Brand name and generic name differ → both are shown, with the match marked only when the reference confirms it.
- The photo belongs to another patient → the user cannot confirm the medicine belongs to this consultation, confirmation is blocked, and the medicine details are not stored.
