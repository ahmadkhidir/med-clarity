import type { ExplanationLanguage } from '@/lib/api/types';
import { EXPLANATION_LANGUAGE_LABELS } from './translationCopy';

/**
 * Explanation audio player copy (FEAT-008, C-021, screen 04-consultation-chat,
 * Stitch Consultation Chat audio player). Plain words and short sentences; no
 * explanation text is ever interpolated into player messages.
 */

export const EXPLANATION_AUDIO_REGION_LABEL = 'Explanation audio player';
export const EXPLANATION_AUDIO_PLAY_LABEL = 'Play explanation audio';
export const EXPLANATION_AUDIO_PAUSE_LABEL = 'Pause explanation audio';
export const EXPLANATION_AUDIO_REPLAY_LABEL = 'Replay explanation audio';
export const EXPLANATION_AUDIO_RETRY_LABEL = 'Retry audio';
export const EXPLANATION_AUDIO_LOADING_LABEL = 'Loading explanation audio';
export const EXPLANATION_AUDIO_PROGRESS_LABEL = 'Audio playback progress';
export const EXPLANATION_AUDIO_LOADING_STATUS = 'Loading audio\u2026';
export const EXPLANATION_AUDIO_PLAYING_STATUS = 'Playing audio';
export const EXPLANATION_AUDIO_PAUSED_STATUS = 'Paused';
export const EXPLANATION_AUDIO_ENDED_STATUS = 'Finished playing';
export const EXPLANATION_AUDIO_BLOCKED_STATUS = 'Audio is ready. Tap play to listen.';
export const EXPLANATION_AUDIO_ERROR_MESSAGE =
  "We couldn't generate the audio. Your explanation stays here.";
/** Idle hint shown before the first tap; nothing plays without a tap (FEAT-008). */
export const EXPLANATION_AUDIO_IDLE_HINT = 'Tap play to hear the explanation.';

export function explanationAudioListenLabel(language: ExplanationLanguage): string {
  return `Listen \u00b7 ${EXPLANATION_LANGUAGE_LABELS[language]}`;
}

export function explanationAudioUnavailableMessage(language: ExplanationLanguage): string {
  return `Audio is not available in ${EXPLANATION_LANGUAGE_LABELS[language]}.`;
}
