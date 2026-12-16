import { ApiError } from '@/lib/api/client';
import type {
  ClientRecording,
  Consultation,
  RecordingRejectionReason,
  TranscriptSegment,
} from '@/lib/api/types';
import {
  CHAT_ERROR_MESSAGE,
  CHAT_EXPIRED_MESSAGE,
  CHAT_OFFLINE_MESSAGE,
} from './transcriptCopy';

/**
 * Consultation Chat state machine for the FEAT-003 transcript view (screen 04-consultation-chat,
 * C-006, C-013, C-015, C-016). Covers Loading, Processing, Transcript, Transcript unavailable,
 * No usable speech / recording rejected, Empty, Error, Expired, Deleted, and Offline views.
 */

export type ChatPhase =
  | 'loading'
  | 'error'
  | 'expired'
  | 'deleted'
  | 'empty'
  | 'processing'
  | 'transcript_unavailable'
  | 'no_usable_speech'
  | 'retry_refused'
  | 'transcript';

export type ChatViewState = ChatPhase | 'offline';

export type ChatFailureKind = 'offline' | 'missing_link' | 'server' | 'expired';

export interface ChatFailure {
  kind: ChatFailureKind;
  message: string;
  code: string | null;
  retryable: boolean;
}

export interface ChatState {
  phase: ChatPhase;
  consultation: Consultation | null;
  recording: ClientRecording | null;
  segments: TranscriptSegment[];
  failure: ChatFailure | null;
  rejectionReason: RecordingRejectionReason | null;
  retrying: boolean;
  retryFailure: string | null;
}

export type ChatAction =
  | { type: 'load/start' }
  | { type: 'load/ready'; consultation: Consultation; recording: ClientRecording | null; segments: TranscriptSegment[] }
  | { type: 'load/processing'; consultation: Consultation; recording: ClientRecording | null }
  | { type: 'load/transcriptUnavailable'; consultation: Consultation; recording: ClientRecording | null }
  | { type: 'load/noSpeech'; consultation: Consultation; recording: ClientRecording | null; reason: RecordingRejectionReason | null }
  | { type: 'load/retryRefused'; consultation: Consultation; recording: ClientRecording | null }
  | { type: 'load/empty'; consultation: Consultation; recording: ClientRecording | null }
  | { type: 'load/expired' }
  | { type: 'load/deleted'; consultation: Consultation }
  | { type: 'load/failed'; failure: ChatFailure }
  | { type: 'connectivity/lost'; failure: ChatFailure }
  | { type: 'retry/start' }
  | { type: 'retry/accepted'; consultation: Consultation }
  | { type: 'retry/refused'; consultation: Consultation; recording: ClientRecording | null; reason: RecordingRejectionReason | null }
  | { type: 'retry/failed'; message: string };

export const initialChatState: ChatState = {
  phase: 'loading',
  consultation: null,
  recording: null,
  segments: [],
  failure: null,
  rejectionReason: null,
  retrying: false,
  retryFailure: null,
};

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case 'load/start':
      return {
        ...state,
        phase: 'loading',
        failure: null,
        retrying: false,
        retryFailure: null,
      };
    case 'load/ready':
      return {
        ...state,
        phase: 'transcript',
        consultation: action.consultation,
        recording: action.recording,
        segments: action.segments,
        failure: null,
        rejectionReason: null,
        retrying: false,
        retryFailure: null,
      };
    case 'load/processing':
      return {
        ...state,
        phase: 'processing',
        consultation: action.consultation,
        recording: action.recording,
        segments: [],
        failure: null,
        rejectionReason: null,
        retrying: false,
        retryFailure: null,
      };
    case 'load/transcriptUnavailable':
      return {
        ...state,
        phase: 'transcript_unavailable',
        consultation: action.consultation,
        recording: action.recording,
        segments: [],
        failure: null,
        rejectionReason: null,
        retrying: false,
        retryFailure: null,
      };
    case 'load/noSpeech':
      return {
        ...state,
        phase: 'no_usable_speech',
        consultation: action.consultation,
        recording: action.recording,
        segments: [],
        failure: null,
        rejectionReason: action.reason,
        retrying: false,
        retryFailure: null,
      };
    case 'load/retryRefused':
      return {
        ...state,
        phase: 'retry_refused',
        consultation: action.consultation,
        recording: action.recording,
        segments: [],
        failure: null,
        rejectionReason: null,
        retrying: false,
        retryFailure: null,
      };
    case 'load/empty':
      return {
        ...state,
        phase: 'empty',
        consultation: action.consultation,
        recording: action.recording,
        segments: [],
        failure: null,
        rejectionReason: null,
        retrying: false,
        retryFailure: null,
      };
    case 'load/expired':
      return {
        ...state,
        phase: 'expired',
        segments: [],
        failure: null,
        rejectionReason: null,
        retrying: false,
        retryFailure: null,
      };
    case 'load/deleted':
      return {
        ...state,
        phase: 'deleted',
        consultation: action.consultation,
        segments: [],
        failure: null,
        rejectionReason: null,
        retrying: false,
        retryFailure: null,
      };
    case 'load/failed':
      return {
        ...state,
        phase: 'error',
        segments: [],
        failure: action.failure,
        retrying: false,
        retryFailure: null,
      };
    case 'connectivity/lost':
      // Never keep transcript content rendered while offline (FEAT-003, user-flow Error
      // recovery: the browser never stores a transcript offline).
      return {
        ...state,
        segments: [],
        failure: action.failure,
        retrying: false,
        retryFailure: null,
      };
    case 'retry/start':
      return {
        ...state,
        retrying: true,
        retryFailure: null,
      };
    case 'retry/accepted':
      return {
        ...state,
        phase: 'processing',
        consultation: action.consultation,
        segments: [],
        failure: null,
        rejectionReason: null,
        retrying: false,
        retryFailure: null,
      };
    case 'retry/refused':
      if (action.reason !== null) {
        return {
          ...state,
          phase: 'no_usable_speech',
          consultation: action.consultation,
          recording: action.recording,
          segments: [],
          failure: null,
          rejectionReason: action.reason,
          retrying: false,
          retryFailure: null,
        };
      }
      return {
        ...state,
        phase: 'retry_refused',
        consultation: action.consultation,
        recording: action.recording,
        segments: [],
        failure: null,
        retrying: false,
        retryFailure: null,
      };
    case 'retry/failed':
      return {
        ...state,
        retrying: false,
        retryFailure: action.message,
      };
  }
}

/**
 * Returns the visible screen state. Offline always wins: the transcript and audio are
 * unavailable without a connection, and the banner offers a retry when the connection returns.
 */
export function viewStateFor(state: ChatState, isOnline: boolean): ChatViewState {
  if (!isOnline || state.failure?.kind === 'offline') return 'offline';
  return state.phase;
}

export function offlineChatFailure(): ChatFailure {
  return {
    kind: 'offline',
    message: CHAT_OFFLINE_MESSAGE,
    code: null,
    retryable: true,
  };
}

export function missingLinkFailure(message: string): ChatFailure {
  return {
    kind: 'missing_link',
    message,
    code: null,
    retryable: true,
  };
}

export function expiredChatFailure(): ChatFailure {
  return {
    kind: 'expired',
    message: CHAT_EXPIRED_MESSAGE,
    code: null,
    retryable: false,
  };
}

export function serverChatFailure(
  message: string = CHAT_ERROR_MESSAGE,
  options: { code?: string | null; retryable?: boolean } = {},
): ChatFailure {
  return {
    kind: 'server',
    message,
    code: options.code ?? null,
    retryable: options.retryable ?? true,
  };
}

/** Translates API failures into the Consultation Chat Error or Offline treatment. */
export function chatFailureFromError(error: unknown): ChatFailure {
  if (error instanceof ApiError) {
    if (error.kind === 'network') return offlineChatFailure();
    if (error.status === 410) return expiredChatFailure();
    return serverChatFailure(CHAT_ERROR_MESSAGE, {
      code: error.code,
      retryable: error.kind === 'invalid-response' || error.retryable,
    });
  }
  return serverChatFailure();
}

export function isAbortError(error: unknown): boolean {
  return (
    (error instanceof DOMException && error.name === 'AbortError') ||
    (error instanceof Error && error.name === 'AbortError')
  );
}

/** A recording rejected with any reason is replaced on the same consultation. */
export function rejectionFromRecording(
  recording: ClientRecording | null,
): RecordingRejectionReason | null {
  if (!recording || recording.status !== 'rejected') return null;
  return recording.rejectionReason;
}
