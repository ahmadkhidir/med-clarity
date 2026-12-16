import type { ConsentRecord } from '@/lib/api/types';
import { MAX_RECORDING_SECONDS } from './constants';

/**
 * Pure Record screen state machine for FEAT-002 and screen 03-record.
 *
 * The reducer covers consent gating, the live recorder phases, the ten-minute auto-stop,
 * file/live upload outcomes, and the declared screen states (Loading, Empty, Error, Recording,
 * Paused, Over ten minutes, No speech, Too short, Offline). Anchors: FEAT-002, C-012, NFR-020.
 */

export type RecordPhase =
  | 'boot'
  | 'blocked'
  | 'empty'
  | 'requesting'
  | 'recording'
  | 'paused'
  | 'stopping'
  | 'uploading'
  | 'limit'
  | 'too_short'
  | 'no_speech'
  | 'error';

export type RecordViewState =
  | 'loading'
  | 'blocked'
  | 'empty'
  | 'error'
  | 'recording'
  | 'paused'
  | 'over_ten_minutes'
  | 'no_speech'
  | 'too_short'
  | 'offline';

export type BlockedReason = 'missing_flow' | 'consent_incomplete';
export type PauseReason = 'user' | 'offline' | 'visibility';
export type UploadSource = 'live' | 'file';

export type RecordFailureOrigin = 'boot' | 'recorder' | 'upload' | 'file';

export type RecordFailureKind =
  | 'offline'
  | 'consent'
  | 'expired'
  | 'conflict'
  | 'mic_denied'
  | 'mic_unavailable'
  | 'recorder_unsupported'
  | 'recording_failed'
  | 'file_too_large'
  | 'unsupported_format'
  | 'too_long'
  | 'malformed'
  | 'upload_failed'
  | 'boot_failed'
  | 'generic';

export interface RecordFailure {
  kind: RecordFailureKind;
  message: string;
  code: string | null;
  retryable: boolean;
  origin: RecordFailureOrigin;
}

export interface RecordState {
  phase: RecordPhase;
  consentVerified: boolean;
  blockedReason: BlockedReason | null;
  elapsedSeconds: number;
  pauseReason: PauseReason | null;
  failure: RecordFailure | null;
  limitReached: boolean;
  uploadKind: UploadSource | null;
}

export type RecordAction =
  | { type: 'boot/start' }
  | { type: 'boot/approved' }
  | { type: 'boot/blocked'; reason: BlockedReason }
  | { type: 'boot/failed'; failure: RecordFailure }
  | { type: 'record/request' }
  | { type: 'record/started' }
  | { type: 'record/failed'; failure: RecordFailure }
  | { type: 'record/tick' }
  | { type: 'record/pause'; reason: PauseReason }
  | { type: 'record/resume' }
  | { type: 'record/stopping' }
  | { type: 'record/tooShort' }
  | { type: 'record/noSpeech' }
  | { type: 'upload/start'; source: UploadSource }
  | { type: 'upload/failed'; failure: RecordFailure }
  | { type: 'error/reset' };

export const initialRecordState: RecordState = {
  phase: 'boot',
  consentVerified: false,
  blockedReason: null,
  elapsedSeconds: 0,
  pauseReason: null,
  failure: null,
  limitReached: false,
  uploadKind: null,
};

/** Both parties must have approved, with no decline or revocation on record (FEAT-001). */
export function isConsentApproved(consent: ConsentRecord | null): boolean {
  return Boolean(
    consent &&
      consent.patientConsented &&
      consent.clinicianConsented &&
      consent.declinedAt === null &&
      consent.revokedAt === null,
  );
}

export function canStartRecording(state: RecordState, isOnline: boolean): boolean {
  return state.phase === 'empty' && state.consentVerified && isOnline;
}

export function canSelectUpload(state: RecordState): boolean {
  if (!state.consentVerified) return false;
  return (
    state.phase === 'empty' ||
    state.phase === 'too_short' ||
    state.phase === 'no_speech' ||
    state.phase === 'error'
  );
}

/**
 * Maps the internal phase and connectivity onto the screen states declared by 03-record.
 * Connectivity overlays the active phase because Offline pauses recording and holds uploads.
 */
export function viewStateFor(state: RecordState, isOnline: boolean): RecordViewState {
  if (state.phase === 'blocked') return 'blocked';
  if (state.phase === 'error') {
    return state.failure?.kind === 'offline' || !isOnline ? 'offline' : 'error';
  }
  if (state.phase === 'boot' || state.phase === 'requesting' || state.phase === 'stopping') {
    return 'loading';
  }
  if (state.phase === 'uploading') {
    return isOnline ? 'loading' : 'offline';
  }
  if (state.phase === 'limit') return 'over_ten_minutes';
  if (!isOnline) return 'offline';
  switch (state.phase) {
    case 'empty':
      return 'empty';
    case 'recording':
      return 'recording';
    case 'paused':
      return 'paused';
    case 'too_short':
      return 'too_short';
    case 'no_speech':
      return 'no_speech';
  }
}

export function recordReducer(state: RecordState, action: RecordAction): RecordState {
  switch (action.type) {
    case 'boot/start':
      return initialRecordState;
    case 'boot/approved':
      return {
        ...initialRecordState,
        phase: 'empty',
        consentVerified: true,
      };
    case 'boot/blocked':
      return {
        ...initialRecordState,
        phase: 'blocked',
        blockedReason: action.reason,
      };
    case 'boot/failed':
      return {
        ...initialRecordState,
        phase: 'error',
        failure: action.failure,
      };
    case 'record/request': {
      if (!state.consentVerified) return state;
      if (
        state.phase !== 'empty' &&
        state.phase !== 'too_short' &&
        state.phase !== 'no_speech' &&
        state.phase !== 'error'
      ) {
        return state;
      }
      return {
        ...state,
        phase: 'requesting',
        blockedReason: null,
        elapsedSeconds: 0,
        pauseReason: null,
        failure: null,
        limitReached: false,
        uploadKind: null,
      };
    }
    case 'record/started': {
      if (state.phase !== 'requesting') return state;
      return {
        ...state,
        phase: 'recording',
        elapsedSeconds: 0,
        pauseReason: null,
        failure: null,
      };
    }
    case 'record/failed': {
      if (!state.consentVerified) return state;
      return {
        ...state,
        phase: 'error',
        elapsedSeconds: 0,
        pauseReason: null,
        failure: action.failure,
        limitReached: false,
        uploadKind: null,
      };
    }
    case 'record/tick': {
      if (state.phase !== 'recording') return state;
      const next = state.elapsedSeconds + 1;
      if (next >= MAX_RECORDING_SECONDS) {
        return {
          ...state,
          phase: 'limit',
          elapsedSeconds: MAX_RECORDING_SECONDS,
          pauseReason: null,
          limitReached: true,
          failure: null,
        };
      }
      return { ...state, elapsedSeconds: next };
    }
    case 'record/pause': {
      if (state.phase !== 'recording') return state;
      return {
        ...state,
        phase: 'paused',
        pauseReason: action.reason,
      };
    }
    case 'record/resume': {
      if (state.phase !== 'paused') return state;
      return {
        ...state,
        phase: 'recording',
        pauseReason: null,
        failure: null,
      };
    }
    case 'record/stopping': {
      if (state.phase !== 'recording' && state.phase !== 'paused') return state;
      return {
        ...state,
        phase: 'stopping',
        pauseReason: null,
      };
    }
    case 'record/tooShort': {
      if (!state.consentVerified) return state;
      return {
        ...state,
        phase: 'too_short',
        elapsedSeconds: 0,
        pauseReason: null,
        failure: null,
        limitReached: false,
        uploadKind: null,
      };
    }
    case 'record/noSpeech': {
      if (!state.consentVerified) return state;
      return {
        ...state,
        phase: 'no_speech',
        elapsedSeconds: 0,
        pauseReason: null,
        failure: null,
        limitReached: false,
        uploadKind: null,
      };
    }
    case 'upload/start': {
      if (!state.consentVerified) return state;
      const isFile = action.source === 'file';
      const limitReached = isFile ? false : state.limitReached;
      return {
        ...state,
        phase: limitReached ? 'limit' : 'uploading',
        blockedReason: null,
        elapsedSeconds: isFile ? 0 : state.elapsedSeconds,
        pauseReason: null,
        failure: null,
        limitReached,
        uploadKind: action.source,
      };
    }
    case 'upload/failed': {
      if (!state.consentVerified) return state;
      return {
        ...state,
        phase: 'error',
        pauseReason: null,
        failure: action.failure,
        uploadKind: null,
      };
    }
    case 'error/reset': {
      if (!state.consentVerified) return state;
      return {
        ...state,
        phase: 'empty',
        blockedReason: null,
        elapsedSeconds: 0,
        pauseReason: null,
        failure: null,
        limitReached: false,
        uploadKind: null,
      };
    }
  }
}
