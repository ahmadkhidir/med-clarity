import { describe, expect, it } from 'vitest';
import type { Preference } from '@/lib/api/types';
import {
  initialSettingsState,
  settingsControlsDisabled,
  settingsReducer,
  settingsViewState,
} from './settingsState';

/**
 * Settings state transitions (screen 06-settings, FEAT-012, C-002, C-003):
 * Empty defaults, device reduced-motion default, load/save failures keeping
 * the previous values, and offline disabling.
 */

const savedPreference: Preference = {
  id: 'pref-1',
  sessionKey: 'session-key-1',
  language: 'ha',
  textSize: 'large',
  highContrast: true,
  autoplay: false,
  reduceMotion: false,
  updatedAt: '2026-12-15T10:00:00Z',
};

describe('settingsState (screen 06-settings)', () => {
  it('starts loading with device-aware defaults', () => {
    const state = initialSettingsState(true);
    expect(state.phase).toBe('loading');
    expect(state.values).toEqual({
      language: 'en-NG',
      textSize: 'default',
      highContrast: false,
      autoplay: false,
      reduceMotion: true,
    });
    expect(settingsViewState(state, true)).toBe('loading');
    expect(settingsControlsDisabled(state, true)).toBe(true);
  });

  it('loads saved values into controls and preview (Default state)', () => {
    const loaded = settingsReducer(initialSettingsState(false), {
      type: 'load/succeeded',
      preference: savedPreference,
    });
    expect(loaded.values.language).toBe('ha');
    expect(loaded.values.textSize).toBe('large');
    expect(loaded.savedValues?.highContrast).toBe(true);
    expect(settingsViewState(loaded, true)).toBe('default');
    expect(settingsControlsDisabled(loaded, true)).toBe(false);
  });

  it('keeps defaults with no saved preference (Empty state)', () => {
    const loaded = settingsReducer(initialSettingsState(false), {
      type: 'load/succeeded',
      preference: null,
    });
    expect(loaded.savedValues).toBeNull();
    expect(loaded.values.language).toBe('en-NG');
    expect(settingsViewState(loaded, true)).toBe('empty');
  });

  it('keeps previous values on a load failure (Error state)', () => {
    const loaded = settingsReducer(initialSettingsState(false), {
      type: 'load/succeeded',
      preference: savedPreference,
    });
    const failed = settingsReducer(loaded, {
      type: 'load/failed',
      failure: { message: 'Load failed', code: 'server_error' },
    });
    expect(failed.values).toEqual(loaded.values);
    expect(failed.savedValues).toEqual(loaded.savedValues);
    expect(settingsViewState(failed, true)).toBe('error');
    expect(settingsControlsDisabled(failed, true)).toBe(true);
  });

  it('keeps the previous saved preference after a save failure, pending choice shown', () => {
    const loaded = settingsReducer(initialSettingsState(false), {
      type: 'load/succeeded',
      preference: savedPreference,
    });
    const pending = { ...loaded.values, autoplay: true };
    const saving = settingsReducer(loaded, { type: 'save/start', values: pending });
    expect(saving.saving).toBe(true);
    expect(saving.values.autoplay).toBe(true);
    const failed = settingsReducer(saving, {
      type: 'save/failed',
      failure: { message: 'Save failed', code: null },
    });
    expect(failed.values.autoplay).toBe(true);
    expect(failed.savedValues?.autoplay).toBe(false);
    expect(failed.saving).toBe(false);

    const saved = settingsReducer(failed, {
      type: 'save/succeeded',
      preference: { ...savedPreference, autoplay: true },
    });
    expect(saved.savedValues?.autoplay).toBe(true);
    expect(saved.saveFailure).toBeNull();
  });

  it('reports Offline and disables controls while offline', () => {
    const loaded = settingsReducer(initialSettingsState(false), {
      type: 'load/succeeded',
      preference: savedPreference,
    });
    expect(settingsViewState(loaded, false)).toBe('offline');
    expect(settingsControlsDisabled(loaded, false)).toBe(true);
  });
});