import { ACCEPTED_UPLOAD_FORMATS_LABEL } from './constants';

/**
 * Record screen copy (screen 03-record, FEAT-002). Plain words, short sentences; error copy
 * never includes recording content or patient identity.
 */

export const RECORD_TITLE = 'Record consultation';
export const RECORD_CONSENT_SAVED_LABEL = 'Consent saved';
export const RECORD_INTRO =
  'Place your phone on the desk between you and your doctor, or upload a recording you already made.';

export const RECORD_BLOCKED_TITLE = 'Consent needed before recording';
export const RECORD_CONSENT_MISSING_MESSAGE =
  'No approved consent was found for this consultation. Go back to Consent before recording.';
export const RECORD_CONSENT_INCOMPLETE_MESSAGE =
  'Both you and your clinician need to approve recording before you can record. Go back to Consent to finish.';
export const RECORD_GO_TO_CONSENT_LABEL = 'Go to Consent';

export const RECORD_STATUS_READY = 'Ready to record';
export const RECORD_STATUS_STARTING = 'Starting recorder…';
export const RECORD_STATUS_RECORDING = 'Recording';
export const RECORD_STATUS_PAUSED = 'Paused';
export const RECORD_STATUS_PAUSED_OFFLINE = 'Paused while offline';
export const RECORD_STATUS_UPLOADING = 'Uploading recording…';
export const RECORD_STATUS_LIMIT = 'Ten-minute limit reached';
export const RECORD_STATUS_TOO_SHORT = 'Too short';
export const RECORD_STATUS_NO_SPEECH = 'No audible speech';
export const RECORD_STATUS_ERROR = 'Recording problem';
export const RECORD_STATUS_OFFLINE = 'Offline';

export const RECORD_BUTTON_LABEL = 'Record';
export const RECORD_BUTTON_LISTENING = 'Listening';
export const RECORD_BUTTON_PAUSED = 'Paused';
export const RECORD_BUTTON_SAVING = 'Saving…';
export const RECORD_BUTTON_UPLOADING = 'Uploading…';

export const RECORD_PAUSE_LABEL = 'Pause';
export const RECORD_RESUME_LABEL = 'Resume';
export const RECORD_STOP_LABEL = 'Stop & explain';
export const RECORD_UPLOAD_LABEL = 'Upload an audio file';
export const RECORD_RETAKE_LABEL = 'Retake recording';
export const RECORD_TRY_AGAIN_LABEL = 'Try again';
export const RECORD_RETRY_UPLOAD_LABEL = 'Retry upload';
export const RECORD_BACK_TO_CONSENT_LABEL = 'Back to Consent';

export const RECORD_HELP_LIMIT_LABEL = 'Ten-minute limit:';
export const RECORD_HELP_TEXT = `Recordings stop automatically at 10:00. Accepted files: ${ACCEPTED_UPLOAD_FORMATS_LABEL}, up to 25 MB. If asked, allow microphone access in your browser.`;

export const RECORD_LIMIT_NOTICE =
  'Ten-minute limit reached. Recording stopped automatically and is being uploaded.';
export const RECORD_TOO_SHORT_NOTICE =
  'That recording was shorter than 3 seconds. Record for at least 3 seconds and try again.';
export const RECORD_NO_SPEECH_NOTICE =
  'No audible speech was found in this recording. Try again or upload another file.';

export const RECORD_OFFLINE_NOTICE =
  "You're offline. Connect to the internet to record or upload.";
export const RECORD_OFFLINE_RECORDING_NOTICE =
  "You're offline. Recording is paused until you're back online.";
export const RECORD_OFFLINE_UPLOAD_NOTICE =
  "You're offline. Your recording is waiting. It will retry when you're back online.";

export const RECORD_MIC_DENIED_MESSAGE =
  'Microphone access is blocked. In your browser settings, allow microphone access for this page, then try again. You can also upload an audio file instead.';
export const RECORD_MIC_UNAVAILABLE_MESSAGE =
  "We couldn't find or start your microphone. Check that it is connected and not in use by another app, then try again. You can also upload an audio file instead.";
export const RECORD_RECORDER_UNSUPPORTED_MESSAGE =
  "Live recording isn't supported in this browser. Upload an audio file instead.";
export const RECORD_RECORDING_FAILED_MESSAGE =
  'Recording stopped unexpectedly. Nothing was uploaded. Try again or upload a file.';
export const RECORD_FILE_TOO_LARGE_MESSAGE =
  'That file is larger than 25 MB. Choose a smaller file or record live.';
export const RECORD_UNSUPPORTED_FORMAT_MESSAGE = `That audio format is not accepted. Choose ${ACCEPTED_UPLOAD_FORMATS_LABEL}, or record live.`;
export const RECORD_TOO_LONG_MESSAGE =
  'This recording is longer than 10 minutes. The limit is 10 minutes. Choose a shorter file or record live.';
export const RECORD_MALFORMED_MESSAGE =
  "We couldn't read that file. Choose another audio file or record live.";
export const RECORD_UPLOAD_FAILED_MESSAGE =
  "The upload didn't finish. Try again or record live.";
export const RECORD_REJECTED_GENERIC_MESSAGE =
  "We couldn't use that recording. Try again or upload another file.";
export const RECORD_EXPIRED_MESSAGE =
  'This consultation has expired. Go back to Consent to start again.';
export const RECORD_CONFLICT_MESSAGE =
  'A recording already exists for this consultation, or it is not ready to record. Go back to Consent to start again.';
export const RECORD_BOOT_FAILED_MESSAGE =
  "We couldn't check your consent. Try again or go back to Consent.";
export const RECORD_BOOT_CONSENT_MESSAGE =
  "We couldn't confirm consent for this consultation. Go back to Consent to start again.";
