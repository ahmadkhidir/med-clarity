import type { Preference } from '@/lib/api/types';
import {
  defaultPreferenceValues,
  preferenceValuesFromPreference,
  type PreferenceValues,
} from '@/lib/preferences/preferenceState';

/**
 * Pure Settings screen state machine (screen 06-settings, FEAT-012, C-002,
 * C-003).
 *
 * `values` are the controls and live preview (the pending choice while a save
 * is in flight or has failed); `savedValues` are the last values the server
 * confirmed and are what stays applied app-wide until the next successful
 * save. A load failure keeps the shown values, a save failure keeps the
 * pending choice selected for retry, and no saved preference yet is the Empty
 * state with device-aware defaults.
 */

export type SettingsPhase = 'loading' | 'ready' | 'error';
export type SettingsViewState = 'loading' | 'offline' | 'error' | 'empty' | 'default';

export interface SettingsFailure {
  message: string;
  code: string | null;
}

export interface SettingsState {
  phase: SettingsPhase;
  preference: Preference | null;
  values: PreferenceValues;
  savedValues: PreferenceValues | null;
  loadFailure: SettingsFailure | null;
  saveFailure: SettingsFailure | null;
  saving: boolean;
}

export type SettingsAction =
  | { type: 'load/start' }
  | { type: 'load/succeeded'; preference: Preference | null }
  | { type: 'load/failed'; failure: SettingsFailure }
  | { type: 'save/start'; values: PreferenceValues }
  | { type: 'save/succeeded'; preference: Preference }
  | { type: 'save/failed'; failure: SettingsFailure };

export function initialSettingsState(prefersReducedMotion: boolean): SettingsState {
  return {
    phase: 'loading',
    preference: null,
    values: defaultPreferenceValues(prefersReducedMotion),
    savedValues: null,
    loadFailure: null,
    saveFailure: null,
    saving: false,
  };
}

export function settingsViewState(state: SettingsState, isOnline: boolean): SettingsViewState {
  if (state.phase === 'loading') return 'loading';
  if (!isOnline) return 'offline';
  if (state.phase === 'error') return 'error';
  return state.savedValues ? 'default' : 'empty';
}

/** Controls stay live only in the ready state while online and not saving. */
export function settingsControlsDisabled(state: SettingsState, isOnline: boolean): boolean {
  return state.phase !== 'ready' || !isOnline || state.saving;
}

export function settingsReducer(state: SettingsState, action: SettingsAction): SettingsState {
  switch (action.type) {
    case 'load/start':
      return {
        ...state,
        phase: 'loading',
        loadFailure: null,
        saveFailure: null,
        saving: false,
      };
    case 'load/succeeded': {
      const savedValues = action.preference
        ? preferenceValuesFromPreference(action.preference)
        : null;
      return {
        ...state,
        phase: 'ready',
        preference: action.preference,
        savedValues,
        values: savedValues ?? state.values,
        loadFailure: null,
        saveFailure: null,
        saving: false,
      };
    }
    case 'load/failed':
      return {
        ...state,
        phase: 'error',
        loadFailure: action.failure,
        saveFailure: null,
        saving: false,
      };
    case 'save/start':
      return {
        ...state,
        values: action.values,
        saveFailure: null,
        saving: true,
      };
    case 'save/succeeded': {
      const savedValues = preferenceValuesFromPreference(action.preference);
      return {
        ...state,
        phase: 'ready',
        preference: action.preference,
        savedValues,
        values: savedValues,
        loadFailure: null,
        saveFailure: null,
        saving: false,
      };
    }
    case 'save/failed':
      return {
        ...state,
        saveFailure: action.failure,
        saving: false,
      };
    default:
      return state;
  }
}