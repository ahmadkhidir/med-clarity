import { describe, expect, it } from 'vitest';
import { ApiError } from '@/lib/api/client';
import type { ClientRecording, Consultation, TranscriptSegment } from '@/lib/api/types';
import {
  consultationCaption,
  formatConsultationDate,
  formatRecordingDuration,
  formatTranscriptTimestamp,
  speakerLabel,
} from './transcriptFormat';
import {
  chatFailureFromError,
  chatReducer,
  initialChatState,
  isAbortError,
  offlineChatFailure,
  rejectionFromRecording,
  viewStateFor,
  type ChatState,
} from './transcriptState';

const consultation: Consultation = {
  id: 'consult-1',
  status: 'ready',
  createdAt: '2026-12-14T10:00:00Z',
  updatedAt: '2026-12-14T10:05:00Z',
  followUpDate: null,
  retentionExpiresAt: '2026-12-28T10:00:00Z',
};

const recording: ClientRecording = {
  id: 'recording-1',
  status: 'transcribed',
  durationSeconds: 372,
  mimeType: 'audio/webm',
  sizeBytes: 1000,
  rejectionReason: null,
  uploadedAt: '2026-12-14T10:00:00Z',
  expiresAt: '2026-12-15T10:00:00Z',
};

const segment: TranscriptSegment = {
  id: 'seg-1',
  consultationId: 'consult-1',
  recordingId: 'recording-1',
  speaker: 'clinician',
  startSeconds: 42,
  endSeconds: 55,
  text: 'Take one tablet after breakfast.',
  confidence: 0.91,
  unclear: false,
  createdAt: '2026-12-14T10:05:00Z',
};

describe('transcript formatting (FEAT-003, screen 04-consultation-chat)', () => {
  it('formats transcript timestamps as mm:ss with boundary clamping', () => {
    expect(formatTranscriptTimestamp(0)).toBe('00:00');
    expect(formatTranscriptTimestamp(-3)).toBe('00:00');
    expect(formatTranscriptTimestamp(Number.NaN)).toBe('00:00');
    expect(formatTranscriptTimestamp(42)).toBe('00:42');
    expect(formatTranscriptTimestamp(61.9)).toBe('01:01');
    expect(formatTranscriptTimestamp(600)).toBe('10:00');
    expect(formatTranscriptTimestamp(999)).toBe('10:00');
  });

  it('formats recording durations and consultation captions for the subheader', () => {
    expect(formatRecordingDuration(0)).toBe('0 sec');
    expect(formatRecordingDuration(45)).toBe('45 sec');
    expect(formatRecordingDuration(120)).toBe('2 min');
    expect(formatRecordingDuration(372)).toBe('6 min 12 sec');
    expect(formatRecordingDuration(Number.NaN)).toBe('0 sec');

    expect(formatConsultationDate('not-a-date')).toBeNull();
    const date = formatConsultationDate('2026-12-14T12:00:00Z');
    expect(date).toContain('2026');
    expect(date).toMatch(/Dec/);

    expect(consultationCaption(null, null)).toBe('');
    expect(consultationCaption('2026-12-14T12:00:00Z', 372)).toContain('6 min 12 sec');
    expect(consultationCaption('2026-12-14T12:00:00Z', 372)).toContain(' · ');
  });

  it('maps transcript speakers to readable labels, including overlap', () => {
    expect(speakerLabel({ speaker: 'clinician' })).toBe('Clinician');
    expect(speakerLabel({ speaker: 'patient' })).toBe('Patient');
    expect(speakerLabel({ speaker: 'unclear' })).toBe('Speaker unclear');
  });
});

describe('consultation chat state machine (FEAT-003)', () => {
  it('moves through loading, processing, transcript, and clears content on offline', () => {
    let state: ChatState = initialChatState;
    expect(state.phase).toBe('loading');
    expect(viewStateFor(state, true)).toBe('loading');

    state = chatReducer(state, { type: 'load/processing', consultation, recording });
    expect(state.phase).toBe('processing');

    state = chatReducer(state, {
      type: 'load/ready',
      consultation,
      recording,
      segments: [segment],
    });
    expect(state.phase).toBe('transcript');
    expect(state.segments).toHaveLength(1);

    const offline = chatReducer(state, {
      type: 'connectivity/lost',
      failure: offlineChatFailure(),
    });
    expect(offline.segments).toEqual([]);
    expect(viewStateFor(offline, true)).toBe('offline');
    expect(viewStateFor(state, false)).toBe('offline');
  });

  it('handles no-speech, transcript unavailable, expired, deleted, error, and empty views', () => {
    const noSpeech = chatReducer(initialChatState, {
      type: 'load/noSpeech',
      consultation,
      recording,
      reason: 'no_speech',
    });
    expect(noSpeech.phase).toBe('no_usable_speech');
    expect(noSpeech.rejectionReason).toBe('no_speech');

    const unavailable = chatReducer(initialChatState, {
      type: 'load/transcriptUnavailable',
      consultation,
      recording,
    });
    expect(unavailable.phase).toBe('transcript_unavailable');

    expect(chatReducer(initialChatState, { type: 'load/expired' }).phase).toBe('expired');
    expect(
      chatReducer(initialChatState, { type: 'load/deleted', consultation }).phase,
    ).toBe('deleted');
    expect(
      chatReducer(initialChatState, { type: 'load/empty', consultation, recording }).phase,
    ).toBe('empty');
    expect(
      chatReducer(initialChatState, { type: 'load/failed', failure: offlineChatFailure() }).phase,
    ).toBe('error');
  });

  it('tracks C-016 retry states: pending, accepted processing, refused, and failed', () => {
    let state = chatReducer(initialChatState, {
      type: 'load/transcriptUnavailable',
      consultation,
      recording,
    });
    state = chatReducer(state, { type: 'retry/start' });
    expect(state.retrying).toBe(true);

    const accepted = chatReducer(state, {
      type: 'retry/accepted',
      consultation: { ...consultation, status: 'processing' },
    });
    expect(accepted.phase).toBe('processing');
    expect(accepted.retrying).toBe(false);
    expect(accepted.segments).toEqual([]);

    const failed = chatReducer(state, {
      type: 'retry/failed',
      message: 'Try again shortly.',
    });
    expect(failed.phase).toBe('transcript_unavailable');
    expect(failed.retrying).toBe(false);
    expect(failed.retryFailure).toBe('Try again shortly.');

    const refusedNoSpeech = chatReducer(state, {
      type: 'retry/refused',
      consultation,
      recording: { ...recording, status: 'rejected', rejectionReason: 'no_speech' },
      reason: 'no_speech',
    });
    expect(refusedNoSpeech.phase).toBe('no_usable_speech');

    const refusedRetention = chatReducer(state, {
      type: 'retry/refused',
      consultation,
      recording: null,
      reason: null,
    });
    expect(refusedRetention.phase).toBe('retry_refused');
  });

  it('classifies API failures into offline, expired, and server treatments', () => {
    const network = chatFailureFromError(
      new ApiError({ kind: 'network', message: 'failed', retryable: true }),
    );
    expect(network.kind).toBe('offline');

    const expired = chatFailureFromError(
      new ApiError({ kind: 'http', status: 410, message: 'gone', retryable: false }),
    );
    expect(expired.kind).toBe('expired');

    const server = chatFailureFromError(
      new ApiError({
        kind: 'http',
        status: 500,
        code: 'server_error',
        message: 'failed',
        retryable: true,
      }),
    );
    expect(server).toMatchObject({ kind: 'server', code: 'server_error', retryable: true });

    const unknown = chatFailureFromError(new Error('boom'));
    expect(unknown.kind).toBe('server');
  });

  it('detects abort errors and identifies rejected recordings', () => {
    expect(isAbortError(new DOMException('aborted', 'AbortError'))).toBe(true);
    expect(isAbortError(new Error('other'))).toBe(false);

    expect(rejectionFromRecording(recording)).toBeNull();
    expect(
      rejectionFromRecording({ ...recording, status: 'rejected', rejectionReason: 'no_speech' }),
    ).toBe('no_speech');
  });
});
