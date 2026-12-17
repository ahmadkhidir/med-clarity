import type { ExplanationLanguage, PreferenceTextSize } from '@/lib/api/types';
import { EXPLANATION_LANGUAGE_LABELS, EXPLANATION_LANGUAGE_OPTIONS } from '@/lib/explanation/translationCopy';
import { hasExplanationAudioVoice } from '@/lib/explanation/translationState';
import type { PreferenceValues } from '@/lib/preferences/preferenceState';

/**
 * Settings screen copy (screen 06-settings, FEAT-012, C-002, C-003). Headings,
 * switch descriptions, and the preview sample follow the Stitch Settings
 * design; language names reuse the shared explanation labels.
 */

export const SETTINGS_TITLE = 'Reading & audio settings';
export const SETTINGS_SUBTITLE = 'Adjust how MedClarity reads and displays your consultation explanations.';
export const SETTINGS_LOADING_MESSAGE = 'Loading settings';
export const SETTINGS_LANGUAGE_LABEL = 'Explanation language';
export const SETTINGS_TEXT_SIZE_LABEL = 'Text size';
export const SETTINGS_SAVE_ERROR_MESSAGE =
  "We couldn't save your settings. Your previous settings stay in place. Try again to save the change.";
export const SETTINGS_LOAD_ERROR_MESSAGE =
  "We couldn't load your saved settings. Your previous settings stay shown below. Try again to load them.";
export const SETTINGS_OFFLINE_TITLE = "You're offline";
export const SETTINGS_OFFLINE_MESSAGE =
  'Changes cannot be saved while you are offline. Reconnect and try again.';
export const SETTINGS_RETRY_LABEL = 'Try again';
export const SETTINGS_SAVING_LABEL = 'Saving…';
export const SETTINGS_SAVED_LABEL = 'Saved';
export const SETTINGS_BACK_LABEL = 'Back to consultation';
export const SETTINGS_BACK_WELCOME_LABEL = 'Back to welcome';
export const SETTINGS_REVOKE_LABEL = 'Revoke consent & delete';
export const SETTINGS_DELETE_DIALOG_TITLE = 'Revoke consent and delete consultation?';
export const SETTINGS_DELETE_DIALOG_MESSAGE =
  'The audio recording and transcript will be permanently deleted within 24 hours.';
export const SETTINGS_DELETE_CANCEL_LABEL = 'Cancel';
export const SETTINGS_DELETE_CONFIRM_LABEL = 'Delete';
export const SETTINGS_DELETE_ERROR_MESSAGE =
  "We couldn't revoke consent. Your consultation stays in place. Try again to delete it.";
export const SETTINGS_REVOKING_STATUS = 'Revoking consent…';
export const SETTINGS_PREVIEW_TITLE = 'Live preview';
export const SETTINGS_PREVIEW_SAMPLE =
  'Take Amlodipine 5 mg once every morning after breakfast. Come back in 2 weeks to check your blood pressure.';

export const SETTINGS_LANGUAGE_OPTIONS = EXPLANATION_LANGUAGE_OPTIONS;
export const SETTINGS_LANGUAGE_LABELS = EXPLANATION_LANGUAGE_LABELS;

export interface TextSizeOption {
  value: PreferenceTextSize;
  label: string;
}

export const SETTINGS_TEXT_SIZE_OPTIONS: readonly TextSizeOption[] = [
  { value: 'default', label: 'Default' },
  { value: 'large', label: 'Large' },
  { value: 'xlarge', label: 'Extra large' },
];

export const SETTINGS_HIGH_CONTRAST_DESCRIPTION = 'Stronger borders and darker text';
export const SETTINGS_AUTOPLAY_DESCRIPTION = 'Start reading aloud when the explanation loads';
export const SETTINGS_REDUCE_MOTION_DESCRIPTION = 'Pause gentle breathing and transitions';

/** Preview audio line for the Audio unavailable and Autoplay on states. */
export function settingsPreviewAudioStatus(values: PreferenceValues): string {
  const label = EXPLANATION_LANGUAGE_LABELS[values.language];
  if (!hasExplanationAudioVoice(values.language)) {
    return `Audio: Not available in ${label}. You can listen in English instead.`;
  }
  if (values.autoplay) {
    return 'Audio: Autoplay on — starts after the explanation is visible.';
  }
  return `Audio: Tap Play to listen in ${label}.`;
}

/** Preview motion line for the Reduce motion state. */
export function settingsPreviewMotionStatus(values: PreferenceValues): string {
  return values.reduceMotion
    ? 'Motion: Reduced — loops paused and transitions off.'
    : 'Motion: Standard gentle transitions.';
}

export function isSettingsLanguage(value: unknown): value is ExplanationLanguage {
  return (
    typeof value === 'string' &&
    (SETTINGS_LANGUAGE_OPTIONS as readonly string[]).includes(value)
  );
}

export function isSettingsTextSize(value: unknown): value is PreferenceTextSize {
  return value === 'default' || value === 'large' || value === 'xlarge';
}