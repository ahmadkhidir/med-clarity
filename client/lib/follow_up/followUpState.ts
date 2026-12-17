import { ApiError } from '@/lib/api/client';
import type {
  AskFollowUpResponse,
  ExplanationLanguage,
  MessageCitation,
  MessageWithCitations,
} from '@/lib/api/types';
import {
  FOLLOW_UP_MAX_QUESTION_LENGTH,
  FOLLOW_UP_OFFLINE_ERROR,
  FOLLOW_UP_PROVIDER_ERROR,
  FOLLOW_UP_RATE_LIMIT_ERROR,
  FOLLOW_UP_TOO_LONG_ERROR,
  FOLLOW_UP_VALIDATION_ERROR,
} from './followUpCopy';

/**
 * Follow-up conversation state for FEAT-006 and FEAT-009 (C-022, C-023, screen
 * 04-consultation-chat). Stored messages stay in memory only; a failed question keeps its
 * request token for duplicate-safe retry and a rate limit waits for the Retry-After delay.
 */

export type FollowUpLoadPhase = 'idle' | 'loading' | 'ready' | 'error';

export type FollowUpBlockReason = 'unauthorized' | 'consent' | 'not_found' | 'not_ready';

export type FollowUpFailureKind = 'provider' | 'rate_limit' | 'offline' | 'validation';

export interface FollowUpFailure {
  kind: FollowUpFailureKind;
  message: string;
  retryAfterSeconds: number | null;
  retryAvailableAt: number | null;
  code: string | null;
}

export interface PendingQuestion {
  text: string;
  language: ExplanationLanguage;
  requestToken: string;
  status: 'submitting' | 'failed';
  failure: FollowUpFailure | null;
}

export interface FollowUpState {
  phase: FollowUpLoadPhase;
  messages: MessageWithCitations[];
  loadFailure: string | null;
  blocked: FollowUpBlockReason | null;
  pending: PendingQuestion | null;
  composerError: string | null;
  emergencyDismissedId: string | null;
}

export type FollowUpAction =
  | { type: 'reset' }
  | { type: 'load/start' }
  | { type: 'load/ready'; messages: MessageWithCitations[] }
  | { type: 'load/failed'; message: string }
  | { type: 'load/blocked'; reason: FollowUpBlockReason }
  | { type: 'block'; reason: FollowUpBlockReason }
  | { type: 'composer/error'; message: string }
  | { type: 'composer/clearError' }
  | {
      type: 'ask/start';
      text: string;
      language: ExplanationLanguage;
      requestToken: string;
    }
  | { type: 'ask/retryStart' }
  | { type: 'ask/succeeded'; response: AskFollowUpResponse }
  | { type: 'ask/failed'; failure: FollowUpFailure }
  | { type: 'validation/failed'; message: string }
  | { type: 'emergency/dismiss'; messageId: string }
  | { type: 'emergency/reopen' }
  | { type: 'emergency/restore'; messageId: string | null };

export const initialFollowUpState: FollowUpState = {
  phase: 'idle',
  messages: [],
  loadFailure: null,
  blocked: null,
  pending: null,
  composerError: null,
  emergencyDismissedId: null,
};

/** Sorts messages oldest to newest, keeping a patient question before its agent reply. */
export function sortMessages(
  messages: readonly MessageWithCitations[],
): MessageWithCitations[] {
  return messages
    .map((message, index) => ({ message, index, time: Date.parse(message.createdAt) }))
    .sort((left, right) => {
      const timeDiff = left.time - right.time;
      if (timeDiff !== 0) return timeDiff;
      if (left.message.role !== right.message.role) {
        return left.message.role === 'patient' ? -1 : 1;
      }
      return left.index - right.index;
    })
    .map(({ message }) => message);
}

/** Merges conversation messages by id so a late C-022 response never duplicates a new exchange. */
export function mergeMessages(
  existing: readonly MessageWithCitations[],
  incoming: readonly MessageWithCitations[],
): MessageWithCitations[] {
  const byId = new Map<string, MessageWithCitations>();
  for (const message of existing) byId.set(message.id, message);
  for (const message of incoming) byId.set(message.id, message);
  return sortMessages(Array.from(byId.values()));
}

export function appendExchange(
  messages: readonly MessageWithCitations[],
  patientMessage: AskFollowUpResponse['patientMessage'],
  reply: AskFollowUpResponse['reply'],
  citations: readonly MessageCitation[],
): MessageWithCitations[] {
  return mergeMessages(messages, [
    { ...patientMessage, citations: [] },
    { ...reply, citations: [...citations] },
  ]);
}

export function createFollowUpRequestToken(): string {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return `fu-${globalThis.crypto.randomUUID()}`;
  }
  const random = Math.random().toString(36).slice(2);
  return `fu-${Date.now().toString(36)}-${random}`;
}

export function failureForProviderError(): FollowUpFailure {
  return {
    kind: 'provider',
    message: FOLLOW_UP_PROVIDER_ERROR,
    retryAfterSeconds: null,
    retryAvailableAt: null,
    code: null,
  };
}

export function failureForRateLimit(
  error: ApiError,
  now: number,
): FollowUpFailure {
  const seconds = Math.max(0, error.retryAfterSeconds ?? 1);
  return {
    kind: 'rate_limit',
    message: FOLLOW_UP_RATE_LIMIT_ERROR,
    retryAfterSeconds: seconds,
    retryAvailableAt: now + seconds * 1000,
    code: error.code,
  };
}

export function failureForOffline(): FollowUpFailure {
  return {
    kind: 'offline',
    message: FOLLOW_UP_OFFLINE_ERROR,
    retryAfterSeconds: null,
    retryAvailableAt: null,
    code: null,
  };
}

export function validationFailure(message = FOLLOW_UP_VALIDATION_ERROR): FollowUpFailure {
  return {
    kind: 'validation',
    message,
    retryAfterSeconds: null,
    retryAvailableAt: null,
    code: null,
  };
}

export function blockReasonForStatus(status: number | null): FollowUpBlockReason | null {
  if (status === 401) return 'unauthorized';
  if (status === 403) return 'consent';
  if (status === 404) return 'not_found';
  if (status === 409) return 'not_ready';
  return null;
}

/** Returns the copy for a 429 Retry-After wait, or null when retry is allowed now. */
export function rateLimitWaitCopy(
  pending: PendingQuestion | null,
  now: number,
): string | null {
  const failure = pending?.failure;
  if (!failure || failure.kind !== 'rate_limit') return null;
  if (failure.retryAvailableAt === null || now >= failure.retryAvailableAt) return null;
  const seconds = Math.max(1, Math.ceil((failure.retryAvailableAt - now) / 1000));
  return `You can try again in ${seconds} second${seconds === 1 ? '' : 's'}.`;
}

export function canRetryPending(pending: PendingQuestion | null, now: number): boolean {
  if (!pending) return false;
  if (pending.status === 'submitting') return false;
  const failure = pending.failure;
  if (!failure) return false;
  if (failure.kind === 'rate_limit' && failure.retryAvailableAt !== null) {
    return now >= failure.retryAvailableAt;
  }
  return failure.kind === 'provider';
}

export function validateQuestionDraft(text: string): string | null {
  if (text.trim().length === 0) return '';
  if (text.length > FOLLOW_UP_MAX_QUESTION_LENGTH) return FOLLOW_UP_TOO_LONG_ERROR;
  return null;
}

function clearedContent(): Pick<
  FollowUpState,
  'messages' | 'loadFailure' | 'blocked' | 'pending' | 'composerError'
> {
  return {
    messages: [],
    loadFailure: null,
    blocked: null,
    pending: null,
    composerError: null,
  };
}

export function followUpReducer(
  state: FollowUpState,
  action: FollowUpAction,
): FollowUpState {
  switch (action.type) {
    case 'reset':
      return { ...initialFollowUpState };
    case 'load/start':
      return {
        ...state,
        phase: 'loading',
        loadFailure: null,
        blocked: null,
        composerError: null,
      };
    case 'load/ready':
      return {
        ...state,
        phase: 'ready',
        messages: mergeMessages(state.messages, action.messages),
        loadFailure: null,
        blocked: null,
      };
    case 'load/failed':
      return {
        ...state,
        phase: 'error',
        loadFailure: action.message,
      };
    case 'load/blocked':
      return {
        ...state,
        phase: 'ready',
        ...clearedContent(),
        blocked: action.reason,
      };
    case 'block':
      return {
        ...state,
        ...clearedContent(),
        blocked: action.reason,
      };
    case 'composer/error':
      return {
        ...state,
        composerError: action.message,
        pending: state.pending?.status === 'submitting' ? null : state.pending,
      };
    case 'composer/clearError':
      return { ...state, composerError: null };
    case 'ask/start':
      return {
        ...state,
        pending: {
          text: action.text,
          language: action.language,
          requestToken: action.requestToken,
          status: 'submitting',
          failure: null,
        },
        composerError: null,
      };
    case 'ask/retryStart':
      if (!state.pending || state.pending.status !== 'failed') return state;
      return {
        ...state,
        pending: { ...state.pending, status: 'submitting', failure: null },
        composerError: null,
      };
    case 'ask/succeeded':
      return {
        ...state,
        phase: 'ready',
        messages: appendExchange(
          state.messages,
          action.response.patientMessage,
          action.response.reply,
          action.response.citations,
        ),
        pending: null,
        composerError: null,
        loadFailure: null,
      };
    case 'ask/failed':
      if (!state.pending) return state;
      return {
        ...state,
        pending: { ...state.pending, status: 'failed', failure: action.failure },
      };
    case 'validation/failed':
      return {
        ...state,
        pending: null,
        composerError: action.message,
      };
    case 'emergency/dismiss':
      return { ...state, emergencyDismissedId: action.messageId };
    case 'emergency/reopen':
      return { ...state, emergencyDismissedId: null };
    case 'emergency/restore':
      return { ...state, emergencyDismissedId: action.messageId };
  }
}

/** Offline send attempts never leave a pending server exchange behind. */
export function offlineSendFailure(): FollowUpFailure {
  return failureForOffline();
}

export function rateLimitFailure(error: ApiError, now: number): FollowUpFailure {
  return failureForRateLimit(error, now);
}
