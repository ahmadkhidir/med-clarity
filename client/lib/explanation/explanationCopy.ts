import type { ExplanationReferenceField } from '@/lib/api/types';

/**
 * Consultation Chat grounded explanation copy (FEAT-005, screen 04-consultation-chat,
 * C-018, C-020). Plain words and short sentences; statement text and quotes are never
 * interpolated into errors.
 */

export const EXPLANATION_HEADING = 'Explanation';

export const EXPLANATION_PENDING_TITLE = 'Writing your explanation';
export const EXPLANATION_PENDING_NOTE = 'The visit summary stays below until it is ready.';
export const EXPLANATION_PENDING_STATUS = 'Explanation in progress';

export const EXPLANATION_UNAVAILABLE_TITLE = 'Explanation unavailable';
export const EXPLANATION_UNAVAILABLE_MESSAGE =
  'The visit summary stays below. Try again to see the explanation.';
export const EXPLANATION_RETRY_LABEL = 'Retry explanation';
export const EXPLANATION_RETRYING_STATUS = 'Retrying explanation…';
export const EXPLANATION_RETRY_FAILED_MESSAGE =
  "We couldn't retry the explanation. Check your connection and try again.";

export const EXPLANATION_GENERAL_MEDICINE_LABEL = 'General medicine information';
export const EXPLANATION_REFERENCE_EVIDENCE_TITLE = 'General medicine information';
export const EXPLANATION_TRANSCRIPT_EVIDENCE_TITLE = 'Source in transcript';
export const EXPLANATION_EVIDENCE_CLOSE_LABEL = 'Close';
export const EXPLANATION_EVIDENCE_OPEN_PREFIX = 'Open evidence: ';

export const EXPLANATION_REFERENCE_FIELD_LABELS: Record<ExplanationReferenceField, string> =
  {
    uses: 'How to use this medicine',
    warnings: 'Warning from the medicine reference',
    dose: 'Dose from the medicine reference',
  };

export const EXPLANATION_EVIDENCE_LOADING = 'Loading audio…';
export const EXPLANATION_EVIDENCE_READY_LABEL = 'Audio is ready to play';
export const EXPLANATION_EVIDENCE_PLAYING = 'Playing from';
export const EXPLANATION_EVIDENCE_PAUSED = 'Paused at';
export const EXPLANATION_EVIDENCE_ENDED = 'Finished';
export const EXPLANATION_EVIDENCE_PLAY_PREFIX = 'Play segment';
export const EXPLANATION_EVIDENCE_PAUSE_LABEL = 'Pause segment';
export const EXPLANATION_EVIDENCE_REPLAY_PREFIX = 'Replay segment';

export const EXPLANATION_LOAD_ERROR_MESSAGE =
  "We couldn't load the explanation. Try again, or check Settings.";
