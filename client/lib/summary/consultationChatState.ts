import type {
  ClientRecording,
  Consultation,
  RecordingRejectionReason,
  TranscriptSegment,
  VisitSummary,
  VisitSummaryItem,
} from '@/lib/api/types';
import type { ChatFailure } from '@/lib/transcript/transcriptState';

/**
 * Consultation Chat state machine extended for the C-017 visit summary and C-028 retry
 * (FEAT-004, screen 04-consultation-chat). The transcript states from FEAT-003 remain; the
 * Explanation tab owns the visit summary, extraction pending/failed, and no-clinician-
 * instructions states while the Transcript tab stays available.
 */

export type ConsultationPhase =
  | 'loading'
  | 'error'
  | 'expired'
  | 'deleted'
  | 'empty'
  | 'processing'
  | 'transcript_unavailable'
  | 'no_usable_speech'
  | 'retry_refused'
  | 'extraction_pending'
  | 'extraction_failed'
  | 'no_instructions'
  | 'visit_summary';

export type ConsultationViewState = ConsultationPhase | 'offline' | 'transcript';
export type ConsultationTab = 'explanation' | 'transcript';

export interface ConsultationChatState {
  phase: ConsultationPhase;
  consultation: Consultation | null;
  recording: ClientRecording | null;
  segments: TranscriptSegment[];
  summary: VisitSummary | null;
  summaryItems: VisitSummaryItem[];
  activeTab: ConsultationTab;
  failure: ChatFailure | null;
  rejectionReason: RecordingRejectionReason | null;
  retryingTranscription: boolean;
  transcriptionRetryFailure: string | null;
  retryingSummary: boolean;
  summaryRetryFailure: string | null;
}

export type ConsultationChatAction =
  | { type: 'load/start' }
  | {
      type: 'load/ready';
      consultation: Consultation;
      recording: ClientRecording | null;
      segments: TranscriptSegment[];
      summary: VisitSummary;
      items: VisitSummaryItem[];
    }
  | {
      type: 'load/processing';
      consultation: Consultation;
      recording: ClientRecording | null;
    }
  | {
      type: 'load/transcriptUnavailable';
      consultation: Consultation;
      recording: ClientRecording | null;
    }
  | {
      type: 'load/noSpeech';
      consultation: Consultation;
      recording: ClientRecording | null;
      reason: RecordingRejectionReason | null;
    }
  | {
      type: 'load/retryRefused';
      consultation: Consultation;
      recording: ClientRecording | null;
    }
  | {
      type: 'load/extractionPending';
      consultation: Consultation;
      recording: ClientRecording | null;
      segments: TranscriptSegment[];
    }
  | {
      type: 'load/extractionFailed';
      consultation: Consultation;
      recording: ClientRecording | null;
      segments: TranscriptSegment[];
    }
  | {
      type: 'load/empty';
      consultation: Consultation;
      recording: ClientRecording | null;
    }
  | { type: 'load/expired' }
  | { type: 'load/deleted'; consultation: Consultation }
  | { type: 'load/failed'; failure: ChatFailure }
  | { type: 'connectivity/lost'; failure: ChatFailure }
  | {
      type: 'summary/ready';
      consultation: Consultation;
      recording: ClientRecording | null;
      summary: VisitSummary;
      items: VisitSummaryItem[];
    }
  | { type: 'tab/select'; tab: ConsultationTab }
  | { type: 'transcriptionRetry/start' }
  | { type: 'transcriptionRetry/accepted'; consultation: Consultation }
  | {
      type: 'transcriptionRetry/refused';
      consultation: Consultation;
      recording: ClientRecording | null;
      reason: RecordingRejectionReason | null;
    }
  | { type: 'transcriptionRetry/failed'; message: string }
  | { type: 'summaryRetry/start' }
  | { type: 'summaryRetry/accepted'; consultation: Consultation }
  | { type: 'summaryRetry/failed'; message: string };

export const initialConsultationChatState: ConsultationChatState = {
  phase: 'loading',
  consultation: null,
  recording: null,
  segments: [],
  summary: null,
  summaryItems: [],
  activeTab: 'explanation',
  failure: null,
  rejectionReason: null,
  retryingTranscription: false,
  transcriptionRetryFailure: null,
  retryingSummary: false,
  summaryRetryFailure: null,
};

export function phaseForSummary(
  summary: Pick<VisitSummary, 'status'>,
  items: readonly VisitSummaryItem[],
): ConsultationPhase {
  if (summary.status === 'failed') return 'extraction_failed';
  if (summary.status === 'pending') return 'extraction_pending';
  return items.length === 0 ? 'no_instructions' : 'visit_summary';
}

function summaryReadyFields(
  summary: VisitSummary,
  items: VisitSummaryItem[],
): Pick<ConsultationChatState, 'summary' | 'summaryItems' | 'phase'> {
  const phase = phaseForSummary(summary, items);
  // A ready summary publishes items; pending or failed never shows partial items.
  if (summary.status !== 'ready') {
    return { summary, summaryItems: [], phase };
  }
  return { summary, summaryItems: items, phase };
}

function clearedSummary(): Pick<
  ConsultationChatState,
  'summary' | 'summaryItems' | 'retryingSummary' | 'summaryRetryFailure'
> {
  return {
    summary: null,
    summaryItems: [],
    retryingSummary: false,
    summaryRetryFailure: null,
  };
}

export function consultationChatReducer(
  state: ConsultationChatState,
  action: ConsultationChatAction,
): ConsultationChatState {
  switch (action.type) {
    case 'load/start':
      return {
        ...state,
        phase: 'loading',
        segments: [],
        ...clearedSummary(),
        failure: null,
        rejectionReason: null,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'load/ready':
      return {
        ...state,
        consultation: action.consultation,
        recording: action.recording,
        segments: action.segments,
        ...summaryReadyFields(action.summary, action.items),
        failure: null,
        rejectionReason: null,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
        retryingSummary: false,
        summaryRetryFailure: null,
      };
    case 'load/processing':
      return {
        ...state,
        phase: 'processing',
        consultation: action.consultation,
        recording: action.recording,
        segments: [],
        ...clearedSummary(),
        failure: null,
        rejectionReason: null,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'load/transcriptUnavailable':
      return {
        ...state,
        phase: 'transcript_unavailable',
        consultation: action.consultation,
        recording: action.recording,
        segments: [],
        ...clearedSummary(),
        failure: null,
        rejectionReason: null,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'load/noSpeech':
      return {
        ...state,
        phase: 'no_usable_speech',
        consultation: action.consultation,
        recording: action.recording,
        segments: [],
        ...clearedSummary(),
        failure: null,
        rejectionReason: action.reason,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'load/retryRefused':
      return {
        ...state,
        phase: 'retry_refused',
        consultation: action.consultation,
        recording: action.recording,
        segments: [],
        ...clearedSummary(),
        failure: null,
        rejectionReason: null,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'load/extractionPending':
      return {
        ...state,
        phase: 'extraction_pending',
        consultation: action.consultation,
        recording: action.recording,
        segments: action.segments,
        ...clearedSummary(),
        failure: null,
        rejectionReason: null,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'load/extractionFailed':
      return {
        ...state,
        phase: 'extraction_failed',
        consultation: action.consultation,
        recording: action.recording,
        segments: action.segments,
        ...clearedSummary(),
        failure: null,
        rejectionReason: null,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'load/empty':
      return {
        ...state,
        phase: 'empty',
        consultation: action.consultation,
        recording: action.recording,
        segments: [],
        ...clearedSummary(),
        failure: null,
        rejectionReason: null,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'load/expired':
      return {
        ...state,
        phase: 'expired',
        segments: [],
        ...clearedSummary(),
        failure: null,
        rejectionReason: null,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'load/deleted':
      return {
        ...state,
        phase: 'deleted',
        consultation: action.consultation,
        segments: [],
        ...clearedSummary(),
        failure: null,
        rejectionReason: null,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'load/failed':
      return {
        ...state,
        phase: 'error',
        segments: [],
        ...clearedSummary(),
        failure: action.failure,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'connectivity/lost':
      // The browser never keeps transcript or summary content rendered offline (FEAT-003,
      // FEAT-004, user-flow Error recovery).
      return {
        ...state,
        segments: [],
        ...clearedSummary(),
        failure: action.failure,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'summary/ready':
      return {
        ...state,
        consultation: action.consultation,
        recording: action.recording,
        ...summaryReadyFields(action.summary, action.items),
        failure: null,
        rejectionReason: null,
        retryingSummary: false,
        summaryRetryFailure: null,
      };
    case 'tab/select':
      return { ...state, activeTab: action.tab };
    case 'transcriptionRetry/start':
      return {
        ...state,
        retryingTranscription: true,
        transcriptionRetryFailure: null,
      };
    case 'transcriptionRetry/accepted':
      return {
        ...state,
        phase: 'processing',
        consultation: action.consultation,
        segments: [],
        ...clearedSummary(),
        failure: null,
        rejectionReason: null,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'transcriptionRetry/refused':
      if (action.reason !== null) {
        return {
          ...state,
          phase: 'no_usable_speech',
          consultation: action.consultation,
          recording: action.recording,
          segments: [],
          ...clearedSummary(),
          failure: null,
          rejectionReason: action.reason,
          retryingTranscription: false,
          transcriptionRetryFailure: null,
        };
      }
      return {
        ...state,
        phase: 'retry_refused',
        consultation: action.consultation,
        recording: action.recording,
        segments: [],
        ...clearedSummary(),
        failure: null,
        retryingTranscription: false,
        transcriptionRetryFailure: null,
      };
    case 'transcriptionRetry/failed':
      return {
        ...state,
        retryingTranscription: false,
        transcriptionRetryFailure: action.message,
      };
    case 'summaryRetry/start':
      return {
        ...state,
        retryingSummary: true,
        summaryRetryFailure: null,
      };
    case 'summaryRetry/accepted':
      // C-028 returns the summary to pending and the consultation to processing while the
      // stored transcript stays available for the Transcript tab.
      return {
        ...state,
        phase: 'extraction_pending',
        consultation: action.consultation,
        ...clearedSummary(),
        failure: null,
        rejectionReason: null,
      };
    case 'summaryRetry/failed':
      return {
        ...state,
        retryingSummary: false,
        summaryRetryFailure: action.message,
      };
  }
}

/** Phases that keep the tabbed Explanation/Transcript view with transcript data available. */
export function hasTranscriptTabs(phase: ConsultationPhase): boolean {
  return (
    phase === 'visit_summary' ||
    phase === 'no_instructions' ||
    phase === 'extraction_pending' ||
    phase === 'extraction_failed'
  );
}

/**
 * Returns the visible screen state. Offline always wins; the Transcript tab maps to the
 * existing `transcript` state while the Explanation tab reports the summary phase.
 */
export function consultationViewStateFor(
  state: ConsultationChatState,
  isOnline: boolean,
): ConsultationViewState {
  if (!isOnline || state.failure?.kind === 'offline') return 'offline';
  if (state.activeTab === 'transcript' && hasTranscriptTabs(state.phase)) {
    return 'transcript';
  }
  return state.phase;
}
