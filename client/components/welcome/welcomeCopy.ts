import type { ExplanationLanguage } from '@/lib/api/types';
import {
  EXPLANATION_LANGUAGE_LABELS,
  EXPLANATION_LANGUAGE_OPTIONS,
} from '@/lib/explanation/translationCopy';

/**
 * Welcome screen copy (screen 01-welcome, route `/`). The promise, boundary notice, and
 * action labels follow the Stitch Welcome design; language names reuse the shared picker
 * labels so the five locales read the same everywhere (FEAT-001, FEAT-012, C-002, C-003).
 */

export const WELCOME_TITLE = 'Know what your doctor said.';
export const WELCOME_PROMISE =
  "Record your consultation with your doctor's consent and get a plain explanation of your condition, tests, medicines, and next steps.";
export const WELCOME_BOUNDARY_NOTICE =
  'MedClarity only explains what was said in your visit. It does not diagnose or change your treatment.';

export const WELCOME_START_LABEL = 'Start a consultation';
export const WELCOME_PAST_LABEL = 'Past consultations';
export const WELCOME_SETTINGS_LABEL = 'Reading & audio settings';
export const WELCOME_LANGUAGE_LABEL = 'Explanation language';
export const WELCOME_LANGUAGE_SAVED_LABEL = 'Saved';
export const WELCOME_LANGUAGE_SAVING_LABEL = 'Saving…';

export const WELCOME_LOADING_MESSAGE = 'Loading welcome';
export const WELCOME_LOAD_ERROR_MESSAGE =
  "We couldn't load your saved preferences. You can still start a consultation. Try again to load your saved language.";
export const WELCOME_SAVE_ERROR_MESSAGE =
  "We couldn't save your language. Your choice stays selected below. Try again to save it.";
export const WELCOME_OFFLINE_MESSAGE =
  "You're offline. Starting a consultation and opening past consultations need a connection. Reconnect and try again.";
export const WELCOME_RETRY_LABEL = 'Try again';

export const WELCOME_ILLUSTRATION_ALT =
  'A recorded consultation turning into a clear, plain-language explanation';
export const WELCOME_ILLUSTRATION_SRC = '/first-visit-illustration/master.svg';

export const WELCOME_LANGUAGE_OPTIONS = EXPLANATION_LANGUAGE_OPTIONS;
export const WELCOME_LANGUAGE_LABELS = EXPLANATION_LANGUAGE_LABELS;

/** Audio note under the language select, per the Stitch Welcome design. */
export function welcomeLanguageAudioNote(language: ExplanationLanguage): string {
  switch (language) {
    case 'ha':
      return 'Audio playback is available in Hausa and English.';
    case 'pcm':
      return 'Nigerian Pidgin is text only. Audio playback is available in English and Hausa.';
    case 'yo':
      return 'Yoruba is text only. Audio playback is available in English and Hausa.';
    case 'ig':
      return 'Igbo is text only. Audio playback is available in English and Hausa.';
    case 'en-NG':
      return 'Audio playback is available in English and Hausa.';
  }
}

export function isWelcomeLanguage(value: unknown): value is ExplanationLanguage {
  return (
    typeof value === 'string' &&
    (WELCOME_LANGUAGE_OPTIONS as readonly string[]).includes(value)
  );
}