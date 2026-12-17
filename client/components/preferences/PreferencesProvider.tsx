'use client';

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { createApiClient, type PreferencesApi } from '@/lib/api/client';
import type { Preference } from '@/lib/api/types';
import { getOrCreateSessionKey } from '@/lib/session/sessionKey';
import {
  applyPreferenceValuesToDocument,
  cachePreferenceValues,
  defaultPreferenceValues,
  isPreferenceValues,
  loadCachedPreferenceValues,
  notifyPreferenceSaved,
  PREFERENCE_SAVED_EVENT,
  preferenceValuesFromPreference,
  systemPrefersReducedMotion,
  type PreferenceSavedDetail,
  type PreferenceValues,
} from '@/lib/preferences/preferenceState';

/**
 * App-wide preference state (FEAT-012, C-002, C-003, screen 06-settings).
 *
 * Mounted once in the root layout. On load it applies the cached values (or the
 * device-aware defaults, with reduce motion on when the device requests it) to
 * the document immediately, then reads the saved Preference through C-002 and
 * applies it. Screens that save (Welcome, Settings) broadcast through the
 * shared preference-saved event, which this provider folds back into the same
 * state, so text size, contrast, motion, language, and autoplay stay in sync
 * app-wide. A failed read keeps the cached or default values applied.
 */

export type PreferencesStatus = 'loading' | 'ready' | 'error';

export interface PreferencesContextValue {
  status: PreferencesStatus;
  /** Effective editable values: saved, else cached, else device-aware defaults. */
  values: PreferenceValues;
  /** Last Preference confirmed by the server read, or null when none is saved. */
  savedPreference: Preference | null;
  reload: () => void;
}

export const PreferencesContext = createContext<PreferencesContextValue | null>(null);

/** Preference context when a provider is mounted; null in isolated screen tests. */
export function useOptionalPreferences(): PreferencesContextValue | null {
  return useContext(PreferencesContext);
}

export interface PreferencesProviderProps {
  children: ReactNode;
  /** Injectable preferences client for deterministic tests. */
  api?: PreferencesApi;
}

export function PreferencesProvider({ children, api: injectedApi }: PreferencesProviderProps) {
  const api = useMemo(() => injectedApi ?? createApiClient(), [injectedApi]);
  const [status, setStatus] = useState<PreferencesStatus>('loading');
  const [savedPreference, setSavedPreference] = useState<Preference | null>(null);
  const [values, setValues] = useState<PreferenceValues>(
    () =>
      loadCachedPreferenceValues() ??
      defaultPreferenceValues(systemPrefersReducedMotion()),
  );

  const mountedRef = useRef(true);
  const loadPromiseRef = useRef<Promise<void> | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const sessionKeyRef = useRef<string | null>(null);
  const valuesRef = useRef(values);
  valuesRef.current = values;

  const getSessionKey = useCallback((): string => {
    if (!sessionKeyRef.current) {
      sessionKeyRef.current = getOrCreateSessionKey();
    }
    return sessionKeyRef.current;
  }, []);

  const runLoad = useCallback(async (): Promise<void> => {
    const controller = new AbortController();
    abortRef.current = controller;
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      if (mountedRef.current) setStatus('error');
      return;
    }
    try {
      const loaded = await api.getPreferences(getSessionKey(), { signal: controller.signal });
      if (!mountedRef.current || controller.signal.aborted) return;
      if (loaded.preference) {
        const next = preferenceValuesFromPreference(loaded.preference);
        setSavedPreference(loaded.preference);
        setValues(next);
        // Applying through notify also refreshes the reload cache and syncs
        // any other mounted listener without a second server read.
        notifyPreferenceSaved(next);
      } else {
        setSavedPreference(null);
      }
      setStatus('ready');
    } catch {
      if (!mountedRef.current || controller.signal.aborted) return;
      if (typeof DOMException !== 'undefined') {
        // AbortError from an unmount race stays silent; status remains loading
        // only until the remount reload completes.
      }
      setStatus('error');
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
    // Cached or default values apply app-wide before the server read settles.
    applyPreferenceValuesToDocument(valuesRef.current);
    startLoad();
    const handleSaved = (event: Event): void => {
      const detail = (event as CustomEvent<PreferenceSavedDetail>).detail;
      if (!detail || !isPreferenceValues(detail.values)) return;
      setValues(detail.values);
      setStatus('ready');
      applyPreferenceValuesToDocument(detail.values);
      cachePreferenceValues(detail.values);
    };
    window.addEventListener(PREFERENCE_SAVED_EVENT, handleSaved);
    return () => {
      mountedRef.current = false;
      window.removeEventListener(PREFERENCE_SAVED_EVENT, handleSaved);
      window.setTimeout(() => {
        if (mountedRef.current) return;
        abortRef.current?.abort();
      }, 0);
    };
  }, [startLoad]);

  const contextValue = useMemo<PreferencesContextValue>(
    () => ({ status, values, savedPreference, reload: startLoad }),
    [status, values, savedPreference, startLoad],
  );

  return <PreferencesContext.Provider value={contextValue}>{children}</PreferencesContext.Provider>;
}