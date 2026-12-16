'use client';

import { useCallback, useEffect, useRef } from 'react';
import { RECORDING_AUDIO_EXPIRED_MESSAGE } from '@/lib/api/client';
import {
  SUMMARY_EVIDENCE_CLOSE_LABEL,
  SUMMARY_EVIDENCE_ENDED,
  SUMMARY_EVIDENCE_LOADING,
  SUMMARY_EVIDENCE_PAUSE_LABEL,
  SUMMARY_EVIDENCE_PAUSED,
  SUMMARY_EVIDENCE_PLAYING,
  SUMMARY_EVIDENCE_PLAY_PREFIX,
  SUMMARY_EVIDENCE_READY_LABEL,
  SUMMARY_EVIDENCE_REPLAY_PREFIX,
  SUMMARY_EVIDENCE_TITLE,
} from '@/lib/summary/summaryCopy';
import { formatTranscriptTimestamp, speakerLabel } from '@/lib/transcript/transcriptFormat';
import { CHAT_AUDIO_ERROR, CHAT_RETRY_LABEL } from '@/lib/transcript/transcriptCopy';
import type { SummarySourceSelection } from './VisitSummaryView';
import type { TranscriptAudioController, TranscriptAudioStatus } from './useTranscriptAudio';
import {
  AlertTriangleIcon,
  PauseIcon,
  PlayIcon,
  ReplayIcon,
  RetryIcon,
} from './ChatIcons';
import styles from './ConsultationChat.module.css';

/**
 * Evidence sheet (Mobile, Phablet, Tablet) and side panel (Desktop) for a visit summary
 * source (FEAT-004, screen 04-consultation-chat, C-014, C-017). Shows the quote and transcript
 * timestamp, opens audio playback through the existing C-014 controller, and keeps the quote
 * with the existing audio-expired copy once audio is purged after 24 hours.
 */

export interface SummaryEvidencePanelProps {
  selection: SummarySourceSelection;
  audio: TranscriptAudioController;
  onClose: () => void;
}

const PRIMARY_BUTTON_CLASS =
  'inline-flex min-h-touch-target items-center justify-center gap-space-2 rounded-md bg-primary-700 px-space-4 py-space-2 font-body text-label text-primary-100 transition-colors hover:bg-primary-900 disabled:cursor-not-allowed disabled:bg-surface-secondary disabled:text-text-secondary';
const SECONDARY_BUTTON_CLASS =
  'inline-flex min-h-touch-target items-center justify-center gap-space-2 rounded-md border-1 border-primary-300 bg-surface px-space-4 py-space-2 font-body text-label text-primary-900 transition-colors hover:bg-primary-300';

function evidenceStatusLabel(
  status: TranscriptAudioStatus,
  startLabel: string,
): string | null {
  switch (status) {
    case 'loading':
      return SUMMARY_EVIDENCE_LOADING;
    case 'ready':
      return SUMMARY_EVIDENCE_READY_LABEL;
    case 'playing':
      return `${SUMMARY_EVIDENCE_PLAYING} ${startLabel}`;
    case 'paused':
      return `${SUMMARY_EVIDENCE_PAUSED} ${startLabel}`;
    case 'ended':
      return `${SUMMARY_EVIDENCE_ENDED} ${startLabel}`;
    default:
      return null;
  }
}

export function SummaryEvidencePanel({
  selection,
  audio,
  onClose,
}: SummaryEvidencePanelProps) {
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    const previousFocus =
      typeof document !== 'undefined' ? (document.activeElement as HTMLElement | null) : null;
    closeButtonRef.current?.focus();
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== 'Tab') return;
      const panel = panelRef.current;
      if (!panel) return;
      const focusable = Array.from(
        panel.querySelectorAll<HTMLElement>('button:not([disabled]), [href], input, select, textarea'),
      ).filter((element) => element.getAttribute('aria-hidden') !== 'true');
      if (focusable.length === 0) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;
      if (event.shiftKey && (active === first || !panel.contains(active))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (active === last || !panel.contains(active))) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
      if (previousFocus && typeof previousFocus.focus === 'function') {
        previousFocus.focus();
      }
    };
  }, []);

  const segment = selection.segment;
  const startLabel = segment ? formatTranscriptTimestamp(segment.startSeconds) : null;
  const speaker = segment ? speakerLabel(segment) : null;
  const isCurrentSegment = segment !== null && audio.state.lineId === segment.id;
  const status: TranscriptAudioStatus = isCurrentSegment ? audio.state.status : 'idle';
  const expired = isCurrentSegment && status === 'expired';
  const statusLabel = startLabel ? evidenceStatusLabel(status, startLabel) : null;

  const startPlayback = useCallback(() => {
    if (!segment) return;
    if (isCurrentSegment && ['ready', 'paused', 'ended', 'blocked'].includes(status)) {
      void audio.resume();
      return;
    }
    void audio.playSegment(segment);
  }, [audio, isCurrentSegment, segment, status]);

  const pausePlayback = useCallback(() => {
    audio.pause();
  }, [audio]);

  const replayPlayback = useCallback(() => {
    if (!segment) return;
    void audio.replay();
  }, [audio, segment]);

  const canRenderAudio = segment !== null && startLabel !== null;

  return (
    <div
      className="fixed inset-0 z-30 flex items-end justify-center bg-neutral-900/40 p-space-4 desktop:pointer-events-none desktop:items-stretch desktop:justify-end desktop:bg-transparent desktop:p-space-5"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        ref={panelRef}
        id="summary-evidence"
        role="dialog"
        aria-modal="true"
        aria-labelledby="summary-evidence-title"
        className={`pointer-events-auto flex max-h-full w-full max-w-tablet flex-col gap-space-4 overflow-y-auto rounded-t-xl border-1 border-neutral-300 bg-surface p-space-5 text-text-primary shadow-3 desktop:w-1/4 desktop:max-w-none desktop:rounded-xl ${styles.evidencePanelEnter}`}
      >
        <header className="flex items-center justify-between gap-space-3">
          <h2
            id="summary-evidence-title"
            className="font-display text-heading-md text-primary-900"
          >
            {SUMMARY_EVIDENCE_TITLE}
          </h2>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            className="inline-flex min-h-touch-target items-center justify-center rounded-md px-space-3 py-space-1 font-body text-label text-primary-700 transition-colors hover:bg-primary-100"
          >
            {SUMMARY_EVIDENCE_CLOSE_LABEL}
          </button>
        </header>

        <div className="flex flex-col gap-space-2 rounded-md border-1 border-primary-300 bg-primary-100 p-space-4">
          {speaker && startLabel && (
            <p className="flex items-center gap-space-2 font-body text-caption text-primary-700">
              <span>{speaker}</span>
              <span aria-hidden="true">·</span>
              <span className="tabular-nums">{startLabel}</span>
            </p>
          )}
          <blockquote className="font-body text-body-md text-text-primary text-pretty">
            {selection.quote}
          </blockquote>
        </div>

        {canRenderAudio && expired && (
          <div
            role="alert"
            className="flex items-start gap-space-3 rounded-lg border-1 border-warning-500 bg-warning-100 p-space-4 text-warning-900"
          >
            <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
            <p className="font-body text-body-md">{RECORDING_AUDIO_EXPIRED_MESSAGE}</p>
          </div>
        )}

        {canRenderAudio && !expired && (
          <div className="flex flex-col gap-space-3">
            {statusLabel && (
              <p
                role="status"
                aria-live="polite"
                className="font-body text-body-md text-primary-900"
              >
                {statusLabel}
              </p>
            )}

            {status === 'error' ? (
              <div className="flex flex-col gap-space-2">
                <p role="alert" className="font-body text-body-md text-error-900">
                  {CHAT_AUDIO_ERROR}
                </p>
                <div>
                  <button
                    type="button"
                    onClick={startPlayback}
                    className={SECONDARY_BUTTON_CLASS}
                  >
                    <RetryIcon className="size-icon shrink-0" />
                    <span>{CHAT_RETRY_LABEL}</span>
                  </button>
                </div>
              </div>
            ) : status === 'playing' ? (
              <div className="flex flex-wrap items-center gap-space-2">
                <button
                  type="button"
                  onClick={pausePlayback}
                  aria-label={SUMMARY_EVIDENCE_PAUSE_LABEL}
                  className={PRIMARY_BUTTON_CLASS}
                >
                  <PauseIcon className="size-icon shrink-0" />
                  <span>{SUMMARY_EVIDENCE_PAUSE_LABEL}</span>
                </button>
                <button
                  type="button"
                  onClick={replayPlayback}
                  aria-label={`${SUMMARY_EVIDENCE_REPLAY_PREFIX} (${startLabel})`}
                  className={SECONDARY_BUTTON_CLASS}
                >
                  <ReplayIcon className="size-icon shrink-0" />
                  <span>{SUMMARY_EVIDENCE_REPLAY_PREFIX}</span>
                </button>
              </div>
            ) : status === 'ended' ? (
              <div>
                <button
                  type="button"
                  onClick={replayPlayback}
                  aria-label={`${SUMMARY_EVIDENCE_REPLAY_PREFIX} (${startLabel})`}
                  className={PRIMARY_BUTTON_CLASS}
                >
                  <ReplayIcon className="size-icon shrink-0" />
                  <span>{`${SUMMARY_EVIDENCE_REPLAY_PREFIX} (${startLabel})`}</span>
                </button>
              </div>
            ) : status === 'loading' ? null : (
              <div>
                <button
                  type="button"
                  onClick={startPlayback}
                  disabled={status === 'idle' && !segment}
                  className={PRIMARY_BUTTON_CLASS}
                >
                  <PlayIcon className="size-icon shrink-0" />
                  <span>{`${SUMMARY_EVIDENCE_PLAY_PREFIX} (${startLabel})`}</span>
                </button>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
