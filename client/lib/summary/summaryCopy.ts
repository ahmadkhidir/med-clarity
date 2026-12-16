import type { SummaryFlag, SummarySection } from '@/lib/api/types';

/**
 * Consultation Chat visit summary copy driven by C-017 flags and sections (FEAT-004, screen
 * 04-consultation-chat). Plain words and short sentences; item text and transcript quotes are
 * never interpolated into errors.
 */

export const SUMMARY_HEADING = 'Visit summary';

export interface SummarySectionMeta {
  id: SummarySection;
  label: string;
  emptyText: string;
}

/** Fixed section order settled by FEAT-004 and screen 04-consultation-chat. */
export const SUMMARY_SECTIONS: readonly SummarySectionMeta[] = [
  {
    id: 'condition',
    label: 'Condition',
    emptyText: 'The visit did not cover the condition.',
  },
  {
    id: 'tests',
    label: 'Tests',
    emptyText: 'The visit did not cover tests.',
  },
  {
    id: 'medicines',
    label: 'Medicines',
    emptyText: 'No medicine was mentioned.',
  },
  {
    id: 'follow_up',
    label: 'Follow-up',
    emptyText: 'The visit did not cover follow-up.',
  },
  {
    id: 'warning_signs',
    label: 'Warning signs',
    emptyText: 'The visit did not cover warning signs.',
  },
] as const;

export interface SummaryFlagMeta {
  flag: SummaryFlag;
  label: string;
  note: string | null;
}

/** Flag-driven patient-visible labels and notes (FEAT-004). */
export const SUMMARY_FLAG_META: readonly SummaryFlagMeta[] = [
  {
    flag: 'unconfirmed_dose',
    label: 'Dose unconfirmed',
    note: 'Check the medicine pack or ask the clinician.',
  },
  {
    flag: 'corrected_instruction',
    label: 'Corrected',
    note: 'The clinician corrected this instruction later.',
  },
  {
    flag: 'result_not_in_visit',
    label: 'Result not in this visit.',
    note: null,
  },
  {
    flag: 'similar_medicine_name',
    label: 'Similar medicine name',
    note: 'Check the medicine pack or ask the clinician which one to take.',
  },
  {
    flag: 'unverified_medicine',
    label: 'Unverified medicine',
    note: 'This medicine is not in the medicine reference. Check the pack or ask the clinician.',
  },
] as const;

export const SUMMARY_PENDING_TITLE = 'Building your visit summary';
export const SUMMARY_PENDING_NOTE =
  'Your visit summary will appear here when it is ready.';
export const SUMMARY_PENDING_STATUS = 'Visit summary in progress';
export const SUMMARY_STEP_DONE_LABEL = 'Done';

export const SUMMARY_UNAVAILABLE_TITLE = 'Visit summary unavailable';
export const SUMMARY_UNAVAILABLE_MESSAGE =
  "We couldn't build the visit summary this time. Your transcript is still here to read, and you can try again.";
export const SUMMARY_RETRY_LABEL = 'Retry summary';
export const SUMMARY_RETRYING_STATUS = 'Retrying summary…';
export const SUMMARY_RETRY_FAILED_MESSAGE =
  "We couldn't retry the visit summary. Check your connection and try again.";

export const SUMMARY_NO_INSTRUCTIONS_MESSAGE =
  'No clinician instructions were found in this recording.';

export const SUMMARY_EVIDENCE_TITLE = 'Source in transcript';
export const SUMMARY_EVIDENCE_CLOSE_LABEL = 'Close';
export const SUMMARY_EVIDENCE_LOADING = 'Loading audio…';
export const SUMMARY_EVIDENCE_PLAYING = 'Playing from';
export const SUMMARY_EVIDENCE_PAUSED = 'Paused at';
export const SUMMARY_EVIDENCE_ENDED = 'Finished';
export const SUMMARY_EVIDENCE_PLAY_PREFIX = 'Play segment';
export const SUMMARY_EVIDENCE_PAUSE_LABEL = 'Pause segment';
export const SUMMARY_EVIDENCE_REPLAY_PREFIX = 'Replay segment';
export const SUMMARY_EVIDENCE_READY_LABEL = 'Audio is ready to play';
