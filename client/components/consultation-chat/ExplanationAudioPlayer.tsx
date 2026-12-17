'use client';

import type { ExplanationLanguage } from '@/lib/api/types';
import { formatAudioTime } from '@/lib/explanation/explanationAudio';
import {
  EXPLANATION_AUDIO_BLOCKED_STATUS,
  EXPLANATION_AUDIO_ENDED_STATUS,
  EXPLANATION_AUDIO_ERROR_MESSAGE,
  EXPLANATION_AUDIO_IDLE_HINT,
  EXPLANATION_AUDIO_LOADING_LABEL,
  EXPLANATION_AUDIO_LOADING_STATUS,
  EXPLANATION_AUDIO_PAUSED_STATUS,
  EXPLANATION_AUDIO_PAUSE_LABEL,
  EXPLANATION_AUDIO_PLAY_LABEL,
  EXPLANATION_AUDIO_PLAYING_STATUS,
  EXPLANATION_AUDIO_PROGRESS_LABEL,
  EXPLANATION_AUDIO_REGION_LABEL,
  EXPLANATION_AUDIO_REPLAY_LABEL,
  EXPLANATION_AUDIO_RETRY_LABEL,
  explanationAudioListenLabel,
  explanationAudioUnavailableMessage,
} from '@/lib/explanation/explanationAudioCopy';
import type { ExplanationAudioController } from './useExplanationAudio';
import styles from './ConsultationChat.module.css';
import { PauseIcon, PlayIcon, ReplayIcon, RetryIcon } from './ChatIcons';

/**
 * Explanation audio player (FEAT-008, C-021, screen 04-consultation-chat,
 * Stitch Consultation Chat audio player). A single play/pause control, steady
 * progress across ordered parts, and the language being read. Nothing plays
 * before a tap; generation failures keep the explanation text and offer
 * retry, and a blocked or muted device leaves the play control visible.
 */

export interface ExplanationAudioPlayerProps {
  audio: ExplanationAudioController;
  /** Language whose voice is actually playing (English for voice-less explanation languages). */
  audioLanguage: ExplanationLanguage;
  /** Called before a play gesture so competing audio can pause first. */
  onPlayIntent?: () => void;
}

const PLAY_BUTTON_CLASS =
  'inline-flex min-h-touch-target min-w-touch-target shrink-0 items-center justify-center rounded-full bg-primary-700 text-primary-100 transition-colors hover:bg-primary-900 disabled:cursor-not-allowed disabled:bg-surface-secondary disabled:text-text-secondary';
const REPLAY_BUTTON_CLASS =
  'inline-flex min-h-touch-target shrink-0 items-center justify-center gap-space-2 rounded-md border-1 border-primary-300 bg-surface px-space-3 py-space-2 font-body text-label text-primary-900 transition-colors hover:bg-primary-100';
const RETRY_BUTTON_CLASS =
  'inline-flex min-h-control shrink-0 items-center justify-center gap-space-2 rounded-md border-1 border-warning-500 bg-surface px-space-3 py-space-2 font-body text-label text-warning-900 transition-colors hover:bg-warning-100';

function statusText(audio: ExplanationAudioController, audioLanguage: ExplanationLanguage): string {
  switch (audio.state.status) {
    case 'loading':
      return EXPLANATION_AUDIO_LOADING_STATUS;
    case 'playing':
      return EXPLANATION_AUDIO_PLAYING_STATUS;
    case 'paused':
      return EXPLANATION_AUDIO_PAUSED_STATUS;
    case 'ended':
      return EXPLANATION_AUDIO_ENDED_STATUS;
    case 'blocked':
      return EXPLANATION_AUDIO_BLOCKED_STATUS;
    case 'error':
      return EXPLANATION_AUDIO_ERROR_MESSAGE;
    case 'unavailable':
      return explanationAudioUnavailableMessage(audioLanguage);
    default:
      return EXPLANATION_AUDIO_IDLE_HINT;
  }
}

export function ExplanationAudioPlayer({
  audio,
  audioLanguage,
  onPlayIntent,
}: ExplanationAudioPlayerProps) {
  const { state } = audio;
  const percent = Math.round(state.fraction * 100);
  const showReplay =
    state.status === 'playing' || state.status === 'paused' || state.status === 'ended';
  const showRetry = state.status === 'error';

  const handlePlayToggle = () => {
    if (state.status === 'playing') {
      audio.pause();
      return;
    }
    onPlayIntent?.();
    void audio.play();
  };

  return (
    <section
      role="region"
      aria-label={EXPLANATION_AUDIO_REGION_LABEL}
      data-audio-player-status={state.status}
      className="flex flex-col gap-space-3 rounded-lg border-1 border-primary-300 bg-primary-100 p-space-3"
    >
      <div className="flex items-center gap-space-3">
        <button
          type="button"
          onClick={handlePlayToggle}
          disabled={state.status === 'loading' || state.status === 'unavailable'}
          aria-label={
            state.status === 'loading'
              ? EXPLANATION_AUDIO_LOADING_LABEL
              : state.status === 'playing'
                ? EXPLANATION_AUDIO_PAUSE_LABEL
                : EXPLANATION_AUDIO_PLAY_LABEL
          }
          className={PLAY_BUTTON_CLASS}
        >
          {state.status === 'playing' ? (
            <PauseIcon className="size-icon shrink-0" />
          ) : (
            <PlayIcon className="size-icon shrink-0" />
          )}
        </button>

        <div className="flex min-w-0 flex-1 flex-col gap-space-1">
          <div className="flex flex-wrap items-center justify-between gap-space-2">
            <span className="min-w-0 font-body text-label text-primary-900">
              {explanationAudioListenLabel(audioLanguage)}
            </span>
            <span className="shrink-0 font-body text-caption tabular-nums text-text-secondary">
              {formatAudioTime(state.elapsedSeconds)} / {formatAudioTime(state.totalSeconds)}
            </span>
          </div>
          <progress
            aria-label={EXPLANATION_AUDIO_PROGRESS_LABEL}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
            value={percent}
            max={100}
            className={styles.audioProgress}
          />
        </div>
      </div>

      <p role="status" aria-live="polite" className="font-body text-caption text-text-secondary">
        {statusText(audio, audioLanguage)}
      </p>

      {(showReplay || showRetry) && (
        <div className="flex flex-wrap items-center gap-space-2">
          {showRetry && (
            <button
              type="button"
              onClick={() => {
                onPlayIntent?.();
                void audio.retry();
              }}
              className={RETRY_BUTTON_CLASS}
            >
              <RetryIcon className="size-icon shrink-0" />
              <span>{EXPLANATION_AUDIO_RETRY_LABEL}</span>
            </button>
          )}
          {showReplay && (
            <button
              type="button"
              onClick={() => {
                onPlayIntent?.();
                void audio.replay();
              }}
              aria-label={EXPLANATION_AUDIO_REPLAY_LABEL}
              className={REPLAY_BUTTON_CLASS}
            >
              <ReplayIcon className="size-icon shrink-0" />
              <span>Replay</span>
            </button>
          )}
        </div>
      )}

    </section>
  );
}
