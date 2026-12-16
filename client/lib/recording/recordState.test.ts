import { describe, expect, it } from 'vitest';
import type { ConsentRecord } from '@/lib/api/types';
import { MAX_RECORDING_SECONDS } from './constants';
import {
  canSelectUpload,
  canStartRecording,
  initialRecordState,
  isConsentApproved,
  recordReducer,
  viewStateFor,
  type RecordAction,
  type RecordState,
} from './recordState';
import {
  offlineUploadFailure,
  uploadFailureFromError,
} from './recordFailure';
import { ApiError } from '@/lib/api/client';

const approvedConsent: ConsentRecord = {
  id: 'consent-1',
  consultationId: 'consult-1',
  patientConsented: true,
  clinicianConsented: true,
  patientConsentedAt: '2026-12-16T10:00:00Z',
  clinicianConsentedAt: '2026-12-16T10:01:00Z',
  consentMethod: 'screen',
  declinedAt: null,
  revokedAt: null,
  createdAt: '2026-12-16T10:00:00Z',
};

function apply(actions: RecordAction[], start: RecordState = initialRecordState): RecordState {
  return actions.reduce(recordReducer, start);
}

function readyState(): RecordState {
  return recordReducer(initialRecordState, { type: 'boot/approved' });
}

function recordingState(): RecordState {
  return apply(
    [{ type: 'record/request' }, { type: 'record/started' }],
    readyState(),
  );
}

describe('Record screen state machine (screen 03-record, FEAT-002)', () => {
  it('requires both approvals without decline or revocation', () => {
    expect(isConsentApproved(approvedConsent)).toBe(true);
    expect(isConsentApproved(null)).toBe(false);
    expect(isConsentApproved({ ...approvedConsent, patientConsented: false })).toBe(false);
    expect(isConsentApproved({ ...approvedConsent, clinicianConsented: false })).toBe(false);
    expect(isConsentApproved({ ...approvedConsent, declinedAt: '2026-12-16T10:02:00Z' })).toBe(
      false,
    );
    expect(isConsentApproved({ ...approvedConsent, revokedAt: '2026-12-16T10:02:00Z' })).toBe(
      false,
    );
  });

  it('moves through boot, consent blocked, and error states', () => {
    expect(viewStateFor(initialRecordState, true)).toBe('loading');
    const blocked = recordReducer(initialRecordState, {
      type: 'boot/blocked',
      reason: 'missing_flow',
    });
    expect(blocked.phase).toBe('blocked');
    expect(blocked.blockedReason).toBe('missing_flow');
    expect(viewStateFor(blocked, true)).toBe('blocked');
    expect(canStartRecording(blocked, true)).toBe(false);

    const bootFailed = recordReducer(initialRecordState, {
      type: 'boot/failed',
      failure: uploadFailureFromError(new ApiError({ kind: 'network', message: 'x' })),
    });
    expect(bootFailed.phase).toBe('error');
    expect(viewStateFor(bootFailed, false)).toBe('offline');
    expect(viewStateFor(bootFailed, true)).toBe('offline');
    expect(canSelectUpload(bootFailed)).toBe(false);

    const approved = recordReducer(initialRecordState, { type: 'boot/approved' });
    expect(approved.consentVerified).toBe(true);
    expect(viewStateFor(approved, true)).toBe('empty');
    expect(viewStateFor(approved, false)).toBe('offline');
    expect(canStartRecording(approved, true)).toBe(true);
    expect(canStartRecording(approved, false)).toBe(false);
    expect(canSelectUpload(approved)).toBe(true);
  });

  it('tracks live recording, pause/resume, and stop', () => {
    let state = readyState();
    state = recordReducer(state, { type: 'record/request' });
    expect(state.phase).toBe('requesting');
    expect(viewStateFor(state, true)).toBe('loading');
    expect(canSelectUpload(state)).toBe(false);

    state = recordReducer(state, { type: 'record/started' });
    expect(state.phase).toBe('recording');
    expect(viewStateFor(state, true)).toBe('recording');
    state = recordReducer(state, { type: 'record/tick' });
    expect(state.elapsedSeconds).toBe(1);

    state = recordReducer(state, { type: 'record/pause', reason: 'user' });
    expect(state.phase).toBe('paused');
    expect(state.pauseReason).toBe('user');
    expect(viewStateFor(state, true)).toBe('paused');
    expect(viewStateFor(state, false)).toBe('offline');
    expect(recordReducer(state, { type: 'record/tick' }).elapsedSeconds).toBe(1);

    state = recordReducer(state, { type: 'record/resume' });
    expect(state.phase).toBe('recording');
    expect(state.pauseReason).toBeNull();
    state = recordReducer(state, { type: 'record/stopping' });
    expect(state.phase).toBe('stopping');
    expect(viewStateFor(state, true)).toBe('loading');
    expect(recordReducer(state, { type: 'record/pause', reason: 'user' }).phase).toBe(
      'stopping',
    );
  });

  it('stops automatically at ten minutes and keeps Over ten minutes while uploading', () => {
    let state = { ...recordingState(), elapsedSeconds: MAX_RECORDING_SECONDS - 1 };
    state = recordReducer(state, { type: 'record/tick' });
    expect(state.phase).toBe('limit');
    expect(state.elapsedSeconds).toBe(MAX_RECORDING_SECONDS);
    expect(state.limitReached).toBe(true);
    expect(viewStateFor(state, true)).toBe('over_ten_minutes');
    expect(recordReducer(state, { type: 'record/tick' }).elapsedSeconds).toBe(600);

    state = recordReducer(state, { type: 'upload/start', source: 'live' });
    expect(state.phase).toBe('limit');
    expect(state.uploadKind).toBe('live');
    expect(viewStateFor(state, true)).toBe('over_ten_minutes');

    const fileAfterLimit = recordReducer(state, { type: 'upload/start', source: 'file' });
    expect(fileAfterLimit.phase).toBe('uploading');
    expect(fileAfterLimit.limitReached).toBe(false);
    expect(fileAfterLimit.elapsedSeconds).toBe(0);
  });

  it('handles too-short and no-speech outcomes and resets for a retake', () => {
    const tooShort = recordReducer(recordingState(), { type: 'record/tooShort' });
    expect(tooShort.phase).toBe('too_short');
    expect(tooShort.elapsedSeconds).toBe(0);
    expect(viewStateFor(tooShort, true)).toBe('too_short');
    expect(canSelectUpload(tooShort)).toBe(true);

    const noSpeech = recordReducer(recordingState(), { type: 'record/noSpeech' });
    expect(noSpeech.phase).toBe('no_speech');
    expect(viewStateFor(noSpeech, true)).toBe('no_speech');

    const retried = recordReducer(noSpeech, { type: 'record/request' });
    expect(retried.phase).toBe('requesting');
    expect(retried.failure).toBeNull();
  });

  it('shows Offline for a paused recording or held upload and retries into Loading', () => {
    const paused = recordReducer(recordingState(), {
      type: 'record/pause',
      reason: 'offline',
    });
    expect(viewStateFor(paused, false)).toBe('offline');
    expect(viewStateFor(paused, true)).toBe('paused');

    const uploadHolding = recordReducer(
      { ...readyState(), phase: 'uploading', uploadKind: 'file' },
      { type: 'upload/failed', failure: offlineUploadFailure() },
    );
    expect(uploadHolding.phase).toBe('error');
    expect(viewStateFor(uploadHolding, false)).toBe('offline');
    expect(viewStateFor(uploadHolding, true)).toBe('offline');
    expect(canStartRecording(uploadHolding, true)).toBe(false);

    const retrying = recordReducer(uploadHolding, { type: 'upload/start', source: 'file' });
    expect(retrying.phase).toBe('uploading');
    expect(viewStateFor(retrying, true)).toBe('loading');
  });

  it('resets non-retryable upload errors to Empty only after consent is verified', () => {
    const unverified = recordReducer(initialRecordState, {
      type: 'boot/failed',
      failure: uploadFailureFromError(new ApiError({ kind: 'http', status: 500, message: 'x' })),
    });
    expect(recordReducer(unverified, { type: 'error/reset' })).toBe(unverified);

    const failed = recordReducer(readyState(), {
      type: 'upload/failed',
      failure: uploadFailureFromError(new ApiError({ kind: 'http', status: 413, message: 'x' })),
    });
    expect(viewStateFor(failed, true)).toBe('error');
    const reset = recordReducer(failed, { type: 'error/reset' });
    expect(reset.phase).toBe('empty');
    expect(reset.failure).toBeNull();
  });
});
