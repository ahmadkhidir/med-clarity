'use client';

import { useCallback, useEffect, useRef } from 'react';
import { RECORDING_AUDIO_EXPIRED_MESSAGE } from '@/lib/api/client';
import type {
  ExplanationCitation,
  ExplanationLanguage,
  TranscriptSegment,
} from '@/lib/api/types';
import {
  EXPLANATION_EVIDENCE_CLOSE_LABEL,
  EXPLANATION_EVIDENCE_ENDED,
  EXPLANATION_EVIDENCE_LOADING,
  EXPLANATION_EVIDENCE_PAUSE_LABEL,
  EXPLANATION_EVIDENCE_PAUSED,
  EXPLANATION_EVIDENCE_PLAYING,
  EXPLANATION_EVIDENCE_PLAY_PREFIX,
  EXPLANATION_EVIDENCE_READY_LABEL,
  EXPLANATION_EVIDENCE_REPLAY_PREFIX,
  EXPLANATION_GENERAL_MEDICINE_LABEL,
  EXPLANATION_REFERENCE_EVIDENCE_TITLE,
  EXPLANATION_REFERENCE_FIELD_LABELS,
  EXPLANATION_TRANSCRIPT_EVIDENCE_TITLE,
} from '@/lib/explanation/explanationCopy';
import { isReferenceCitation } from '@/lib/explanation/explanationView';
import { EXPLANATION_TRANSLATION_LABELS } from '@/lib/explanation/translationCopy';
import { htmlLang } from '@/lib/follow_up/followUpView';
import { formatTranscriptTimestamp, speakerLabel } from '@/lib/transcript/transcriptFormat';
import { CHAT_AUDIO_ERROR, CHAT_RETRY_LABEL } from '@/lib/transcript/transcriptCopy';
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
 * Evidence sheet (Mobile, Phablet, Tablet) and side panel (Desktop) for an explanation
 * citation (FEAT-005, screen 04-consultation-chat, C-014, C-018). Transcript citations show
 * the quote, timestamp, and segment playback from the cited start; medicine-reference
 * citations show the field quote labelled general medicine information with no timestamp,
 * play control, or audio-expired copy.
 */

export interface ExplanationCitationSelection {
  statementId: string;
  citation: ExplanationCitation;
  segment: TranscriptSegment | null;
}

export interface ExplanationEvidencePanelProps {
  selection: ExplanationCitationSelection;
  audio: TranscriptAudioController;
  onClose: () => void;
  /** Language of the displayed explanation; labels the quote translation (FEAT-007). */
  language?: ExplanationLanguage;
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
      return EXPLANATION_EVIDENCE_LOADING;
    case 'ready':
      return EXPLANATION_EVIDENCE_READY_LABEL;
    case 'playing':
      return `${EXPLANATION_EVIDENCE_PLAYING} ${startLabel}`;
    case 'paused':
      return `${EXPLANATION_EVIDENCE_PAUSED} ${startLabel}`;
    case 'ended':
      return `${EXPLANATION_EVIDENCE_ENDED} ${startLabel}`;
    default:
      return null;
  }
}

export function ExplanationEvidencePanel({
  selection,
  audio,
  onClose,
  language = 'en-NG',
}: ExplanationEvidencePanelProps) {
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

  const { citation, segment } = selection;
  const isReference = isReferenceCitation(citation);
  const startSeconds = isReference
    ? null
    : (citation.quoteStartSeconds ?? segment?.startSeconds ?? null);
  const startLabel = startSeconds !== null ? formatTranscriptTimestamp(startSeconds) : null;
  const speaker = !isReference && segment ? speakerLabel(segment) : null;
  const isCurrentSegment = !isReference && segment !== null && audio.state.lineId === segment.id;
  const status: TranscriptAudioStatus = isCurrentSegment ? audio.state.status : 'idle';
  const expired = isCurrentSegment && status === 'expired';
  const statusLabel = !isReference && startLabel ? evidenceStatusLabel(status, startLabel) : null;

  const startPlayback = useCallback(() => {
    if (isReference || !segment) return;
    if (isCurrentSegment && ['ready', 'paused', 'ended', 'blocked'].includes(status)) {
      void audio.resume();
      return;
    }
    void audio.playSegment(segment);
  }, [audio, isCurrentSegment, isReference, segment, status]);

  const pausePlayback = useCallback(() => {
    audio.pause();
  }, [audio]);

  const replayPlayback = useCallback(() => {
    if (isReference || !segment) return;
    void audio.replay();
  }, [audio, isReference, segment]);

  const canRenderAudio = !isReference && segment !== null && startLabel !== null;
  const title = isReference
    ? EXPLANATION_REFERENCE_EVIDENCE_TITLE
    : EXPLANATION_TRANSCRIPT_EVIDENCE_TITLE;

  return (
    <div
      className="fixed inset-0 z-30 flex items-end justify-center bg-neutral-900/40 p-space-4 desktop:pointer-events-none desktop:items-stretch desktop:justify-end desktop:bg-transparent desktop:p-space-5"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        ref={panelRef}
        id="explanation-evidence"
        role="dialog"
        aria-modal="true"
        aria-labelledby="explanation-evidence-title"
        className={`pointer-events-auto flex max-h-full w-full max-w-tablet flex-col gap-space-4 overflow-y-auto rounded-t-xl border-1 border-neutral-300 bg-surface p-space-5 text-text-primary shadow-3 desktop:w-1/4 desktop:max-w-none desktop:rounded-xl ${styles.evidencePanelEnter}`}
      >
        <header className="flex items-center justify-between gap-space-3">
          <h2
            id="explanation-evidence-title"
            className="font-display text-heading-md text-primary-900"
          >
            {title}
          </h2>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            className="inline-flex min-h-touch-target items-center justify-center rounded-md px-space-3 py-space-1 font-body text-label text-primary-700 transition-colors hover:bg-primary-100"
          >
            {EXPLANATION_EVIDENCE_CLOSE_LABEL}
          </button>
        </header>

        <div className="flex flex-col gap-space-2 rounded-md border-1 border-primary-300 bg-primary-100 p-space-4">
          {isReference ? (
            <p className="flex flex-wrap items-center gap-space-1 font-body text-caption text-primary-700">
              <span>{EXPLANATION_GENERAL_MEDICINE_LABEL}</span>
              {citation.referenceField && (
                <>
                  <span aria-hidden="true">·</span>
                  <span>{EXPLANATION_REFERENCE_FIELD_LABELS[citation.referenceField]}</span>
                </>
              )}
            </p>
          ) : (
            (speaker || startLabel) && (
              <p className="flex items-center gap-space-2 font-body text-caption text-primary-700">
                {speaker && <span>{speaker}</span>}
                {speaker && startLabel && <span aria-hidden="true">·</span>}
                {startLabel && <span className="tabular-nums">{startLabel}</span>}
              </p>
            )
          )}
          <blockquote
            lang={citation.quoteLanguage ?? undefined}
            className="font-body text-body-md text-text-primary text-pretty"
          >
            {citation.quote}
          </blockquote>
          {citation.quoteTranslation && (
            <div className="flex flex-col gap-space-1 border-t-1 border-primary-300 pt-space-3">
              <p className="font-body text-caption text-primary-700">
                {EXPLANATION_TRANSLATION_LABELS[language]}
              </p>
              <p
                lang={htmlLang(language)}
                className="font-body text-body-md text-text-primary text-pretty"
              >
                {citation.quoteTranslation}
              </p>
            </div>
          )}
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
                  aria-label={EXPLANATION_EVIDENCE_PAUSE_LABEL}
                  className={PRIMARY_BUTTON_CLASS}
                >
                  <PauseIcon className="size-icon shrink-0" />
                  <span>{EXPLANATION_EVIDENCE_PAUSE_LABEL}</span>
                </button>
                <button
                  type="button"
                  onClick={replayPlayback}
                  aria-label={`${EXPLANATION_EVIDENCE_REPLAY_PREFIX} (${startLabel})`}
                  className={SECONDARY_BUTTON_CLASS}
                >
                  <ReplayIcon className="size-icon shrink-0" />
                  <span>{EXPLANATION_EVIDENCE_REPLAY_PREFIX}</span>
                </button>
              </div>
            ) : status === 'ended' ? (
              <div>
                <button
                  type="button"
                  onClick={replayPlayback}
                  aria-label={`${EXPLANATION_EVIDENCE_REPLAY_PREFIX} (${startLabel})`}
                  className={PRIMARY_BUTTON_CLASS}
                >
                  <ReplayIcon className="size-icon shrink-0" />
                  <span>{`${EXPLANATION_EVIDENCE_REPLAY_PREFIX} (${startLabel})`}</span>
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
                  <span>{`${EXPLANATION_EVIDENCE_PLAY_PREFIX} (${startLabel})`}</span>
                </button>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
