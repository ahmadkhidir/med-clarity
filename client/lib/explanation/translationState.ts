import type { ExplanationLanguage } from '@/lib/api/types';

/**
 * Language switching state for the ready explanation (FEAT-007, C-018, C-019, screen
 * 04-consultation-chat). Switching preserves the currently displayed explanation until the
 * requested version is ready; a failed request keeps the target language so the retry
 * notice can offer the same switch again. Speech synthesis voices exist only for English
 * and Hausa (C-021, FEAT-008); every other language reports audio as unavailable.
 */

export const AUDIO_VOICE_LANGUAGES: readonly ExplanationLanguage[] = ['en-NG', 'ha'];

/** True when the explanation can be read aloud in this language (FEAT-007, C-021). */
export function hasExplanationAudioVoice(language: ExplanationLanguage): boolean {
  return AUDIO_VOICE_LANGUAGES.includes(language);
}

/**
 * The language control is disabled for the language already shown, so choosing the current
 * language makes no request (FEAT-007 edge case).
 */
export function canApplyExplanationLanguage(
  currentLanguage: ExplanationLanguage,
  targetLanguage: ExplanationLanguage,
): boolean {
  return targetLanguage !== currentLanguage;
}

export type TranslationStatus = 'idle' | 'translating' | 'failed';

export interface TranslationState {
  status: TranslationStatus;
  /** Language being loaded, or the failed target offered by the retry notice. */
  targetLanguage: ExplanationLanguage | null;
}

export type TranslationAction =
  | { type: 'translation/start'; language: ExplanationLanguage }
  | { type: 'translation/succeeded' }
  | { type: 'translation/failed'; language: ExplanationLanguage }
  | { type: 'translation/dismiss' }
  | { type: 'reset' };

export const initialTranslationState: TranslationState = {
  status: 'idle',
  targetLanguage: null,
};

export function translationReducer(
  state: TranslationState,
  action: TranslationAction,
): TranslationState {
  switch (action.type) {
    case 'translation/start':
      return { status: 'translating', targetLanguage: action.language };
    case 'translation/succeeded':
      return { status: 'idle', targetLanguage: null };
    case 'translation/failed':
      return { status: 'failed', targetLanguage: action.language };
    case 'translation/dismiss':
      return { status: 'idle', targetLanguage: null };
    case 'reset':
      return { status: 'idle', targetLanguage: null };
  }
}