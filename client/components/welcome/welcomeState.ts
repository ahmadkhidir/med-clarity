import type {
  ExplanationLanguage,
  Preference,
  PreferenceLanguage,
  SavePreferencesInput,
} from '@/lib/api/types';

/**
 * Pure Welcome screen state machine (screen 01-welcome, route `/`, FEAT-001, FEAT-012,
 * C-002, C-003).
 *
 * The phase mirrors the saved preference: no saved preference is the first-visit Empty
 * state, a saved preference is the Returning visit, and a load failure is the Error state
 * with the default language kept selected. Saving a language creates the saved preference,
 * so a successful save moves a first visit to the Returning visit. A save failure keeps the
 * chosen language selected (the Language saved state) so it can be retried.
 */

export type WelcomePhase = 'loading' | 'first-visit' | 'returning' | 'error';

export interface WelcomeFailure {
  message: string;
  code: string | null;
}

export interface WelcomeState {
  phase: WelcomePhase;
  preference: Preference | null;
  /** Currently selected language; the pending choice while a save has failed. */
  language: PreferenceLanguage;
  /** Last language confirmed saved (or successfully loaded); the default when none exists. */
  savedLanguage: PreferenceLanguage;
  loadFailure: WelcomeFailure | null;
  saveFailure: WelcomeFailure | null;
  saving: boolean;
}

export type WelcomeAction =
  | { type: 'load/start' }
  | { type: 'load/succeeded'; preference: Preference | null }
  | { type: 'load/failed'; failure: WelcomeFailure }
  | { type: 'language/save-start'; language: PreferenceLanguage }
  | { type: 'language/saved'; preference: Preference }
  | { type: 'language/save-failed'; failure: WelcomeFailure };

export const DEFAULT_WELCOME_LANGUAGE: ExplanationLanguage = 'en-NG';

/** Preference defaults sent when the first language is saved before any preference exists. */
export const DEFAULT_PREFERENCE_VALUES: Omit<SavePreferencesInput, 'language'> = {
  textSize: 'default',
  highContrast: false,
  autoplay: false,
  reduceMotion: false,
};

/**
 * Builds the full C-003 body for a language change: the other editable fields keep their
 * saved values, or the defaults when nothing is saved yet (C-003 requires every field).
 */
export function buildSavePreferencesInput(
  preference: Preference | null,
  language: PreferenceLanguage,
): SavePreferencesInput {
  if (!preference) {
    return { language, ...DEFAULT_PREFERENCE_VALUES };
  }
  return {
    language,
    textSize: preference.textSize,
    highContrast: preference.highContrast,
    autoplay: preference.autoplay,
    reduceMotion: preference.reduceMotion,
  };
}

export const initialWelcomeState: WelcomeState = {
  phase: 'loading',
  preference: null,
  language: DEFAULT_WELCOME_LANGUAGE,
  savedLanguage: DEFAULT_WELCOME_LANGUAGE,
  loadFailure: null,
  saveFailure: null,
  saving: false,
};

/** The first-visit illustration shows only while no saved preference exists. */
export function showWelcomeIllustration(state: WelcomeState): boolean {
  return state.phase === 'first-visit';
}

/**
 * Past consultations appears on Returning visits, and stays present (disabled) in the
 * Offline state even before the first save, per the screen's Offline treatment.
 */
export function showPastConsultations(state: WelcomeState, isOnline: boolean): boolean {
  if (state.phase === 'loading') return false;
  return state.preference !== null || !isOnline;
}

export function canStartConsultation(state: WelcomeState, isOnline: boolean): boolean {
  return isOnline && state.phase !== 'loading';
}

export function welcomeReducer(state: WelcomeState, action: WelcomeAction): WelcomeState {
  switch (action.type) {
    case 'load/start':
      return {
        ...state,
        phase: 'loading',
        loadFailure: null,
        saveFailure: null,
        saving: false,
      };
    case 'load/succeeded':
      return {
        ...state,
        phase: action.preference ? 'returning' : 'first-visit',
        preference: action.preference,
        language: action.preference ? action.preference.language : state.language,
        savedLanguage: action.preference
          ? action.preference.language
          : DEFAULT_WELCOME_LANGUAGE,
        loadFailure: null,
        saveFailure: null,
        saving: false,
      };
    case 'load/failed':
      return {
        ...state,
        phase: 'error',
        loadFailure: action.failure,
        saveFailure: null,
        saving: false,
      };
    case 'language/save-start':
      return {
        ...state,
        language: action.language,
        saveFailure: null,
        saving: true,
      };
    case 'language/saved':
      return {
        ...state,
        phase: 'returning',
        preference: action.preference,
        language: action.preference.language,
        savedLanguage: action.preference.language,
        loadFailure: null,
        saveFailure: null,
        saving: false,
      };
    case 'language/save-failed':
      return {
        ...state,
        saveFailure: action.failure,
        saving: false,
      };
    default:
      return state;
  }
}