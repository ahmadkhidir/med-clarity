/**
 * Prescription photo copy for FEAT-010 (screen 04-consultation-chat, C-024-C-027).
 * Fixed English copy mirrors the Stitch Consultation Chat design ("Add prescription
 * photo", "Check prescription photo", "Take or choose prescription photo",
 * "Confirm medicine"); no dose explanation is ever added client-side for a medicine
 * outside the reference set.
 */

export const MEDICINE_CHECK_OPEN_LABEL = 'Add prescription photo';
export const MEDICINE_CHECK_TITLE = 'Check prescription photo';
export const MEDICINE_CHECK_CLOSE_LABEL = 'Close';
export const MEDICINE_CHECK_UPLOAD_LABEL = 'Take or choose prescription photo';
export const MEDICINE_CHECK_UPLOAD_HINT =
  'After you add a photo, you will see each medicine it shows so you can check it.';
export const MEDICINE_CHECK_READING_STATUS = 'Reading your photo…';
export const MEDICINE_CHECK_LOADING_LABEL = 'Loading your medicines…';
export const MEDICINE_CHECK_SELECTED_PREFIX = 'Photo chosen:';

export const MEDICINE_CHECK_MANUAL_OPEN_LABEL = 'Type the medicine details instead';
export const MEDICINE_CHECK_MANUAL_TITLE = 'Type the medicine details';
export const MEDICINE_CHECK_MANUAL_BACK_LABEL = 'Back to photo';
export const MEDICINE_CHECK_MANUAL_SUBMIT_LABEL = 'Save medicine';
export const MEDICINE_CHECK_MANUAL_SAVING_LABEL = 'Saving…';

export const MEDICINE_CHECK_NAME_LABEL = 'Medicine name';
export const MEDICINE_CHECK_STRENGTH_LABEL = 'Strength';
export const MEDICINE_CHECK_PRINTED_DOSE_LABEL = 'Printed dose';
export const MEDICINE_CHECK_PRINTED_DOSE_PREFIX = 'Printed dose:';

export const MEDICINE_CHECK_BELONGS_LABEL = 'This medicine is for this consultation';
export const MEDICINE_CHECK_BELONGS_HINT =
  'We only save the medicine after you confirm it belongs to this consultation.';
export const MEDICINE_CHECK_CONFIRM_LABEL = 'Confirm medicine';
export const MEDICINE_CHECK_CONFIRMING_LABEL = 'Confirming…';
export const MEDICINE_CHECK_CONFIRM_BLOCKED_BELONGS =
  'Confirm this medicine is for this consultation before you continue.';
export const MEDICINE_CHECK_CONFIRM_BLOCKED_MISMATCH =
  'Choose which medicine the clinician prescribed before you continue.';
export const MEDICINE_CHECK_RETRY_LABEL = 'Try again';
export const MEDICINE_CHECK_RETAKE_LABEL = 'Take another photo';
export const MEDICINE_CHECK_OFFLINE_MESSAGE =
  "You're offline. Reconnect to upload a photo or save medicine details.";

export const MEDICINE_CHECK_STATUS_LABELS = {
  pending: 'Needs checking',
  confirmed: 'Confirmed',
  mismatch: 'Does not match',
  unverified: 'Unverified',
} as const;

export const MEDICINE_CHECK_UNREADABLE_TITLE = 'We could not read this photo';
export const MEDICINE_CHECK_UNREADABLE_MESSAGE =
  'The photo is blurry or hard to read, so we have not saved anything from it. ' +
  'Take a clearer photo of the printed pack, or type the medicine details yourself.';

export const MEDICINE_CHECK_MISMATCH_TITLE = 'This photo does not match your visit';
export const MEDICINE_CHECK_MISMATCH_LEGEND = 'Which medicine did the clinician prescribe?';
export const MEDICINE_CHECK_MISMATCH_MESSAGE =
  'The medicine in the photo is different from the medicine named in this visit. ' +
  'Which medicine did the clinician prescribe?';
export const MEDICINE_CHECK_MISMATCH_PHOTO_PREFIX = 'The medicine in the photo:';
export const MEDICINE_CHECK_MISMATCH_VISIT_PREFIX = 'The medicine in this visit:';
export const MEDICINE_CHECK_MISMATCH_NO_VISIT = 'This visit did not name a medicine.';

export const MEDICINE_CHECK_UNVERIFIED_NOTE =
  'This medicine is not in the medicine reference. Check the pack or ask the clinician.';
export const MEDICINE_CHECK_LOW_CONFIDENCE_NOTE =
  'We are not fully sure about these details. Check them carefully against the pack.';

export const MEDICINE_CHECK_LOAD_ERROR =
  'We could not load your medicines. Check your connection and try again.';
export const MEDICINE_CHECK_UPLOAD_ERROR =
  'The photo could not be uploaded. Your photo is kept here — try again, or choose a different photo.';
export const MEDICINE_CHECK_UPLOAD_TOO_LARGE =
  'This photo is larger than 10 MB. Choose a smaller photo or try again.';
export const MEDICINE_CHECK_UPLOAD_TYPE =
  'This photo type is not accepted. Choose a JPEG, PNG, or WebP photo.';
export const MEDICINE_CHECK_NOT_READY =
  'Your visit summary is not ready yet, so we cannot compare this photo with your visit. ' +
  'Try again once it is ready.';
export const MEDICINE_CHECK_CONFIRM_ERROR =
  'We could not confirm this medicine. Check the details and try again.';
export const MEDICINE_CHECK_CONFIRM_CONFLICT = 'This medicine has already been confirmed.';
export const MEDICINE_CHECK_MANUAL_ERROR =
  'We could not save these details. Check them and try again.';

export const MEDICINE_CHECK_PHOTO_TYPE_ERROR = 'Choose a JPEG, PNG, or WebP photo.';
export const MEDICINE_CHECK_PHOTO_SIZE_ERROR =
  'This photo is larger than 10 MB. Choose a smaller photo.';
export const MEDICINE_CHECK_FIELDS_EMPTY_ERROR =
  'Add the medicine name, strength, and printed dose.';
export const MEDICINE_CHECK_FIELDS_TOO_LONG_ERROR =
  'One of the details is too long. Shorten it and try again.';

export const MEDICINE_CHECK_BLOCKED_COPY = {
  unauthorized:
    'This consultation session is no longer valid. Open the consultation link again to continue.',
  consent: 'Consent is needed before you can check a medicine photo for this visit.',
  not_found: 'This consultation could not be found.',
  expired: 'This consultation link has expired.',
} as const;

/** Appends a photo value to a mismatch option label ("The medicine in the photo: X"). */
export function medicineCheckPhotoOptionLabel(medicineName: string, strength: string): string {
  const name = medicineName.trim();
  const strengthText = strength.trim();
  return strengthText
    ? `${MEDICINE_CHECK_MISMATCH_PHOTO_PREFIX} ${name} ${strengthText}`
    : `${MEDICINE_CHECK_MISMATCH_PHOTO_PREFIX} ${name}`;
}

/** Appends a visit value to a mismatch option label ("The medicine in this visit: Y"). */
export function medicineCheckVisitOptionLabel(label: string): string {
  return `${MEDICINE_CHECK_MISMATCH_VISIT_PREFIX} ${label.trim()}`;
}
