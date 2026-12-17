import type { ExplanationLanguage, SummarySection } from '@/lib/api/types';
import { hasExplanationAudioVoice } from './translationState';

/**
 * Language picker and translated explanation copy (FEAT-007, C-018, C-019, screen
 * 04-consultation-chat). Section headings are explanation content, so they follow the
 * explanation language; empty-section copy stays the shared fixed copy settled by FEAT-005.
 * Language names follow the Stitch Consultation Chat design.
 */

export const EXPLANATION_LANGUAGE_OPTIONS: readonly ExplanationLanguage[] = [
  'en-NG',
  'pcm',
  'ha',
  'yo',
  'ig',
];

export const EXPLANATION_LANGUAGE_LABELS: Record<ExplanationLanguage, string> = {
  'en-NG': 'English (Nigeria)',
  pcm: 'Nigerian Pidgin',
  ha: 'Hausa',
  yo: 'Yoruba',
  ig: 'Igbo',
};

export const LANGUAGE_PICKER_TITLE = 'Choose explanation language';
export const LANGUAGE_PICKER_CLOSE_LABEL = 'Close';
export const LANGUAGE_APPLY_LABEL = 'Apply language';
export const LANGUAGE_CURRENT_LABEL = 'Current';

export function languagePickerTriggerLabel(language: ExplanationLanguage): string {
  return `Choose explanation language, current: ${EXPLANATION_LANGUAGE_LABELS[language]}`;
}

/** Audio note shown inside the picker for the currently chosen option (FEAT-007). */
export function languageAudioNote(language: ExplanationLanguage): string {
  const label = EXPLANATION_LANGUAGE_LABELS[language];
  if (hasExplanationAudioVoice(language)) {
    return `You can listen to the explanation in ${label}.`;
  }
  return `Audio is not available in ${label}. You can listen in English.`;
}

export const EXPLANATION_TRANSLATION_LABELS: Record<ExplanationLanguage, string> = {
  'en-NG': 'Translation',
  pcm: 'Translation',
  ha: 'Fassara',
  yo: 'Ìtumọ̀',
  ig: 'Nsụgharị',
};

/** Section headings in each explanation language (FEAT-007); English matches FEAT-005. */
export const EXPLANATION_SECTION_LABELS: Record<
  ExplanationLanguage,
  Record<SummarySection, string>
> = {
  'en-NG': {
    condition: 'Condition',
    tests: 'Tests',
    medicines: 'Medicines',
    follow_up: 'Follow-up',
    warning_signs: 'Warning signs',
  },
  pcm: {
    condition: 'Di condition',
    tests: 'Di tests',
    medicines: 'Di medicines',
    follow_up: 'Follow-up',
    warning_signs: 'Warning signs',
  },
  ha: {
    condition: 'Yanayin lafiya',
    tests: 'Gwaje-gwaje',
    medicines: 'Magunguna',
    follow_up: 'Bibiyar magani',
    warning_signs: 'Alamun gargadi',
  },
  yo: {
    condition: 'Ipò ìlera',
    tests: 'Ìdánwò',
    medicines: 'Oògùn',
    follow_up: 'Ìbẹ̀wò ìtọ̀jú',
    warning_signs: 'Àwọn àmì ìkìlọ̀',
  },
  ig: {
    condition: 'Ọnọdụ ahụike',
    tests: 'Nnwale',
    medicines: 'Ọgwụ',
    follow_up: 'Ọbịbịa ọzọ',
    warning_signs: 'Ihe ịdọ aka ná ntị',
  },
};

export function translatingStatus(language: ExplanationLanguage): string {
  return `Translating your explanation into ${EXPLANATION_LANGUAGE_LABELS[language]}…`;
}

export const TRANSLATION_FAILED_TITLE = 'Translation failed';

export function translationFailedMessage(
  targetLanguage: ExplanationLanguage,
  currentLanguage: ExplanationLanguage,
): string {
  return `We couldn't translate the explanation into ${EXPLANATION_LANGUAGE_LABELS[targetLanguage]}. Your explanation stays in ${EXPLANATION_LANGUAGE_LABELS[currentLanguage]}.`;
}

export const TRANSLATION_RETRY_LABEL = 'Retry translation';
export const TRANSLATION_DISMISS_LABEL = 'Dismiss';

export function audioUnavailableMessage(language: ExplanationLanguage): string {
  return `Audio is not available in ${EXPLANATION_LANGUAGE_LABELS[language]}.`;
}

export const AUDIO_UNAVAILABLE_ENGLISH_OFFER = 'You can listen in English instead.';

export function listenButtonLabel(language: ExplanationLanguage): string {
  return `Listen in ${EXPLANATION_LANGUAGE_LABELS[language]}`;
}