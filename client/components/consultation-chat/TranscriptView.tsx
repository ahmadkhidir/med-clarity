'use client';

import type { TranscriptSegment } from '@/lib/api/types';
import { RECORDING_AUDIO_EXPIRED_MESSAGE } from '@/lib/api/client';
import {
  CHAT_AUDIO_BLOCKED,
  CHAT_AUDIO_ENDED,
  CHAT_AUDIO_ERROR,
  CHAT_AUDIO_LOADING,
  CHAT_AUDIO_PAUSE_LABEL,
  CHAT_AUDIO_PAUSED,
  CHAT_AUDIO_PLAYING,
  CHAT_AUDIO_PLAY_HINT,
  CHAT_AUDIO_PLAY_LABEL,
  CHAT_AUDIO_REPLAY_LABEL,
  CHAT_AUDIO_STATUS_LABEL,
  CHAT_RETRY_LABEL,
  CHAT_TRANSCRIPT_EMPTY_LINE,
  CHAT_TRANSCRIPT_HEADING,
  CHAT_TRANSCRIPT_PLAY_HINT,
  CHAT_TRANSCRIPT_TIMEOUT_NOTE,
  CHAT_UNCLEAR_BADGE,
  CHAT_UNCLEAR_NOTE,
} from '@/lib/transcript/transcriptCopy';
import {
  formatTranscriptTimestamp,
  speakerLabel,
} from '@/lib/transcript/transcriptFormat';
import type { TranscriptAudioController } from './useTranscriptAudio';
import {
  AlertTriangleIcon,
  PauseIcon,
  PlayIcon,
  ReplayIcon,
  RetryIcon,
} from './ChatIcons';

/**
 * Consultation Chat Transcript view (screen 04-consultation-chat, FEAT-003).
 *
 * Shows every segment in order with its speaker, timestamp, and raw words. Unclear lines keep
 * their "Unclear" marker, raw words, and note while remaining playable; tapping a line plays
 * C-014 audio from its startSeconds. An expired-audio 410 keeps the transcript text visible and
 * shows the exact retention notice.
 */

const PRIMARY_BUTTON_CLASS =
  'inline-flex min-h-touch-target items-center justify-center gap-space-2 rounded-md bg-primary-700 px-space-3 py-space-2 font-body text-label text-primary-100 transition-colors hover:bg-primary-900';
const SECONDARY_BUTTON_CLASS =
  'inline-flex min-h-touch-target items-center justify-center gap-space-2 rounded-md border-1 border-primary-300 bg-surface px-space-3 py-space-2 font-body text-label text-primary-900 transition-colors hover:bg-primary-300';

export interface TranscriptViewProps {
  segments: TranscriptSegment[];
  audio: TranscriptAudioController;
}

function playbackStatusText(
  status: TranscriptAudioController['state']['status'],
  segment: TranscriptSegment,
): string {
  const start = formatTranscriptTimestamp(segment.startSeconds);
  switch (status) {
    case 'loading':
      return CHAT_AUDIO_LOADING;
    case 'playing':
      return `${CHAT_AUDIO_PLAYING} ${start}`;
    case 'paused':
      return `${CHAT_AUDIO_PAUSED} ${start}`;
    case 'ended':
      return `${CHAT_AUDIO_ENDED} ${start}–${formatTranscriptTimestamp(segment.endSeconds)}`;
    case 'blocked':
      return `${CHAT_AUDIO_BLOCKED} ${start}`;
    case 'error':
      return CHAT_AUDIO_ERROR;
    default:
      return CHAT_TRANSCRIPT_PLAY_HINT;
  }
}

export function TranscriptView({ segments, audio }: TranscriptViewProps) {
  const { state, playSegment, pause, resume, replay } = audio;
  const selectedSegment =
    state.lineId !== null
      ? (segments.find((segment) => segment.id === state.lineId) ?? null)
      : null;
  const audioExpired = state.status === 'expired';

  return (
    <section
      id="panel-transcript"
      role="tabpanel"
      aria-labelledby="tab-transcript"
      className="flex flex-col gap-space-3"
      data-audio-status={state.status}
    >
      <div className="flex flex-col gap-space-2">
        <div className="flex flex-wrap items-center justify-between gap-space-2">
          <div
            role="tablist"
            aria-label="Consultation views"
            className="inline-flex gap-space-1 rounded-md bg-surface-secondary p-space-1"
          >
            <button
              type="button"
              role="tab"
              id="tab-transcript"
              aria-selected="true"
              aria-controls="panel-transcript"
              className="min-h-touch-target rounded-sm bg-surface px-space-3 py-space-1 font-body text-label text-primary-900 shadow-1"
            >
              {CHAT_TRANSCRIPT_HEADING}
            </button>
          </div>
          <p className="font-body text-caption text-text-secondary" aria-live="polite">
            {audioExpired ? CHAT_AUDIO_PLAY_HINT : CHAT_TRANSCRIPT_PLAY_HINT}
          </p>
        </div>
        <p className="font-body text-caption text-text-secondary">
          {CHAT_TRANSCRIPT_TIMEOUT_NOTE}
        </p>
      </div>

      {audioExpired && (
        <div
          role="alert"
          className="flex items-start gap-space-3 rounded-lg border-1 border-warning-500 bg-warning-100 p-space-4 text-warning-900"
        >
          <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
          <p className="font-body text-body-md">{RECORDING_AUDIO_EXPIRED_MESSAGE}</p>
        </div>
      )}

      {!audioExpired && selectedSegment && state.status !== 'idle' && (
        <section
          aria-label={CHAT_AUDIO_STATUS_LABEL}
          className="flex flex-col gap-space-3 rounded-lg border-1 border-primary-300 bg-primary-100 p-space-3"
        >
          <div className="flex items-start gap-space-3">
            <p
              role="status"
              aria-live="polite"
              className="flex-1 font-body text-body-md text-primary-900"
            >
              {playbackStatusText(state.status, selectedSegment)}
            </p>
          </div>

          {state.status !== 'loading' && state.status !== 'error' && (
            <div className="flex flex-wrap items-center gap-space-2">
              {(state.status === 'playing' || state.status === 'paused') && (
                <button
                  type="button"
                  onClick={() => {
                    if (state.status === 'playing') pause();
                    else void resume();
                  }}
                  aria-label={
                    state.status === 'playing'
                      ? CHAT_AUDIO_PAUSE_LABEL
                      : CHAT_AUDIO_PLAY_LABEL
                  }
                  className={PRIMARY_BUTTON_CLASS}
                >
                  {state.status === 'playing' ? (
                    <PauseIcon className="size-icon shrink-0" />
                  ) : (
                    <PlayIcon className="size-icon shrink-0" />
                  )}
                  <span>{state.status === 'playing' ? 'Pause' : 'Play'}</span>
                </button>
              )}
              {state.status === 'blocked' && (
                <button
                  type="button"
                  onClick={() => void resume()}
                  aria-label={CHAT_AUDIO_PLAY_LABEL}
                  className={PRIMARY_BUTTON_CLASS}
                >
                  <PlayIcon className="size-icon shrink-0" />
                  <span>Play</span>
                </button>
              )}
              {(state.status === 'playing' ||
                state.status === 'paused' ||
                state.status === 'ended') && (
                <button
                  type="button"
                  onClick={() => void replay()}
                  aria-label={`${CHAT_AUDIO_REPLAY_LABEL} ${formatTranscriptTimestamp(
                    selectedSegment.startSeconds,
                  )}`}
                  className={SECONDARY_BUTTON_CLASS}
                >
                  <ReplayIcon className="size-icon shrink-0" />
                  <span>Replay</span>
                </button>
              )}
            </div>
          )}

          {state.status === 'error' && (
            <div>
              <button
                type="button"
                onClick={() => void playSegment(selectedSegment)}
                className={SECONDARY_BUTTON_CLASS}
              >
                <RetryIcon className="size-icon shrink-0" />
                <span>{CHAT_RETRY_LABEL}</span>
              </button>
            </div>
          )}
        </section>
      )}

      <div className="rounded-lg border-1 border-neutral-300 bg-surface p-space-2 shadow-1">
        {segments.length === 0 ? (
          <p className="p-space-3 font-body text-body-md text-text-secondary">
            {CHAT_TRANSCRIPT_EMPTY_LINE}
          </p>
        ) : (
          <ol aria-label="Transcript lines" className="flex flex-col">
            {segments.map((segment, index) => {
              const selected = state.lineId === segment.id;
              const startLabel = formatTranscriptTimestamp(segment.startSeconds);
              return (
                <li
                  key={segment.id}
                  className={index === 0 ? undefined : 'border-t-1 border-neutral-300'}
                >
                  <button
                    type="button"
                    onClick={() => void playSegment(segment)}
                    aria-pressed={selected}
                    data-unclear={segment.unclear ? 'true' : 'false'}
                    className={`flex min-h-touch-target w-full flex-col gap-space-1 rounded-md p-space-3 text-left transition-colors ${
                      selected ? 'bg-primary-100' : 'hover:bg-primary-100'
                    }`}
                  >
                    <span className="sr-only">
                      Hear this line from {startLabel}.{' '}
                    </span>
                    <span className="flex w-full flex-wrap items-center justify-between gap-space-2">
                      <span className="flex flex-wrap items-center gap-space-2">
                        <span className="font-body text-label text-primary-700">
                          {speakerLabel(segment)}
                        </span>
                        {segment.unclear && (
                          <span className="inline-flex items-center rounded-full border-1 border-warning-300 bg-warning-100 px-space-2 py-space-1 font-body text-caption text-warning-900">
                            {CHAT_UNCLEAR_BADGE}
                          </span>
                        )}
                      </span>
                      <span className="font-body text-caption tabular-nums text-text-secondary">
                        {startLabel}
                      </span>
                    </span>
                    <span
                      className={`block whitespace-pre-wrap break-words font-body text-body-md ${
                        segment.unclear ? 'text-text-secondary' : 'text-text-primary'
                      }`}
                    >
                      {segment.text.trim().length > 0
                        ? segment.text
                        : CHAT_TRANSCRIPT_EMPTY_LINE}
                    </span>
                    {segment.unclear && (
                      <span className="flex items-start gap-space-1 font-body text-caption text-warning-900">
                        <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
                        <span>{CHAT_UNCLEAR_NOTE}</span>
                      </span>
                    )}
                  </button>
                </li>
              );
            })}
          </ol>
        )}
      </div>
    </section>
  );
}
