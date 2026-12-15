import { ApiError } from '@/lib/api/client';
import {
  CONSENT_CONFLICT_MESSAGE,
  CONSENT_ERROR_MESSAGE,
  CONSENT_EXPIRED_MESSAGE,
  CONSENT_OFFLINE_MESSAGE,
} from './consentCopy';
import type { ConsentFailure } from './consentState';

/**
 * Maps API-client and runtime failures onto the consent screen's Error and Offline states.
 * Error copy never includes consultation content; a network failure is the Offline state.
 */
export function offlineConsentFailure(): ConsentFailure {
  return {
    offline: true,
    message: CONSENT_OFFLINE_MESSAGE,
    code: null,
  };
}

export function describeConsentFailure(error: unknown): ConsentFailure {
  if (error instanceof ApiError) {
    if (error.kind === 'network') {
      return offlineConsentFailure();
    }
    if (error.status === 410) {
      return {
        offline: false,
        message: CONSENT_EXPIRED_MESSAGE,
        code: error.code,
      };
    }
    if (error.status === 409) {
      return {
        offline: false,
        message: CONSENT_CONFLICT_MESSAGE,
        code: error.code,
      };
    }
    return {
      offline: false,
      message: CONSENT_ERROR_MESSAGE,
      code: error.code,
    };
  }
  return {
    offline: false,
    message: CONSENT_ERROR_MESSAGE,
    code: null,
  };
}
