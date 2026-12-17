import { describe, expect, it } from 'vitest';
import {
  EXPLANATION_LANGUAGE_LABELS,
  EXPLANATION_LANGUAGE_OPTIONS,
  EXPLANATION_SECTION_LABELS,
  languageAudioNote,
  languagePickerTriggerLabel,
  translationFailedMessage,
  translatingStatus,
} from './translationCopy';
import {
  canApplyExplanationLanguage,
  hasExplanationAudioVoice,
  initialTranslationState,
  translationReducer,
} from './translationState';
import { groupExplanationSections } from './explanationView';

/**
 * Language switching logic for the translated explanation (FEAT-007, C-018, C-019, screen
 * 04-consultation-chat).
 */

describe('explanation language options and audio voices (FEAT-007, C-021)', () => {
  it('lists all five supported languages in picker order', () => {
    expect(EXPLANATION_LANGUAGE_OPTIONS).toEqual(['en-NG', 'pcm', 'ha', 'yo', 'ig']);
    expect(EXPLANATION_LANGUAGE_LABELS['en-NG']).toBe('English (Nigeria)');
    expect(EXPLANATION_LANGUAGE_LABELS.yo).toBe('Yoruba');
    expect(languagePickerTriggerLabel('yo')).toBe(
      'Choose explanation language, current: Yoruba',
    );
  });

  it('reports audio voices only for English and Hausa', () => {
    expect(hasExplanationAudioVoice('en-NG')).toBe(true);
    expect(hasExplanationAudioVoice('ha')).toBe(true);
    expect(hasExplanationAudioVoice('pcm')).toBe(false);
    expect(hasExplanationAudioVoice('yo')).toBe(false);
    expect(hasExplanationAudioVoice('ig')).toBe(false);
  });

  it('notes when the chosen language has no audio and offers English', () => {
    expect(languageAudioNote('yo')).toBe(
      'Audio is not available in Yoruba. You can listen in English.',
    );
    expect(languageAudioNote('ha')).toBe('You can listen to the explanation in Hausa.');
  });
});

describe('same-language rule (FEAT-007 edge case)', () => {
  it('never applies the language already shown, and applies any other', () => {
    for (const language of EXPLANATION_LANGUAGE_OPTIONS) {
      expect(canApplyExplanationLanguage(language, language)).toBe(false);
    }
    expect(canApplyExplanationLanguage('en-NG', 'yo')).toBe(true);
    expect(canApplyExplanationLanguage('yo', 'en-NG')).toBe(true);
  });
});

describe('translation switching state (FEAT-007)', () => {
  it('keeps the failed target language for the retry notice', () => {
    const translating = translationReducer(initialTranslationState, {
      type: 'translation/start',
      language: 'yo',
    });
    expect(translating).toEqual({ status: 'translating', targetLanguage: 'yo' });

    const failed = translationReducer(translating, {
      type: 'translation/failed',
      language: 'yo',
    });
    expect(failed).toEqual({ status: 'failed', targetLanguage: 'yo' });

    expect(translationReducer(failed, { type: 'translation/succeeded' })).toEqual({
      status: 'idle',
      targetLanguage: null,
    });
    expect(translationReducer(failed, { type: 'translation/dismiss' })).toEqual({
      status: 'idle',
      targetLanguage: null,
    });
    expect(translationReducer(failed, { type: 'reset' })).toEqual(initialTranslationState);
  });

  it('words the loading and failure copy around the languages involved', () => {
    expect(translatingStatus('yo')).toBe(
      'Translating your explanation into Yoruba…',
    );
    expect(translationFailedMessage('yo', 'en-NG')).toBe(
      "We couldn't translate the explanation into Yoruba. Your explanation stays in English (Nigeria).",
    );
    expect(translationFailedMessage('ig', 'yo')).toBe(
      "We couldn't translate the explanation into Igbo. Your explanation stays in Yoruba.",
    );
  });
});

describe('translated section headings (FEAT-007)', () => {
  it('keeps the settled English headings for the initial version', () => {
    const labels = groupExplanationSections([], 'en-NG').map((section) => section.meta.label);
    expect(labels).toEqual(['Condition', 'Tests', 'Medicines', 'Follow-up', 'Warning signs']);
    expect(groupExplanationSections([]).map((section) => section.meta.label)).toEqual(labels);
  });

  it('renders the section headings in the explanation language', () => {
    for (const language of EXPLANATION_LANGUAGE_OPTIONS) {
      const expected = EXPLANATION_SECTION_LABELS[language];
      const labels = groupExplanationSections([], language).map(
        (section) => section.meta.label,
      );
      expect(labels).toEqual([
        expected.condition,
        expected.tests,
        expected.medicines,
        expected.follow_up,
        expected.warning_signs,
      ]);
    }
    expect(EXPLANATION_SECTION_LABELS.yo.medicines).not.toBe(
      EXPLANATION_SECTION_LABELS['en-NG'].medicines,
    );
  });
});