import { ApiError } from '@/lib/api/client';
import type { RecordingRejectionReason } from '@/lib/api/types';
import {
  RECORD_BOOT_CONSENT_MESSAGE,
  RECORD_BOOT_FAILED_MESSAGE,
  RECORD_CONFLICT_MESSAGE,
  RECORD_EXPIRED_MESSAGE,
  RECORD_FILE_TOO_LARGE_MESSAGE,
  RECORD_MALFORMED_MESSAGE,
  RECORD_MIC_DENIED_MESSAGE,
  RECORD_MIC_UNAVAILABLE_MESSAGE,
  RECORD_OFFLINE_NOTICE,
  RECORD_OFFLINE_UPLOAD_NOTICE,
  RECORD_RECORDING_FAILED_MESSAGE,
  RECORD_RECORDER_UNSUPPORTED_MESSAGE,
  RECORD_REJECTED_GENERIC_MESSAGE,
  RECORD_TOO_LONG_MESSAGE,
  RECORD_UNSUPPORTED_FORMAT_MESSAGE,
  RECORD_UPLOAD_FAILED_MESSAGE,
} from './recordCopy';
import type { RecordFailure, RecordFailureKind } from './recordState';

/**
 * Translates API and browser failures into the Record screen's Error and Offline treatments
 * (FEAT-002, C-012). Contract rejection reasons stay within the Recording schema enums.
 */

function failure(
  kind: RecordFailureKind,
  message: string,
  options: {
    origin: RecordFailure['origin'];
    retryable: boolean;
    code?: string | null;
  },
): RecordFailure {
  return {
    kind,
    message,
    origin: options.origin,
    retryable: options.retryable,
    code: options.code ?? null,
  };
}

export function offlineBootFailure(): RecordFailure {
  return failure('offline', RECORD_OFFLINE_NOTICE, {
    origin: 'boot',
    retryable: true,
  });
}

export function offlineUploadFailure(): RecordFailure {
  return failure('offline', RECORD_OFFLINE_UPLOAD_NOTICE, {
    origin: 'upload',
    retryable: true,
  });
}

export function bootFailureFromError(error: unknown): RecordFailure {
  if (error instanceof ApiError) {
    if (error.kind === 'network') return offlineBootFailure();
    if (error.status === 401 || error.status === 403 || error.status === 404) {
      return failure('consent', RECORD_BOOT_CONSENT_MESSAGE, {
        origin: 'boot',
        retryable: false,
        code: error.code,
      });
    }
    if (error.status === 410) {
      return failure('expired', RECORD_EXPIRED_MESSAGE, {
        origin: 'boot',
        retryable: false,
        code: error.code,
      });
    }
    return failure('boot_failed', RECORD_BOOT_FAILED_MESSAGE, {
      origin: 'boot',
      retryable: true,
      code: error.code,
    });
  }
  return failure('boot_failed', RECORD_BOOT_FAILED_MESSAGE, {
    origin: 'boot',
    retryable: true,
  });
}

export function uploadFailureFromError(error: unknown): RecordFailure {
  if (error instanceof ApiError) {
    if (error.kind === 'network') return offlineUploadFailure();
    if (error.status === 413) {
      return failure('file_too_large', RECORD_FILE_TOO_LARGE_MESSAGE, {
        origin: 'upload',
        retryable: false,
        code: error.code,
      });
    }
    if (error.status === 415) {
      return failure('unsupported_format', RECORD_UNSUPPORTED_FORMAT_MESSAGE, {
        origin: 'upload',
        retryable: false,
        code: error.code,
      });
    }
    if (error.status === 422) {
      return failure('malformed', RECORD_MALFORMED_MESSAGE, {
        origin: 'upload',
        retryable: false,
        code: error.code,
      });
    }
    if (error.status === 401 || error.status === 410) {
      return failure('expired', RECORD_EXPIRED_MESSAGE, {
        origin: 'upload',
        retryable: false,
        code: error.code,
      });
    }
    if (error.status === 409) {
      return failure('conflict', RECORD_CONFLICT_MESSAGE, {
        origin: 'upload',
        retryable: false,
        code: error.code,
      });
    }
    if (error.status === 403) {
      return failure('consent', RECORD_BOOT_CONSENT_MESSAGE, {
        origin: 'upload',
        retryable: false,
        code: error.code,
      });
    }
    const retryable = error.kind === 'invalid-response' || error.retryable;
    return failure('upload_failed', RECORD_UPLOAD_FAILED_MESSAGE, {
      origin: 'upload',
      retryable,
      code: error.code,
    });
  }
  return failure('upload_failed', RECORD_UPLOAD_FAILED_MESSAGE, {
    origin: 'upload',
    retryable: true,
  });
}

export function fileValidationFailure(
  reason: 'unsupported_format' | 'file_too_large',
): RecordFailure {
  return reason === 'unsupported_format'
    ? failure('unsupported_format', RECORD_UNSUPPORTED_FORMAT_MESSAGE, {
        origin: 'file',
        retryable: false,
      })
    : failure('file_too_large', RECORD_FILE_TOO_LARGE_MESSAGE, {
        origin: 'file',
        retryable: false,
      });
}

/** Maps a 201 Recording with status rejected and its contract rejectionReason. */
export function rejectionFailure(
  reason: RecordingRejectionReason | null,
): { kind: 'no_speech' } | { failure: RecordFailure } {
  if (reason === 'no_speech') return { kind: 'no_speech' };
  if (reason === 'too_long') {
    return {
      failure: failure('too_long', RECORD_TOO_LONG_MESSAGE, {
        origin: 'upload',
        retryable: false,
      }),
    };
  }
  if (reason === 'unsupported_format') {
    return {
      failure: failure('unsupported_format', RECORD_UNSUPPORTED_FORMAT_MESSAGE, {
        origin: 'upload',
        retryable: false,
      }),
    };
  }
  if (reason === 'microphone_denied') {
    return {
      failure: failure('mic_denied', RECORD_MIC_DENIED_MESSAGE, {
        origin: 'upload',
        retryable: false,
      }),
    };
  }
  if (reason === 'upload_failed') {
    return {
      failure: failure('upload_failed', RECORD_UPLOAD_FAILED_MESSAGE, {
        origin: 'upload',
        retryable: false,
      }),
    };
  }
  return {
    failure: failure('upload_failed', RECORD_REJECTED_GENERIC_MESSAGE, {
      origin: 'upload',
      retryable: false,
    }),
  };
}

export function microphoneFailureFromError(error: unknown): RecordFailure {
  const name =
    typeof error === 'object' && error !== null && 'name' in error
      ? String((error as { name?: unknown }).name ?? '')
      : '';
  if (name === 'NotAllowedError' || name === 'PermissionDeniedError' || name === 'SecurityError') {
    return failure('mic_denied', RECORD_MIC_DENIED_MESSAGE, {
      origin: 'recorder',
      retryable: true,
    });
  }
  if (name === 'NotSupportedError') {
    return failure('recorder_unsupported', RECORD_RECORDER_UNSUPPORTED_MESSAGE, {
      origin: 'recorder',
      retryable: false,
    });
  }
  return failure('mic_unavailable', RECORD_MIC_UNAVAILABLE_MESSAGE, {
    origin: 'recorder',
    retryable: true,
  });
}

export function recorderUnsupportedFailure(): RecordFailure {
  return failure('recorder_unsupported', RECORD_RECORDER_UNSUPPORTED_MESSAGE, {
    origin: 'recorder',
    retryable: false,
  });
}

export function recordingFailedFailure(): RecordFailure {
  return failure('recording_failed', RECORD_RECORDING_FAILED_MESSAGE, {
    origin: 'recorder',
    retryable: true,
  });
}
