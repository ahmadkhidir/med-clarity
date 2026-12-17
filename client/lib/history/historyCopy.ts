/**
 * History screen copy (screen 05-history, FEAT-011). Plain words and short sentences.
 * Dates go through locale APIs and medicine names keep their spoken form (branding.md).
 */

import type { ConsultationStatus } from '@/lib/api/types';

export const HISTORY_TITLE = 'Past consultations';
export const HISTORY_SUBTITLE =
  'Reopen a visit to read its explanation or delete it from this device.';
export const HISTORY_LOADING_MESSAGE = 'Loading your past consultations…';
export const HISTORY_RETRY_LABEL = 'Try again';

export const HISTORY_LOAD_ERROR_TITLE = "We couldn't load your past consultations";
export const HISTORY_LOAD_ERROR_MESSAGE =
  'Something went wrong while loading your past consultations. Try again.';

export const HISTORY_OFFLINE_TITLE = "You're offline";
export const HISTORY_OFFLINE_MESSAGE =
  'Connect to the internet to see your past consultations.';

export const HISTORY_EMPTY_TITLE = 'No saved consultations';
export const HISTORY_EMPTY_MESSAGE =
  'When you record a consultation, your summary and transcript will appear here.';
export const HISTORY_EMPTY_ILLUSTRATION_SRC = '/empty-history-illustration/master.svg';
export const HISTORY_EMPTY_ILLUSTRATION_ALT = 'No saved consultations yet';

export const HISTORY_RETENTION_NOTICE =
  'Consultations are automatically deleted after 14 days. Audio recordings are removed after 24 hours.';
export const HISTORY_DELETED_NOTICE =
  'Consultation deleted. Audio and transcript are removed within 24 hours.';

export const HISTORY_OPEN_LABEL = 'Open consultation';
export const HISTORY_DELETE_LABEL = 'Delete consultation';
export const HISTORY_START_LABEL = 'Start a consultation';
export const HISTORY_BACK_LABEL = 'Back to Welcome';
export const HISTORY_WELCOME_HREF = '/';

export const HISTORY_NO_MEDICINES_LABEL = 'No medicine was mentioned.';
export const HISTORY_NO_FOLLOW_UP_LABEL = 'No follow-up date';

/** Row status wording (FEAT-011). `ready` rows carry no status chip. */
export const HISTORY_STATUS_LABELS: Record<ConsultationStatus, string | null> = {
  consent_pending: 'Not recorded yet',
  recording: 'Recording',
  processing: 'Processing',
  ready: null,
  failed: "Couldn't be processed",
  deleted: 'Deleted',
};

export const HISTORY_DELETE_DIALOG_TITLE = 'Delete this consultation?';
export const HISTORY_DELETE_DIALOG_MESSAGE =
  'The audio recording and transcript will be permanently deleted within 24 hours.';
export const HISTORY_DELETE_CANCEL_LABEL = 'Cancel';
export const HISTORY_DELETE_CONFIRM_LABEL = 'Delete';
export const HISTORY_DELETING_STATUS = 'Deleting consultation…';
export const HISTORY_DELETE_ERROR_MESSAGE =
  "We couldn't delete this consultation. Check your connection and try again.";