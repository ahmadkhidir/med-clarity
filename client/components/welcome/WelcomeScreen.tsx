'use client';

import Link from 'next/link';
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react';
import { createApiClient, type PreferencesApi } from '@/lib/api/client';
import type { PreferenceLanguage } from '@/lib/api/types';
import { getOrCreateSessionKey } from '@/lib/session/sessionKey';
import {
  notifyPreferenceSaved,
  preferenceValuesFromPreference,
} from '@/lib/preferences/preferenceState';
import { useOnlineStatus } from '@/components/consent/useOnlineStatus';
import {
  WELCOME_BOUNDARY_NOTICE,
  WELCOME_ILLUSTRATION_ALT,
  WELCOME_ILLUSTRATION_SRC,
  WELCOME_LANGUAGE_LABEL,
  WELCOME_LANGUAGE_LABELS,
  WELCOME_LANGUAGE_OPTIONS,
  WELCOME_LANGUAGE_SAVED_LABEL,
  WELCOME_LANGUAGE_SAVING_LABEL,
  WELCOME_LOAD_ERROR_MESSAGE,
  WELCOME_OFFLINE_MESSAGE,
  WELCOME_PAST_LABEL,
  WELCOME_PROMISE,
  WELCOME_RETRY_LABEL,
  WELCOME_SAVE_ERROR_MESSAGE,
  WELCOME_SETTINGS_LABEL,
  WELCOME_START_LABEL,
  WELCOME_TITLE,
  isWelcomeLanguage,
  welcomeLanguageAudioNote,
} from './welcomeCopy';
import {
  describeWelcomeLoadFailure,
  describeWelcomeSaveFailure,
  offlineWelcomeFailure,
} from './welcomeFailure';
import { AlertCircleIcon, ChevronDownIcon, InfoIcon, MicrophoneIcon, WifiOffIcon } from './WelcomeIcons';
import { WelcomeLoadingSkeleton } from './WelcomeLoadingSkeleton';
import {
  buildSavePreferencesInput,
  canStartConsultation,
  initialWelcomeState,
  showPastConsultations,
  showWelcomeIllustration,
  welcomeReducer,
} from './welcomeState';

/** Consent flow entry opened by Start a consultation (screen 01-welcome exits, FEAT-001). */
export const CONSENT_ROUTE = '/consultations/new/consent';
export const HISTORY_ROUTE = '/consultations';
export const SETTINGS_ROUTE = '/settings';

/** How long the Saved badge stays beside the language select after a save (Stitch Welcome). */
export const LANGUAGE_SAVED_BADGE_MS = 2000;

export interface WelcomeScreenProps {
  /** Injectable preferences client for deterministic component tests; defaults to the typed HTTP client. */
  api?: PreferencesApi;
}

/**
 * Welcome screen composition and orchestration (screen 01-welcome, route `/`).
 *
 * Reads and writes Preference(language) through C-002/C-003 with the browser session key.
 * The Start a consultation action owns the first view; the promise and boundary notice sit
 * above it, the language select and quieter links below. Every declared state is composed:
 * Loading skeleton, first-visit illustration, Returning visit, load Error with the default
 * language and Start still available, Offline with Start and Past consultations disabled,
 * and the Language saved / save-error treatments beside the select.
 */
export function WelcomeScreen({ api: injectedApi }: WelcomeScreenProps) {
  const api = useMemo(() => injectedApi ?? createApiClient(), [injectedApi]);
  const [state, dispatch] = useReducer(welcomeReducer, initialWelcomeState);
  const [justSaved, setJustSaved] = useState(false);
  const isOnline = useOnlineStatus();

  const mountedRef = useRef(true);
  const loadPromiseRef = useRef<Promise<void> | null>(null);
  const saveInFlightRef = useRef(false);
  const savedTimerRef = useRef<number | null>(null);
  const sessionKeyRef = useRef<string | null>(null);
  const previousOnlineRef = useRef(true);

  const getSessionKey = useCallback((): string => {
    if (!sessionKeyRef.current) {
      sessionKeyRef.current = getOrCreateSessionKey();
    }
    return sessionKeyRef.current;
  }, []);

  const runLoad = useCallback(async (): Promise<void> => {
    dispatch({ type: 'load/start' });
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      if (mountedRef.current) {
        dispatch({ type: 'load/failed', failure: offlineWelcomeFailure() });
      }
      return;
    }
    try {
      const loaded = await api.getPreferences(getSessionKey());
      if (!mountedRef.current) return;
      dispatch({ type: 'load/succeeded', preference: loaded.preference });
      if (loaded.preference) {
        // Same shared preference state as Settings (FEAT-012): publish the
        // loaded language and display values app-wide.
        notifyPreferenceSaved(preferenceValuesFromPreference(loaded.preference));
      }
    } catch (error) {
      if (!mountedRef.current) return;
      dispatch({ type: 'load/failed', failure: describeWelcomeLoadFailure(error) });
    }
  }, [api, getSessionKey]);

  const startLoad = useCallback((): void => {
    if (loadPromiseRef.current) return;
    loadPromiseRef.current = runLoad().finally(() => {
      loadPromiseRef.current = null;
    });
  }, [runLoad]);

  useEffect(() => {
    mountedRef.current = true;
    startLoad();
    return () => {
      mountedRef.current = false;
      if (savedTimerRef.current !== null) {
        window.clearTimeout(savedTimerRef.current);
        savedTimerRef.current = null;
      }
    };
  }, [startLoad]);

  // Reconnecting after an offline or failed load retries the preference read once.
  useEffect(() => {
    const wasOnline = previousOnlineRef.current;
    previousOnlineRef.current = isOnline;
    if (isOnline && !wasOnline && state.phase === 'error') {
      startLoad();
    }
  }, [isOnline, state.phase, startLoad]);

  const saveLanguage = useCallback(
    async (language: PreferenceLanguage): Promise<void> => {
      saveInFlightRef.current = true;
      if (mountedRef.current) {
        dispatch({ type: 'language/save-start', language });
      }
      try {
        const input = buildSavePreferencesInput(state.preference, language);
        const saved = await api.savePreferences(getSessionKey(), input);
        if (!mountedRef.current) return;
        dispatch({ type: 'language/saved', preference: saved });
        notifyPreferenceSaved(preferenceValuesFromPreference(saved));
        setJustSaved(true);
        if (savedTimerRef.current !== null) {
          window.clearTimeout(savedTimerRef.current);
        }
        savedTimerRef.current = window.setTimeout(() => {
          savedTimerRef.current = null;
          if (mountedRef.current) setJustSaved(false);
        }, LANGUAGE_SAVED_BADGE_MS);
      } catch (error) {
        if (!mountedRef.current) return;
        dispatch({ type: 'language/save-failed', failure: describeWelcomeSaveFailure(error) });
      } finally {
        saveInFlightRef.current = false;
      }
    },
    [api, getSessionKey, state.preference],
  );

  const handleLanguageChange = (value: string): void => {
    if (!isWelcomeLanguage(value)) return;
    if (saveInFlightRef.current || state.saving || !isOnline) return;
    // Re-selecting the already saved language needs no save.
    if (value === state.savedLanguage && state.preference && !state.saveFailure) return;
    void saveLanguage(value);
  };

  const handleRetrySave = (): void => {
    if (!state.saveFailure || saveInFlightRef.current || !isOnline) return;
    void saveLanguage(state.language);
  };

  const handleRetryLoad = (): void => {
    if (state.phase === 'error') {
      startLoad();
    }
  };

  const isOffline = !isOnline;
  const showSkeleton = state.phase === 'loading';
  const viewState = showSkeleton ? 'loading' : isOffline ? 'offline' : state.phase;
  const startEnabled = canStartConsultation(state, isOnline);
  const illustrationVisible = !showSkeleton && showWelcomeIllustration(state);
  const pastVisible = showPastConsultations(state, isOnline);
  const selectDisabled = isOffline || state.saving;
  const showLoadError = !showSkeleton && !isOffline && state.phase === 'error' && state.loadFailure;
  const showSaveError = !showSkeleton && state.saveFailure && !state.saving;

  const primaryLinkClass = startEnabled
    ? 'inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md bg-primary-700 px-space-5 py-space-3 font-body text-label text-primary-100 transition-colors hover:bg-primary-900'
    : 'inline-flex min-h-control w-full cursor-not-allowed items-center justify-center gap-space-2 rounded-md bg-surface-secondary px-space-5 py-space-3 font-body text-label text-text-secondary';
  const secondaryLinkClass = isOffline
    ? 'inline-flex min-h-control w-full cursor-not-allowed items-center justify-center gap-space-2 rounded-md border-1 border-neutral-300 bg-surface-secondary px-space-5 py-space-3 font-body text-label text-text-secondary'
    : 'inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md border-1 border-primary-300 bg-primary-100 px-space-5 py-space-3 font-body text-label text-primary-900 transition-colors hover:bg-primary-300';
  const tertiaryLinkClass =
    'inline-flex min-h-touch-target w-full items-center justify-center gap-space-2 rounded-md px-space-4 py-space-2 font-body text-label text-primary-700 transition-colors hover:bg-primary-100';
  const bannerActionClass =
    'inline-flex min-h-touch-target items-center justify-center rounded-md border-1 border-neutral-500 bg-surface px-space-3 py-space-2 font-body text-label text-text-primary transition-colors hover:bg-primary-100';

  return (
    <main
      id="main-content"
      data-welcome-state={viewState}
      aria-busy={showSkeleton}
      className="mx-auto flex w-full max-w-tablet flex-1 flex-col px-screen-margin py-space-6 desktop:py-space-8"
    >
      {showSkeleton ? (
        <WelcomeLoadingSkeleton />
      ) : (
        <div
          className={
            illustrationVisible
              ? 'grid grid-cols-1 gap-space-6 desktop:grid-cols-2 desktop:items-center desktop:gap-space-8'
              : 'flex flex-col gap-space-6'
          }
        >
          <section
            aria-labelledby="welcome-title"
            className={
              illustrationVisible
                ? 'flex flex-col gap-space-5 desktop:col-start-1 desktop:row-start-1'
                : 'flex flex-col gap-space-5'
            }
          >
            <div className="flex flex-col gap-space-3">
              <h1
                id="welcome-title"
                className="text-balance font-display text-display text-primary-900"
              >
                {WELCOME_TITLE}
              </h1>
              <p className="text-pretty font-body text-body-lg text-text-primary">
                {WELCOME_PROMISE}
              </p>
            </div>

            <div
              role="note"
              aria-label="Scope notice"
              className="flex items-start gap-space-3 rounded-lg border-1 border-primary-300 bg-primary-100 p-space-4"
            >
              <InfoIcon className="mt-space-1 size-icon shrink-0 text-primary-700" />
              <p className="text-pretty font-body text-body-md text-primary-900">
                {WELCOME_BOUNDARY_NOTICE}
              </p>
            </div>

            {isOffline && (
              <div
                role="alert"
                data-failure-kind="offline"
                className="flex flex-col gap-space-3 rounded-lg border-1 border-warning-500 bg-warning-100 p-space-4 text-warning-900"
              >
                <div className="flex items-start gap-space-3">
                  <WifiOffIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
                  <p className="font-body text-body-md">{WELCOME_OFFLINE_MESSAGE}</p>
                </div>
                {state.phase === 'error' && (
                  <div>
                    <button
                      type="button"
                      onClick={handleRetryLoad}
                      className={bannerActionClass}
                    >
                      {WELCOME_RETRY_LABEL}
                    </button>
                  </div>
                )}
              </div>
            )}

            {showLoadError && (
              <div
                role="alert"
                data-failure-kind="error"
                className="flex flex-col gap-space-3 rounded-lg border-1 border-error-500 bg-error-100 p-space-4 text-error-900"
              >
                <div className="flex items-start gap-space-3">
                  <AlertCircleIcon className="mt-space-1 size-icon shrink-0 text-error-700" />
                  <p className="font-body text-body-md">{WELCOME_LOAD_ERROR_MESSAGE}</p>
                </div>
                <div>
                  <button type="button" onClick={handleRetryLoad} className={bannerActionClass}>
                    {WELCOME_RETRY_LABEL}
                  </button>
                </div>
              </div>
            )}
          </section>

          {illustrationVisible && (
            <figure className="mx-auto flex w-4/5 items-center justify-center tablet:w-1/2 desktop:col-start-2 desktop:row-span-2 desktop:row-start-1 desktop:w-full desktop:rounded-xl desktop:border-1 desktop:border-primary-300 desktop:bg-primary-100 desktop:p-space-7">
              <img
                src={WELCOME_ILLUSTRATION_SRC}
                alt={WELCOME_ILLUSTRATION_ALT}
                width={320}
                height={160}
                className="h-auto w-full"
              />
            </figure>
          )}

          <section
            aria-label="Get started"
            className={
              illustrationVisible
                ? 'flex flex-col gap-space-4 desktop:col-start-1 desktop:row-start-2'
                : 'flex flex-col gap-space-4'
            }
          >
            <Link
              href={CONSENT_ROUTE}
              aria-disabled={startEnabled ? undefined : true}
              tabIndex={startEnabled ? undefined : -1}
              onClick={(event) => {
                if (!startEnabled) event.preventDefault();
              }}
              className={primaryLinkClass}
            >
              <MicrophoneIcon className="size-icon shrink-0" />
              <span>{WELCOME_START_LABEL}</span>
            </Link>

            <div className="flex flex-col gap-space-2 pt-space-2">
              <div className="flex items-center justify-between gap-space-2">
                <label
                  htmlFor="welcome-language"
                  className="font-body text-label text-text-primary"
                >
                  {WELCOME_LANGUAGE_LABEL}
                </label>
                {state.saving && (
                  <span
                    role="status"
                    aria-live="polite"
                    className="font-body text-caption text-text-secondary"
                  >
                    {WELCOME_LANGUAGE_SAVING_LABEL}
                  </span>
                )}
                {!state.saving && justSaved && (
                  <span
                    role="status"
                    aria-live="polite"
                    className="font-body text-caption text-primary-700"
                  >
                    {WELCOME_LANGUAGE_SAVED_LABEL}
                  </span>
                )}
              </div>
              <div className="relative">
                <select
                  id="welcome-language"
                  name="welcome-language"
                  value={state.language}
                  disabled={selectDisabled}
                  aria-invalid={showSaveError ? true : undefined}
                  aria-describedby={`welcome-language-audio-note${showSaveError ? ' welcome-language-save-error' : ''}`}
                  onChange={(event) => handleLanguageChange(event.target.value)}
                  className="w-full min-h-control appearance-none rounded-md border-1 border-neutral-500 bg-surface px-space-4 py-space-2 pr-space-7 font-body text-body-md text-text-primary transition-colors hover:border-primary-500 disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary"
                >
                  {WELCOME_LANGUAGE_OPTIONS.map((language) => (
                    <option key={language} value={language}>
                      {WELCOME_LANGUAGE_LABELS[language]}
                    </option>
                  ))}
                </select>
                <ChevronDownIcon className="pointer-events-none absolute right-space-3 top-1/2 size-icon -translate-y-1/2 text-text-secondary" />
              </div>
              <p
                id="welcome-language-audio-note"
                className="font-body text-caption text-text-secondary"
              >
                {welcomeLanguageAudioNote(state.language)}
              </p>

              {showSaveError && (
                <div
                  id="welcome-language-save-error"
                  role="alert"
                  data-failure-kind="error"
                  className="flex flex-col gap-space-3 rounded-lg border-1 border-error-500 bg-error-100 p-space-4 text-error-900"
                >
                  <div className="flex items-start gap-space-3">
                    <AlertCircleIcon className="mt-space-1 size-icon shrink-0 text-error-700" />
                    <p className="font-body text-body-md">{WELCOME_SAVE_ERROR_MESSAGE}</p>
                  </div>
                  <div>
                    <button type="button" onClick={handleRetrySave} className={bannerActionClass}>
                      {WELCOME_RETRY_LABEL}
                    </button>
                  </div>
                </div>
              )}
            </div>

            <div className="flex flex-col gap-space-2 pt-space-1">
              {pastVisible && (
                <Link
                  href={HISTORY_ROUTE}
                  aria-disabled={isOffline ? true : undefined}
                  tabIndex={isOffline ? -1 : undefined}
                  onClick={(event) => {
                    if (isOffline) event.preventDefault();
                  }}
                  className={secondaryLinkClass}
                >
                  <span>{WELCOME_PAST_LABEL}</span>
                </Link>
              )}

              <Link href={SETTINGS_ROUTE} className={tertiaryLinkClass}>
                <span>{WELCOME_SETTINGS_LABEL}</span>
              </Link>
            </div>
          </section>
        </div>
      )}
    </main>
  );
}