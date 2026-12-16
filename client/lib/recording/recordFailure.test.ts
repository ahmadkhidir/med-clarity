import { describe, expect, it } from 'vitest';
import { ApiError } from '@/lib/api/client';
import {
  bootFailureFromError,
  fileValidationFailure,
  microphoneFailureFromError,
  offlineBootFailure,
  offlineUploadFailure,
  recorderUnsupportedFailure,
  recordingFailedFailure,
  rejectionFailure,
  uploadFailureFromError,
} from './recordFailure';

function httpError(status: number, retryable = false): ApiError {
  return new ApiError({
    kind: 'http',
    status,
    message: 'server failure',
    retryable,
  });
}

describe('Record failure mapping (FEAT-002, C-012)', () => {
  it('maps boot network and consent failures onto Offline, Error, and Consent points back', () => {
    expect(bootFailureFromError(new ApiError({ kind: 'network', message: 'x' }))).toMatchObject({
      kind: 'offline',
      origin: 'boot',
      retryable: true,
    });
    expect(bootFailureFromError(new ApiError({ kind: 'invalid-response', message: 'x' }))).toMatchObject(
      { kind: 'boot_failed', retryable: true },
    );
    expect(bootFailureFromError(httpError(401))).toMatchObject({ kind: 'consent', retryable: false });
    expect(bootFailureFromError(httpError(403))).toMatchObject({ kind: 'consent', retryable: false });
    expect(bootFailureFromError(httpError(404))).toMatchObject({ kind: 'consent', retryable: false });
    expect(bootFailureFromError(httpError(410))).toMatchObject({ kind: 'expired', retryable: false });
    expect(bootFailureFromError(httpError(500))).toMatchObject({
      kind: 'boot_failed',
      retryable: true,
    });
    expect(bootFailureFromError(new Error('offline'))).toMatchObject({
      kind: 'boot_failed',
      retryable: true,
    });
    expect(offlineBootFailure().message).toContain('offline');
    expect(offlineUploadFailure().message).toContain('waiting');
  });

  it('maps C-012 transport and schema statuses without inventing rejection states', () => {
    expect(uploadFailureFromError(httpError(413))).toMatchObject({
      kind: 'file_too_large',
      origin: 'upload',
      retryable: false,
    });
    expect(uploadFailureFromError(httpError(413)).message).toContain('25 MB');
    expect(uploadFailureFromError(httpError(415))).toMatchObject({
      kind: 'unsupported_format',
      retryable: false,
    });
    expect(uploadFailureFromError(httpError(415)).message).toContain('MP3, M4A, WAV, or WebM');
    expect(uploadFailureFromError(httpError(422))).toMatchObject({
      kind: 'malformed',
      retryable: false,
    });
    expect(uploadFailureFromError(httpError(401))).toMatchObject({ kind: 'expired' });
    expect(uploadFailureFromError(httpError(410))).toMatchObject({ kind: 'expired' });
    expect(uploadFailureFromError(httpError(409))).toMatchObject({ kind: 'conflict' });
    expect(uploadFailureFromError(httpError(403))).toMatchObject({ kind: 'consent' });
    expect(uploadFailureFromError(httpError(500, true))).toMatchObject({
      kind: 'upload_failed',
      retryable: true,
    });
    expect(uploadFailureFromError(new ApiError({ kind: 'network', message: 'x' }))).toMatchObject({
      kind: 'offline',
      retryable: true,
    });
    expect(uploadFailureFromError(new ApiError({ kind: 'invalid-response', message: 'x' }))).toMatchObject(
      { kind: 'upload_failed', retryable: true },
    );
    expect(uploadFailureFromError(new Error('boom'))).toMatchObject({
      kind: 'upload_failed',
      retryable: true,
    });
  });

  it('maps every contract rejection reason from a 201 rejected Recording', () => {
    expect(rejectionFailure('no_speech')).toEqual({ kind: 'no_speech' });
    const tooLong = rejectionFailure('too_long');
    expect(tooLong).toMatchObject({
      failure: { kind: 'too_long', retryable: false },
    });
    expect('failure' in tooLong && tooLong.failure.message).toContain('10 minutes');
    expect(rejectionFailure('unsupported_format')).toMatchObject({
      failure: { kind: 'unsupported_format', retryable: false },
    });
    expect(rejectionFailure('microphone_denied')).toMatchObject({
      failure: { kind: 'mic_denied', retryable: false },
    });
    expect(rejectionFailure('upload_failed')).toMatchObject({
      failure: { kind: 'upload_failed', retryable: false },
    });
    expect(rejectionFailure(null)).toMatchObject({
      failure: { kind: 'upload_failed', retryable: false },
    });
  });

  it('maps microphone permission and device failures to actionable states', () => {
    expect(
      microphoneFailureFromError(Object.assign(new Error('denied'), { name: 'NotAllowedError' })),
    ).toMatchObject({ kind: 'mic_denied', retryable: true });
    expect(
      microphoneFailureFromError(
        Object.assign(new Error('denied'), { name: 'PermissionDeniedError' }),
      ),
    ).toMatchObject({ kind: 'mic_denied' });
    expect(
      microphoneFailureFromError(Object.assign(new Error('none'), { name: 'NotFoundError' })),
    ).toMatchObject({ kind: 'mic_unavailable', retryable: true });
    expect(
      microphoneFailureFromError(Object.assign(new Error('no'), { name: 'NotSupportedError' })),
    ).toMatchObject({ kind: 'recorder_unsupported', retryable: false });
    expect(microphoneFailureFromError(new Error('other'))).toMatchObject({
      kind: 'mic_unavailable',
    });
    expect(recorderUnsupportedFailure()).toMatchObject({
      kind: 'recorder_unsupported',
      retryable: false,
    });
    expect(recordingFailedFailure()).toMatchObject({
      kind: 'recording_failed',
      retryable: true,
    });
    expect(fileValidationFailure('unsupported_format').message).toContain(
      'MP3, M4A, WAV, or WebM',
    );
    expect(fileValidationFailure('file_too_large').message).toContain('25 MB');
  });
});
