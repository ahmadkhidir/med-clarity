/**
 * History list state and row wording (screen 05-history, FEAT-011, C-005).
 *
 * The server orders rows newest `createdAt` first; the reducer re-sorts defensively so the
 * list owns that order even if a proxy reorders items. Deletion removes the row locally
 * only after C-007 succeeds, and a failed deletion leaves the row in place.
 */

import type { ConsultationListItem, ConsultationStatus } from '@/lib/api/types';
import { formatConsultationDate } from '@/lib/transcript/transcriptFormat';
import {
  HISTORY_NO_FOLLOW_UP_LABEL,
  HISTORY_NO_MEDICINES_LABEL,
  HISTORY_STATUS_LABELS,
} from './historyCopy';

export type HistoryPhase = 'loading' | 'ready' | 'error';

export interface HistoryState {
  phase: HistoryPhase;
  consultations: ConsultationListItem[];
  loadFailure: string | null;
  deletedNotice: boolean;
  deleteTargetId: string | null;
  deleting: boolean;
  deleteFailure: string | null;
}

export const initialHistoryState: HistoryState = {
  phase: 'loading',
  consultations: [],
  loadFailure: null,
  deletedNotice: false,
  deleteTargetId: null,
  deleting: false,
  deleteFailure: null,
};

export type HistoryAction =
  | { type: 'load/start' }
  | { type: 'load/succeeded'; consultations: ConsultationListItem[] }
  | { type: 'load/failed'; message: string }
  | { type: 'delete/open'; consultationId: string }
  | { type: 'delete/cancelled' }
  | { type: 'delete/start' }
  | { type: 'delete/succeeded'; consultationId: string }
  | { type: 'delete/failed'; message: string };

function newestFirst(consultations: ConsultationListItem[]): ConsultationListItem[] {
  return [...consultations].sort(
    (left, right) => Date.parse(right.createdAt) - Date.parse(left.createdAt),
  );
}

export function historyReducer(state: HistoryState, action: HistoryAction): HistoryState {
  switch (action.type) {
    case 'load/start':
      return {
        ...state,
        phase: 'loading',
        loadFailure: null,
        deletedNotice: false,
        deleteTargetId: null,
        deleting: false,
        deleteFailure: null,
      };
    case 'load/succeeded':
      return {
        ...state,
        phase: 'ready',
        consultations: newestFirst(action.consultations),
        loadFailure: null,
      };
    case 'load/failed':
      return {
        ...state,
        phase: 'error',
        consultations: [],
        loadFailure: action.message,
        deleteTargetId: null,
        deleting: false,
        deleteFailure: null,
      };
    case 'delete/open':
      return { ...state, deleteTargetId: action.consultationId, deleteFailure: null };
    case 'delete/cancelled':
      if (state.deleting) return state;
      return { ...state, deleteTargetId: null, deleteFailure: null };
    case 'delete/start':
      return { ...state, deleting: true, deleteFailure: null };
    case 'delete/succeeded':
      return {
        ...state,
        consultations: state.consultations.filter((item) => item.id !== action.consultationId),
        deleteTargetId: null,
        deleting: false,
        deleteFailure: null,
        deletedNotice: true,
      };
    case 'delete/failed':
      return { ...state, deleting: false, deleteFailure: action.message };
  }
}

/** Formats a `YYYY-MM-DD` follow-up date in UTC so the calendar day never shifts (C-005). */
export function formatFollowUpDate(followUpDate: string): string {
  const parts = followUpDate.split('-').map((part) => Number.parseInt(part, 10));
  const [year = 0, month = 1, day = 1] = parts;
  const date = new Date(Date.UTC(year, month - 1, day));
  if (Number.isNaN(date.getTime())) return followUpDate;
  try {
    return new Intl.DateTimeFormat('en-NG', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      timeZone: 'UTC',
    }).format(date);
  } catch {
    return followUpDate;
  }
}

export interface HistoryRowView {
  id: string;
  status: ConsultationStatus;
  dateLabel: string;
  medicinesLabel: string;
  hasMedicines: boolean;
  followUpLabel: string;
  hasFollowUp: boolean;
  statusLabel: string | null;
  /** Chat route opened with same-session restore (FEAT-011, C-006 session access). */
  openHref: string;
}

/** Derives the display wording for one C-005 row (FEAT-011). */
export function toHistoryRow(item: ConsultationListItem): HistoryRowView {
  const hasMedicines = item.medicines.length > 0;
  const medicinesLabel = hasMedicines
    ? `${item.medicines.length === 1 ? 'Medicine' : 'Medicines'}: ${item.medicines.join(', ')}`
    : HISTORY_NO_MEDICINES_LABEL;
  const hasFollowUp = item.followUpDate !== null;
  return {
    id: item.id,
    status: item.status,
    dateLabel: formatConsultationDate(item.createdAt) ?? item.createdAt,
    medicinesLabel,
    hasMedicines,
    followUpLabel: hasFollowUp
      ? `Follow-up: ${formatFollowUpDate(item.followUpDate as string)}`
      : HISTORY_NO_FOLLOW_UP_LABEL,
    hasFollowUp,
    statusLabel: HISTORY_STATUS_LABELS[item.status],
    openHref: `/consultations/${encodeURIComponent(item.id)}?from=history`,
  };
}