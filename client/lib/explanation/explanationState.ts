import { ApiError } from '@/lib/api/client';
import type {
  ConsultationStatus,
  Explanation,
  ExplanationStatementWithCitations,
} from '@/lib/api/types';

/**
 * Explanation lifecycle state for Consultation Chat (FEAT-005, C-018, C-020, screen
 * 04-consultation-chat). The visit summary stays visible while the explanation is loading,
 * pending, or failed; a ready explanation replaces it. Failed and pending states never keep
 * or publish partial statement text.
 */

export type ExplanationPhase = 'idle' | 'loading' | 'pending' | 'ready' | 'failed';

export interface ExplanationState {
  phase: ExplanationPhase;
  explanation: Explanation | null;
  statements: ExplanationStatementWithCitations[];
  retrying: boolean;
  retryFailure: string | null;
}

export type ExplanationAction =
  | { type: 'reset' }
  | { type: 'load/start' }
  | { type: 'load/pending' }
  | { type: 'load/failed' }
  | {
      type: 'load/ready';
      explanation: Explanation;
      statements: ExplanationStatementWithCitations[];
    }
  | { type: 'retry/start' }
  | { type: 'retry/accepted'; explanation?: Explanation }
  | { type: 'retry/failed'; message: string };

export const initialExplanationState: ExplanationState = {
  phase: 'idle',
  explanation: null,
  statements: [],
  retrying: false,
  retryFailure: null,
};

function cleared(): Pick<
  ExplanationState,
  'explanation' | 'statements' | 'retrying' | 'retryFailure'
> {
  return {
    explanation: null,
    statements: [],
    retrying: false,
    retryFailure: null,
  };
}

export function explanationReducer(
  state: ExplanationState,
  action: ExplanationAction,
): ExplanationState {
  switch (action.type) {
    case 'reset':
      return { ...state, phase: 'idle', ...cleared() };
    case 'load/start':
      return { ...state, phase: 'loading', ...cleared() };
    case 'load/pending':
      return { ...state, phase: 'pending', ...cleared() };
    case 'load/failed':
      return { ...state, phase: 'failed', ...cleared() };
    case 'load/ready':
      // A ready response replaces any pending/failed state with the grounded statements.
      return {
        ...state,
        phase: 'ready',
        explanation: action.explanation,
        statements: action.statements,
        retrying: false,
        retryFailure: null,
      };
    case 'retry/start':
      return { ...state, retrying: true, retryFailure: null };
    case 'retry/accepted':
      // C-020 returns the explanation to pending; keep no statements while it regenerates.
      return {
        ...state,
        phase: 'pending',
        explanation: action.explanation ?? null,
        statements: [],
        retrying: false,
        retryFailure: null,
      };
    case 'retry/failed':
      return { ...state, retrying: false, retryFailure: action.message };
  }
}

/**
 * C-018 reports pending and failed explanations as 409. A failed generation carries a
 * retryable hint or a failed code; a pending generation is still running with no patient
 * retry (C-018, C-020, FEAT-005).
 */
export function explanationConflictState(
  error: ApiError,
  consultationStatus?: ConsultationStatus | null,
): 'pending' | 'failed' {
  if (error.status !== 409) return 'pending';
  const code = (error.code ?? '').toLowerCase();
  if (code.includes('pending')) return 'pending';
  if (code.includes('fail')) return 'failed';
  if (consultationStatus === 'failed') return 'failed';
  return error.retryable ? 'failed' : 'pending';
}
