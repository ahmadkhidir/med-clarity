import { describe, expect, it } from 'vitest';
import { ApiError } from '@/lib/api/client';
import {
  CONSENT_CONFLICT_MESSAGE,
  CONSENT_ERROR_MESSAGE,
  CONSENT_EXPIRED_MESSAGE,
  CONSENT_OFFLINE_MESSAGE,
} from './consentCopy';
import { describeConsentFailure, offlineConsentFailure } from './consentFailure';

describe('consent failure mapping (screen 02-consent Error and Offline states)', () => {
  it('maps network failures to the Offline state', () => {
    const error = new ApiError({ kind: 'network', message: 'network failed', retryable: true });
    expect(describeConsentFailure(error)).toEqual({
      offline: true,
      message: CONSENT_OFFLINE_MESSAGE,
      code: null,
    });
    expect(offlineConsentFailure().offline).toBe(true);
  });

  it('maps 409 conflict and 410 expired responses to their own safe copy', () => {
    const conflict = new ApiError({
      kind: 'http',
      status: 409,
      code: 'consent_conflict',
      message: 'server text',
    });
    expect(describeConsentFailure(conflict)).toEqual({
      offline: false,
      message: CONSENT_CONFLICT_MESSAGE,
      code: 'consent_conflict',
    });

    const expired = new ApiError({ kind: 'http', status: 410, code: 'link_expired', message: 'gone' });
    expect(describeConsentFailure(expired)).toEqual({
      offline: false,
      message: CONSENT_EXPIRED_MESSAGE,
      code: 'link_expired',
    });
  });

  it('falls back to the generic consent save error for server and unknown failures', () => {
    const server = new ApiError({ kind: 'http', status: 500, message: 'server text' });
    expect(describeConsentFailure(server)).toEqual({
      offline: false,
      message: CONSENT_ERROR_MESSAGE,
      code: null,
    });
    expect(describeConsentFailure(new Error('boom'))).toEqual({
      offline: false,
      message: CONSENT_ERROR_MESSAGE,
      code: null,
    });
  });
});
