/**
 * Consultation Chat transcript view, playback, and transcription state copy (screen
 * 04-consultation-chat, FEAT-003). Plain words and short sentences; never includes transcript
 * or audio content in errors.
 */

export const CHAT_TITLE = 'Consultation';
export const CHAT_LOADING_MESSAGE = 'Loading this consultation…';
export const CHAT_TRANSCRIPT_HEADING = 'Transcript';
export const CHAT_TRANSCRIPT_PLAY_HINT = 'Tap a line to play audio';
export const CHAT_TRANSCRIPT_TIMEOUT_NOTE =
  'This transcript is kept for 14 days. Audio is removed after 24 hours.';

export const CHAT_RETRY_LABEL = 'Try again';
export const CHAT_SETTINGS_LABEL = 'Open Settings';
export const CHAT_START_CONSULTATION_LABEL = 'Start a consultation';
export const CHAT_HISTORY_LABEL = 'Past consultations';
export const CHAT_RETAKE_LABEL = 'Retake recording';
export const CHAT_UPLOAD_ANOTHER_LABEL = 'Upload another file';

export const CHAT_ERROR_TITLE = "We couldn't open this consultation";
export const CHAT_ERROR_MESSAGE =
  "Something went wrong while loading this consultation. Try again, or check Settings.";
export const CHAT_MISSING_LINK_MESSAGE =
  "We couldn't find this consultation's link in this browser. Open it from the start, or try again.";
export const CHAT_OFFLINE_TITLE = "You're offline";
export const CHAT_OFFLINE_MESSAGE =
  'Connect to the internet to see your transcript and play the audio.';

export const CHAT_EXPIRED_TITLE = 'This link has expired';
export const CHAT_EXPIRED_MESSAGE =
  'This consultation link is no longer active. Start a new consultation to record a visit.';
export const CHAT_DELETED_TITLE = 'This consultation was deleted';
export const CHAT_DELETED_MESSAGE =
  'The transcript and audio for this consultation are no longer available.';
export const CHAT_DELETED_ACTION = 'Go to History';
export const CHAT_DELETE_LABEL = 'Delete consultation';
export const CHAT_DELETE_DIALOG_TITLE = 'Delete this consultation?';
export const CHAT_DELETE_DIALOG_MESSAGE =
  'This consultation and its recording, transcript, and summary will be deleted. You cannot reopen it.';
export const CHAT_DELETE_CONFIRM_LABEL = 'Delete';
export const CHAT_DELETE_CANCEL_LABEL = 'Cancel';
export const CHAT_DELETE_DELETING_STATUS = 'Deleting consultation…';
export const CHAT_DELETE_ERROR_MESSAGE =
  "We couldn't delete this consultation. Check your connection and try again.";

export const CHAT_EMPTY_TITLE = 'No transcript yet';
export const CHAT_EMPTY_MESSAGE =
  'This consultation does not have a transcript. Start a consultation to record a visit.';

export const CHAT_PROCESSING_TITLE = 'Transcribing your recording';
export const CHAT_PROCESSING_NOTE =
  'Your explanation will appear here once the transcript is ready.';
export const CHAT_PROCESSING_STATUS = 'Transcription in progress';

export interface ChatProcessingStep {
  id: 'transcribing' | 'summarizing' | 'explaining';
  label: string;
  description: string;
}

export const CHAT_PROCESSING_STEPS: readonly ChatProcessingStep[] = [
  {
    id: 'transcribing',
    label: 'Transcribing',
    description: 'Listening to the recording and writing down what was said.',
  },
  {
    id: 'summarizing',
    label: 'Building the visit summary',
    description: 'Finding the medicines, tests, and follow-up plan.',
  },
  {
    id: 'explaining',
    label: 'Writing the explanation',
    description: 'Putting the visit into plain words.',
  },
] as const;

export const CHAT_STEP_IN_PROGRESS_LABEL = 'In progress';
export const CHAT_STEP_WAITING_LABEL = 'Waiting';

export const CHAT_NO_SPEECH_TITLE = 'No usable speech';
export const CHAT_NO_SPEECH_MESSAGE =
  "We couldn't find usable speech in this recording, so there is no transcript or explanation. Retake the recording or upload another file on this consultation.";
export const CHAT_REJECTED_RECORDING_TITLE = "That recording couldn't be used";
export const CHAT_REJECTED_RECORDING_MESSAGE =
  "This recording was not accepted, so there is no transcript or explanation. Retake the recording or upload another file on this consultation.";

export const CHAT_TRANSCRIPT_UNAVAILABLE_TITLE = 'Transcript unavailable';
export const CHAT_TRANSCRIPT_UNAVAILABLE_MESSAGE =
  "We couldn't finish the transcript because transcription was unavailable. Your audio is kept for 24 hours, so you can retry. No explanation is made until the transcript is ready.";
export const CHAT_RETRY_TRANSCRIPTION_LABEL = 'Retry transcription';
export const CHAT_RETRYING_TRANSCRIPTION_STATUS = 'Retrying transcription…';

export const CHAT_RETRY_REFUSED_TITLE = "This transcript can't be retried";
export const CHAT_RETRY_REFUSED_MESSAGE =
  'The audio is no longer kept for retry, or this recording cannot be transcribed again. Retake the recording or upload another file on this consultation.';

export const CHAT_TRANSCRIPT_EMPTY_LINE = 'No words were recognized in this part.';
export const CHAT_UNCLEAR_BADGE = 'Unclear';
export const CHAT_UNCLEAR_NOTE = 'These words were not heard clearly.';

export const CHAT_SPEAKER_LABELS = {
  clinician: 'Clinician',
  patient: 'Patient',
  unclear: 'Speaker unclear',
} as const;

export const CHAT_AUDIO_PLAY_HINT = 'Tap a line to play audio';
export const CHAT_AUDIO_LOADING = 'Loading audio…';
export const CHAT_AUDIO_PLAYING = 'Playing from';
export const CHAT_AUDIO_PAUSED = 'Paused at';
export const CHAT_AUDIO_ENDED = 'Finished';
export const CHAT_AUDIO_BLOCKED = 'Audio is ready. Tap play to listen from';
export const CHAT_AUDIO_ERROR =
  "We couldn't load the audio for this line. Check your connection and tap the line to try again.";
export const CHAT_AUDIO_PAUSE_LABEL = 'Pause audio';
export const CHAT_AUDIO_PLAY_LABEL = 'Play audio';
export const CHAT_AUDIO_REPLAY_LABEL = 'Replay from';
export const CHAT_AUDIO_STATUS_LABEL = 'Transcript playback';
