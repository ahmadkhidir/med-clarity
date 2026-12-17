import type { Preference, SavePreferencesInput } from '@/lib/api/types';

/**
 * Shared preference values and app-wide application (FEAT-012, C-002, C-003,
 * screen 06-settings).
 *
 * The editable fields are the C-003 request body; entity fields assigned by the
 * server stay on `Preference`. Saved values are applied to the document root as
 * `data-*` attributes that `client/theme/tokens.css` consumes (text-size scale,
 * high-contrast roles, reduced-motion durations), cached in localStorage so a
 * reload applies them before the server read settles, and broadcast with the
 * preference-saved window event so every mounted screen shares one preference
 * state. Only editable display values are cached; no consultation content is
 * stored.
 */

export type PreferenceValues = SavePreferencesInput;

export const PREFERENCE_SAVED_EVENT = 'medclarity:preference-saved';
export const PREFERENCE_CACHE_STORAGE_KEY = 'medclarity.preference';

export interface PreferenceSavedDetail {
  values: PreferenceValues;
}

const LANGUAGES: readonly string[] = ['en-NG', 'pcm', 'ha', 'yo', 'ig'];
const TEXT_SIZES: readonly string[] = ['default', 'large', 'xlarge'];

export type PreferenceCacheStorage = Pick<Storage, 'getItem' | 'setItem'>;

type PreferenceDocument = Pick<Document, 'documentElement'>;

function defaultStorage(): PreferenceCacheStorage | null {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

/** Device reduced-motion default: the app turns reduce motion on (FEAT-012). */
export function systemPrefersReducedMotion(): boolean {
  try {
    return (
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    );
  } catch {
    return false;
  }
}

export function defaultPreferenceValues(prefersReducedMotion: boolean): PreferenceValues {
  return {
    language: 'en-NG',
    textSize: 'default',
    highContrast: false,
    autoplay: false,
    reduceMotion: prefersReducedMotion,
  };
}

export function preferenceValuesFromPreference(preference: Preference): PreferenceValues {
  return {
    language: preference.language,
    textSize: preference.textSize,
    highContrast: preference.highContrast,
    autoplay: preference.autoplay,
    reduceMotion: preference.reduceMotion,
  };
}

export function isPreferenceValues(value: unknown): value is PreferenceValues {
  if (typeof value !== 'object' || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.language === 'string' &&
    LANGUAGES.includes(candidate.language) &&
    typeof candidate.textSize === 'string' &&
    TEXT_SIZES.includes(candidate.textSize) &&
    typeof candidate.highContrast === 'boolean' &&
    typeof candidate.autoplay === 'boolean' &&
    typeof candidate.reduceMotion === 'boolean'
  );
}

export function preferenceValuesEqual(a: PreferenceValues, b: PreferenceValues): boolean {
  return (
    a.language === b.language &&
    a.textSize === b.textSize &&
    a.highContrast === b.highContrast &&
    a.autoplay === b.autoplay &&
    a.reduceMotion === b.reduceMotion
  );
}

/**
 * Applies values to the document root for the whole app (FEAT-012): text-size
 * scaling, high-contrast theme roles, and reduced motion are token-driven from
 * these attributes in `client/theme/tokens.css`.
 */
export function applyPreferenceValuesToDocument(
  values: PreferenceValues,
  doc: PreferenceDocument | null = typeof document !== 'undefined' ? document : null,
): void {
  if (!doc) return;
  const root = doc.documentElement;
  root.dataset.textSize = values.textSize;
  root.dataset.highContrast = String(values.highContrast);
  root.dataset.reduceMotion = String(values.reduceMotion);
}

/** Last saved editable values from the local cache, or null on a first visit. */
export function loadCachedPreferenceValues(
  storage: PreferenceCacheStorage | null = defaultStorage(),
): PreferenceValues | null {
  if (!storage) return null;
  try {
    const raw = storage.getItem(PREFERENCE_CACHE_STORAGE_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    return isPreferenceValues(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function cachePreferenceValues(
  values: PreferenceValues,
  storage: PreferenceCacheStorage | null = defaultStorage(),
): void {
  if (!storage) return;
  try {
    storage.setItem(PREFERENCE_CACHE_STORAGE_KEY, JSON.stringify(values));
  } catch {
    // A full or blocked localStorage must not break saving; the server copy stays authoritative.
  }
}

/**
 * Publishes a newly saved preference app-wide: applies it to the document,
 * refreshes the reload cache, and notifies mounted screens through the shared
 * event so Welcome, Settings, and Consultation Chat stay in sync (FEAT-012).
 */
export function notifyPreferenceSaved(values: PreferenceValues): void {
  applyPreferenceValuesToDocument(values);
  cachePreferenceValues(values);
  try {
    if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
      const detail: PreferenceSavedDetail = { values };
      window.dispatchEvent(new CustomEvent(PREFERENCE_SAVED_EVENT, { detail }));
    }
  } catch {
    // Event delivery is best effort; the document attributes already applied.
  }
}