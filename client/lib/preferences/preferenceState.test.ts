import { describe, expect, it } from 'vitest';
import type { Preference } from '@/lib/api/types';
import {
  applyPreferenceValuesToDocument,
  cachePreferenceValues,
  defaultPreferenceValues,
  isPreferenceValues,
  loadCachedPreferenceValues,
  preferenceValuesEqual,
  preferenceValuesFromPreference,
  systemPrefersReducedMotion,
} from './preferenceState';

/**
 * Shared preference application (FEAT-012, C-002, C-003): device reduced-motion
 * defaults, document attributes for the token theme, and the reload cache.
 */

const preference: Preference = {
  id: 'pref-1',
  sessionKey: 'session-key-1',
  language: 'yo',
  textSize: 'xlarge',
  highContrast: true,
  autoplay: true,
  reduceMotion: true,
  updatedAt: '2026-12-15T10:00:00Z',
};

function memoryStorage(initial?: string) {
  let value = initial ?? null;
  return {
    getItem: () => value,
    setItem: (_key: string, next: string) => {
      value = next;
    },
    read: () => value,
  };
}

describe('preferenceState (FEAT-012)', () => {
  it('defaults reduce motion on when the device requests it, off otherwise', () => {
    expect(defaultPreferenceValues(true)).toEqual({
      language: 'en-NG',
      textSize: 'default',
      highContrast: false,
      autoplay: false,
      reduceMotion: true,
    });
    expect(defaultPreferenceValues(false).reduceMotion).toBe(false);
    expect(typeof systemPrefersReducedMotion()).toBe('boolean');
  });

  it('extracts editable values from a saved Preference entity', () => {
    expect(preferenceValuesFromPreference(preference)).toEqual({
      language: 'yo',
      textSize: 'xlarge',
      highContrast: true,
      autoplay: true,
      reduceMotion: true,
    });
  });

  it('applies text size, contrast, and motion as document attributes', () => {
    const doc = { documentElement: { dataset: {} as Record<string, string> } };
    applyPreferenceValuesToDocument(preferenceValuesFromPreference(preference), doc as never);
    expect(doc.documentElement.dataset).toEqual({
      textSize: 'xlarge',
      highContrast: 'true',
      reduceMotion: 'true',
    });
  });

  it('round-trips cached values and rejects malformed cache content', () => {
    const storage = memoryStorage();
    const values = preferenceValuesFromPreference(preference);
    cachePreferenceValues(values, storage);
    expect(loadCachedPreferenceValues(storage)).toEqual(values);
    expect(loadCachedPreferenceValues(memoryStorage('{"language":"fr"}'))).toBeNull();
    expect(loadCachedPreferenceValues(memoryStorage('not-json'))).toBeNull();
    expect(isPreferenceValues(values)).toBe(true);
    expect(isPreferenceValues({ ...values, autoplay: 'yes' })).toBe(false);
    expect(preferenceValuesEqual(values, { ...values })).toBe(true);
    expect(preferenceValuesEqual(values, { ...values, autoplay: false })).toBe(false);
  });
});