import { ApiError } from '@/lib/api/client';
import {
  WELCOME_LOAD_ERROR_MESSAGE,
  WELCOME_OFFLINE_MESSAGE,
  WELCOME_SAVE_ERROR_MESSAGE,
} from './welcomeCopy';
import type { WelcomeFailure } from './welcomeState';

/**
 * Maps preference load/save failures onto the Welcome Error and Offline copy
 * (screen 01-welcome, C-002, C-003). Error copy never includes preference or session data.
 * A network failure while loading is the Error state, not Offline: the browser still
 * reports a connection, so Start a consultation stays available.
 */

export function offlineWelcomeFailure(): WelcomeFailure {
  return { message: WELCOME_OFFLINE_MESSAGE, code: null };
}

function failureCode(error: unknown): string | null {
  return error instanceof ApiError ? error.code : null;
}

export function describeWelcomeLoadFailure(error: unknown): WelcomeFailure {
  if (error instanceof ApiError && error.kind === 'network' && !navigator.onLine) {
    return offlineWelcomeFailure();
  }
  return { message: WELCOME_LOAD_ERROR_MESSAGE, code: failureCode(error) };
}

export function describeWelcomeSaveFailure(error: unknown): WelcomeFailure {
  if (error instanceof ApiError && error.kind === 'network' && !navigator.onLine) {
    return offlineWelcomeFailure();
  }
  return { message: WELCOME_SAVE_ERROR_MESSAGE, code: failureCode(error) };
}
