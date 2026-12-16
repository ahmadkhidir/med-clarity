'use client';

import Link from 'next/link';
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react';
import {
  ApiError,
  createApiClient,
  type MedClarityApi,
  type RecordingApi,
} from '@/lib/api/client';
import type {
  ClientRecording,
  Consultation,
  ConsultationAuth,
  RecordingRejectionReason,
  TranscriptSegment,
} from '@/lib/api/types';
import { loadConsultationFlow } from '@/lib/session/consultationFlow';
import { getOrCreateSessionKey } from '@/lib/session/sessionKey';
import { useOnlineStatus } from '@/components/consent/useOnlineStatus';
import {
  CHAT_DELETED_ACTION,
  CHAT_DELETED_MESSAGE,
  CHAT_DELETED_TITLE,
  CHAT_EMPTY_MESSAGE,
  CHAT_EMPTY_TITLE,
  CHAT_ERROR_MESSAGE,
  CHAT_ERROR_TITLE,
  CHAT_EXPIRED_MESSAGE,
  CHAT_EXPIRED_TITLE,
  CHAT_HISTORY_LABEL,
  CHAT_MISSING_LINK_MESSAGE,
  CHAT_NO_SPEECH_MESSAGE,
  CHAT_NO_SPEECH_TITLE,
  CHAT_OFFLINE_MESSAGE,
  CHAT_OFFLINE_TITLE,
  CHAT_PROCESSING_NOTE,
  CHAT_PROCESSING_STATUS,
  CHAT_PROCESSING_STEPS,
  CHAT_PROCESSING_TITLE,
  CHAT_REJECTED_RECORDING_MESSAGE,
  CHAT_REJECTED_RECORDING_TITLE,
  CHAT_RETAKE_LABEL,
  CHAT_RETRYING_TRANSCRIPTION_STATUS,
  CHAT_RETRY_REFUSED_MESSAGE,
  CHAT_RETRY_REFUSED_TITLE,
  CHAT_RETRY_LABEL,
  CHAT_RETRY_TRANSCRIPTION_LABEL,
  CHAT_SETTINGS_LABEL,
  CHAT_START_CONSULTATION_LABEL,
  CHAT_STEP_IN_PROGRESS_LABEL,
  CHAT_STEP_WAITING_LABEL,
  CHAT_TITLE,
  CHAT_TRANSCRIPT_UNAVAILABLE_MESSAGE,
  CHAT_TRANSCRIPT_UNAVAILABLE_TITLE,
  CHAT_UPLOAD_ANOTHER_LABEL,
} from '@/lib/transcript/transcriptCopy';
import { consultationCaption } from '@/lib/transcript/transcriptFormat';
import {
  chatFailureFromError,
  chatReducer,
  initialChatState,
  isAbortError,
  missingLinkFailure,
  offlineChatFailure,
  rejectionFromRecording,
  viewStateFor,
} from '@/lib/transcript/transcriptState';
import { ChatLoadingSkeleton } from './ChatLoadingSkeleton';
import {
  AlertCircleIcon,
  AlertTriangleIcon,
  RetryIcon,
  WifiOffIcon,
} from './ChatIcons';
import { ProcessingMotion } from './ProcessingMotion';
import { TranscriptView } from './TranscriptView';
import { useTranscriptAudio } from './useTranscriptAudio';
import styles from './ConsultationChat.module.css';

/**
 * Consultation Chat screen composition for FEAT-003 (screen 04-consultation-chat).
 *
 * Boots from the stored consultation flow (C-004 signed link) and reads C-006, C-013, and
 * C-015. While processing it polls and stops cleanly on unmount or offline; a provider failure
 * offers C-016 retry; no usable speech offers Record again / Upload another file on the same
 * consultation; the transcript view plays C-014 audio from each line's startSeconds with
 * pause, replay, and bounded cleanup. Transcript content is never written to browser storage.
 */

export const RECORD_ROUTE = '/consultations/new/record';
export const DEFAULT_POLL_INTERVAL_MS = 2000;

export type ConsultationChatApi = Pick<
  MedClarityApi,
  'getConsultation' | 'getTranscript' | 'retryTranscription'
> &
  Pick<RecordingApi, 'getRecordingStatus' | 'getRecordingAudio'>;

export interface ConsultationChatScreenProps {
  consultationId: string;
  /** Injectable typed API client for deterministic component tests. */
  api?: ConsultationChatApi;
  /** Injectable poll interval for deterministic tests. */
  pollIntervalMs?: number;
  /** Injectable audio factory for deterministic playback tests. */
  audioFactory?: (src: string) => HTMLAudioElement;
  createObjectUrl?: (blob: Blob) => string;
  revokeObjectUrl?: (url: string) => void;
}

const PRIMARY_BUTTON_CLASS =
  'inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md bg-primary-700 p-space-4 font-body text-label text-primary-100 transition-colors hover:bg-primary-900 disabled:cursor-not-allowed disabled:bg-surface-secondary disabled:text-text-secondary';
const SECONDARY_BUTTON_CLASS =
  'inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md border-1 border-neutral-500 bg-surface p-space-4 font-body text-label text-text-primary transition-colors hover:bg-primary-100 disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary';
const SECONDARY_LINK_CLASS =
  'inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md border-1 border-neutral-500 bg-surface p-space-4 font-body text-label text-text-primary transition-colors hover:bg-primary-100';

function ChatHeader({
  consultation,
  recording,
}: {
  consultation: Consultation | null;
  recording: ClientRecording | null;
}) {
  const caption = consultationCaption(
    consultation?.createdAt,
    recording?.durationSeconds ?? null,
  );
  return (
    <section aria-labelledby="consultation-title" className="flex flex-col gap-space-1">
      <h1
        id="consultation-title"
        className="font-display text-heading-lg text-primary-900"
      >
        {CHAT_TITLE}
      </h1>
      {caption && (
        <p className="font-body text-caption tabular-nums text-text-secondary">{caption}</p>
      )}
    </section>
  );
}

export function ConsultationChatScreen({
  consultationId,
  api: injectedApi,
  pollIntervalMs = DEFAULT_POLL_INTERVAL_MS,
  audioFactory,
  createObjectUrl,
  revokeObjectUrl,
}: ConsultationChatScreenProps) {
  const api = useMemo<ConsultationChatApi>(
    () => injectedApi ?? (createApiClient() as ConsultationChatApi),
    [injectedApi],
  );
  const [state, dispatch] = useReducer(chatReducer, initialChatState);
  const [auth, setAuth] = useState<ConsultationAuth | null>(null);
  const isOnline = useOnlineStatus();

  const mountedRef = useRef(true);
  const initialLoadRef = useRef<Promise<void> | null>(null);
  const loadSeqRef = useRef(0);
  const loadAbortRef = useRef<AbortController | null>(null);
  const actionAbortRef = useRef<AbortController | null>(null);
  const stateRef = useRef(state);
  stateRef.current = state;

  const fetchTranscriptAndDispatch = useCallback(
    async (
      consultation: Consultation,
      recording: ClientRecording | null,
      activeAuth: ConsultationAuth,
      signal: AbortSignal,
      isCurrent: () => boolean,
    ): Promise<void> => {
      try {
        const response = await api.getTranscript(consultationId, {
          auth: activeAuth,
          signal,
        });
        if (!isCurrent()) return;
        dispatch({
          type: 'load/ready',
          consultation,
          recording,
          segments: response.segments,
        });
      } catch (error) {
        if (!isCurrent() || isAbortError(error)) return;
        if (error instanceof ApiError) {
          if (error.kind === 'network') {
            dispatch({ type: 'load/failed', failure: offlineChatFailure() });
            return;
          }
          if (error.status === 410) {
            dispatch({ type: 'load/expired' });
            return;
          }
          if (error.status === 409) {
            if (consultation.status === 'processing') {
              dispatch({ type: 'load/processing', consultation, recording });
              return;
            }
            if (!error.retryable) {
              dispatch({
                type: 'load/noSpeech',
                consultation,
                recording,
                reason: rejectionFromRecording(recording) ?? 'no_speech',
              });
              return;
            }
            dispatch({ type: 'load/transcriptUnavailable', consultation, recording });
            return;
          }
          dispatch({ type: 'load/failed', failure: chatFailureFromError(error) });
          return;
        }
        dispatch({ type: 'load/failed', failure: chatFailureFromError(error) });
      }
    },
    [api, consultationId],
  );

  const resolveConsultation = useCallback(
    async (
      consultation: Consultation,
      recording: ClientRecording | null,
      activeAuth: ConsultationAuth,
      signal: AbortSignal,
      isCurrent: () => boolean,
    ): Promise<void> => {
      if (consultation.status === 'deleted') {
        if (isCurrent()) dispatch({ type: 'load/deleted', consultation });
        return;
      }
      const rejection = rejectionFromRecording(recording);
      if (recording && recording.status === 'rejected') {
        if (isCurrent()) {
          dispatch({
            type: 'load/noSpeech',
            consultation,
            recording,
            reason: rejection ?? 'no_speech',
          });
        }
        return;
      }
      if (consultation.status === 'processing') {
        if (isCurrent()) {
          dispatch({ type: 'load/processing', consultation, recording });
        }
        return;
      }
      if (
        consultation.status === 'ready' ||
        consultation.status === 'failed' ||
        recording?.status === 'transcribed'
      ) {
        await fetchTranscriptAndDispatch(
          consultation,
          recording,
          activeAuth,
          signal,
          isCurrent,
        );
        return;
      }
      if (isCurrent()) dispatch({ type: 'load/empty', consultation, recording });
    },
    [fetchTranscriptAndDispatch],
  );

  const loadConsultation = useCallback(async (): Promise<void> => {
    const seq = loadSeqRef.current + 1;
    loadSeqRef.current = seq;
    loadAbortRef.current?.abort();
    const controller = new AbortController();
    loadAbortRef.current = controller;
    dispatch({ type: 'load/start' });

    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      dispatch({ type: 'connectivity/lost', failure: offlineChatFailure() });
      return;
    }

    const flow = loadConsultationFlow();
    if (!flow || flow.consultationId !== consultationId) {
      setAuth(null);
      dispatch({
        type: 'load/failed',
        failure: missingLinkFailure(CHAT_MISSING_LINK_MESSAGE),
      });
      return;
    }

    const sessionKey = getOrCreateSessionKey();
    const activeAuth: ConsultationAuth = {
      accessToken: flow.accessToken,
      sessionKey,
    };
    setAuth(activeAuth);
    const isCurrent = () => mountedRef.current && seq === loadSeqRef.current;

    try {
      const [consultation, status] = await Promise.all([
        api.getConsultation(consultationId, {
          auth: activeAuth,
          signal: controller.signal,
        }),
        api.getRecordingStatus(consultationId, {
          auth: activeAuth,
          signal: controller.signal,
        }),
      ]);
      if (!isCurrent()) return;
      await resolveConsultation(
        consultation,
        status.recording,
        activeAuth,
        controller.signal,
        isCurrent,
      );
    } catch (error) {
      if (!isCurrent() || isAbortError(error)) return;
      const failure = chatFailureFromError(error);
      if (failure.kind === 'expired') {
        dispatch({ type: 'load/expired' });
        return;
      }
      dispatch({ type: 'load/failed', failure });
    }
  }, [api, consultationId, resolveConsultation]);

  useEffect(() => {
    mountedRef.current = true;
    if (!initialLoadRef.current) {
      const promise = loadConsultation().finally(() => {
        if (initialLoadRef.current === promise) initialLoadRef.current = null;
      });
      initialLoadRef.current = promise;
    }
    return () => {
      mountedRef.current = false;
      // Defer abort so React StrictMode's immediate development remount reuses the same
      // in-flight boot request instead of issuing a duplicate request; a real unmount still
      // aborts in-flight loads and actions.
      window.setTimeout(() => {
        if (mountedRef.current) return;
        loadSeqRef.current += 1;
        loadAbortRef.current?.abort();
        actionAbortRef.current?.abort();
      }, 0);
    };
  }, [loadConsultation]);

  const previousOnlineRef = useRef(isOnline);
  useEffect(() => {
    const wasOnline = previousOnlineRef.current;
    previousOnlineRef.current = isOnline;
    if (!isOnline) {
      dispatch({ type: 'connectivity/lost', failure: offlineChatFailure() });
      return;
    }
    if (!wasOnline) {
      void loadConsultation();
    }
  }, [isOnline, loadConsultation]);

  // Poll while transcription is processing; cleanup aborts the in-flight request and interval
  // so polling stops cleanly on unmount, view change, or offline transitions.
  useEffect(() => {
    if (state.phase !== 'processing' || !isOnline || !auth) return;
    let cancelled = false;
    const controller = new AbortController();
    let timer: number | null = null;

    const schedule = () => {
      if (!cancelled) {
        timer = window.setTimeout(() => {
          void tick();
        }, pollIntervalMs);
      }
    };

    const tick = async (): Promise<void> => {
      if (cancelled) return;
      try {
        const consultation = await api.getConsultation(consultationId, {
          auth,
          signal: controller.signal,
        });
        if (cancelled) return;
        if (consultation.status === 'deleted') {
          dispatch({ type: 'load/deleted', consultation });
          return;
        }
        const status = await api.getRecordingStatus(consultationId, {
          auth,
          signal: controller.signal,
        });
        if (cancelled) return;
        const recording = status.recording;
        const rejection = rejectionFromRecording(recording);
        if (recording && recording.status === 'rejected') {
          dispatch({
            type: 'load/noSpeech',
            consultation,
            recording,
            reason: rejection ?? 'no_speech',
          });
          return;
        }

        if (consultation.status === 'processing') {
          try {
            const response = await api.getTranscript(consultationId, {
              auth,
              signal: controller.signal,
            });
            if (cancelled) return;
            dispatch({
              type: 'load/ready',
              consultation,
              recording,
              segments: response.segments,
            });
          } catch (error) {
            if (cancelled || isAbortError(error)) return;
            if (error instanceof ApiError) {
              if (error.kind === 'network') {
                dispatch({ type: 'load/failed', failure: offlineChatFailure() });
                return;
              }
              if (error.status === 410) {
                dispatch({ type: 'load/expired' });
                return;
              }
              if (error.status === 409) {
                schedule();
                return;
              }
              dispatch({ type: 'load/failed', failure: chatFailureFromError(error) });
              return;
            }
            dispatch({ type: 'load/failed', failure: chatFailureFromError(error) });
          }
          return;
        }

        if (
          consultation.status === 'ready' ||
          consultation.status === 'failed' ||
          recording?.status === 'transcribed'
        ) {
          await fetchTranscriptAndDispatch(
            consultation,
            recording,
            auth,
            controller.signal,
            () => mountedRef.current && !cancelled,
          );
          return;
        }

        if (consultation.status === 'recording' || consultation.status === 'consent_pending') {
          dispatch({ type: 'load/empty', consultation, recording });
          return;
        }
        schedule();
      } catch (error) {
        if (cancelled || isAbortError(error)) return;
        const failure = chatFailureFromError(error);
        if (failure.kind === 'expired') {
          dispatch({ type: 'load/expired' });
          return;
        }
        dispatch({ type: 'load/failed', failure });
      }
    };

    schedule();
    return () => {
      cancelled = true;
      if (timer !== null) window.clearTimeout(timer);
      controller.abort();
    };
  }, [api, auth, consultationId, fetchTranscriptAndDispatch, isOnline, pollIntervalMs, state.phase]);

  const handleRetryTranscription = useCallback(async (): Promise<void> => {
    if (!auth || stateRef.current.retrying) return;
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      dispatch({ type: 'retry/failed', message: CHAT_OFFLINE_MESSAGE });
      return;
    }
    actionAbortRef.current?.abort();
    const controller = new AbortController();
    actionAbortRef.current = controller;
    dispatch({ type: 'retry/start' });
    try {
      const consultation = await api.retryTranscription(consultationId, auth, {
        signal: controller.signal,
      });
      if (!mountedRef.current) return;
      dispatch({ type: 'retry/accepted', consultation });
    } catch (error) {
      if (!mountedRef.current || isAbortError(error)) return;
      if (error instanceof ApiError) {
        if (error.kind === 'network') {
          dispatch({ type: 'load/failed', failure: offlineChatFailure() });
          return;
        }
        if (error.status === 410) {
          dispatch({ type: 'load/expired' });
          return;
        }
        if (error.status === 409) {
          try {
            const [consultation, status] = await Promise.all([
              api.getConsultation(consultationId, {
                auth,
                signal: controller.signal,
              }),
              api.getRecordingStatus(consultationId, {
                auth,
                signal: controller.signal,
              }),
            ]);
            if (!mountedRef.current) return;
            const recording = status.recording;
            if (consultation.status === 'deleted') {
              dispatch({ type: 'load/deleted', consultation });
              return;
            }
            if (consultation.status === 'ready') {
              await fetchTranscriptAndDispatch(
                consultation,
                recording,
                auth,
                controller.signal,
                () => mountedRef.current,
              );
              return;
            }
            dispatch({
              type: 'retry/refused',
              consultation,
              recording,
              reason: rejectionFromRecording(recording),
            });
          } catch (refreshError) {
            if (!mountedRef.current || isAbortError(refreshError)) return;
            const failure = chatFailureFromError(refreshError);
            if (failure.kind === 'expired') {
              dispatch({ type: 'load/expired' });
              return;
            }
            if (failure.kind === 'offline') {
              dispatch({ type: 'load/failed', failure });
              return;
            }
            dispatch({ type: 'retry/failed', message: CHAT_ERROR_MESSAGE });
          }
          return;
        }
        dispatch({ type: 'retry/failed', message: CHAT_ERROR_MESSAGE });
        return;
      }
      dispatch({ type: 'retry/failed', message: CHAT_ERROR_MESSAGE });
    }
  }, [api, auth, consultationId, fetchTranscriptAndDispatch]);

  const viewState = viewStateFor(state, isOnline);
  const transcriptAudio = useTranscriptAudio({
    api,
    consultationId,
    auth,
    enabled: viewState === 'transcript' && isOnline,
    audioFactory,
    createObjectUrl,
    revokeObjectUrl,
  });

  const replacementActions = (
    <div className="grid grid-cols-1 gap-space-3 phablet:grid-cols-2">
      <Link href={RECORD_ROUTE} className={SECONDARY_LINK_CLASS}>
        {CHAT_RETAKE_LABEL}
      </Link>
      <Link href={RECORD_ROUTE} className={SECONDARY_LINK_CLASS}>
        {CHAT_UPLOAD_ANOTHER_LABEL}
      </Link>
    </div>
  );

  if (viewState === 'loading') {
    return (
      <main
        id="main-content"
        data-chat-state="loading"
        aria-busy="true"
        className="mx-auto flex w-full max-w-tablet flex-1 flex-col gap-space-5 px-screen-margin py-space-5"
      >
        <ChatLoadingSkeleton />
      </main>
    );
  }

  return (
    <main
      id="main-content"
      data-chat-state={viewState}
      data-retrying={state.retrying ? 'true' : 'false'}
      aria-busy={viewState === 'processing' || state.retrying}
      className="mx-auto flex w-full max-w-tablet flex-1 flex-col gap-space-5 px-screen-margin py-space-5"
    >
      <ChatHeader consultation={state.consultation} recording={state.recording} />

      {viewState === 'offline' && (
        <section
          role="alert"
          aria-labelledby="chat-offline-title"
          className="flex flex-col gap-space-4 rounded-lg border-1 border-warning-500 bg-warning-100 p-space-5 text-warning-900 shadow-1"
        >
          <div className="flex items-start gap-space-3">
            <WifiOffIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
            <div className="flex flex-col gap-space-2">
              <h2 id="chat-offline-title" className="font-display text-heading-md text-warning-900">
                {CHAT_OFFLINE_TITLE}
              </h2>
              <p className="font-body text-body-md">{CHAT_OFFLINE_MESSAGE}</p>
            </div>
          </div>
          <div>
            <button
              type="button"
              onClick={() => void loadConsultation()}
              disabled={!isOnline}
              className={SECONDARY_BUTTON_CLASS}
            >
              <RetryIcon className="size-icon shrink-0" />
              <span>{CHAT_RETRY_LABEL}</span>
            </button>
          </div>
        </section>
      )}

      {viewState === 'error' && (
        <section
          role="alert"
          aria-labelledby="chat-error-title"
          className="flex flex-col gap-space-4 rounded-lg border-1 border-error-500 bg-error-100 p-space-5 text-error-900 shadow-1"
        >
          <div className="flex items-start gap-space-3">
            <AlertCircleIcon className="mt-space-1 size-icon shrink-0 text-error-700" />
            <div className="flex flex-col gap-space-2">
              <h2 id="chat-error-title" className="font-display text-heading-md text-error-900">
                {CHAT_ERROR_TITLE}
              </h2>
              <p className="font-body text-body-md">
                {state.failure?.message ?? CHAT_ERROR_MESSAGE}
              </p>
            </div>
          </div>
          <div className="flex flex-col gap-space-3 phablet:flex-row">
            <button
              type="button"
              onClick={() => void loadConsultation()}
              className={PRIMARY_BUTTON_CLASS}
            >
              <RetryIcon className="size-icon shrink-0" />
              <span>{CHAT_RETRY_LABEL}</span>
            </button>
            <Link href="/settings" className={SECONDARY_LINK_CLASS}>
              {CHAT_SETTINGS_LABEL}
            </Link>
          </div>
        </section>
      )}

      {viewState === 'processing' && (
        <section
          aria-labelledby="processing-title"
          className="flex flex-col gap-space-5 rounded-xl border-1 border-neutral-300 bg-surface p-space-5 shadow-1"
        >
          <div className="flex flex-col items-center gap-space-3 text-center">
            <ProcessingMotion className={`${styles.motionFrame} mx-auto`} />
            <div className="flex flex-col gap-space-2">
              <h2 id="processing-title" className="font-display text-heading-md text-primary-900">
                {CHAT_PROCESSING_TITLE}
              </h2>
              <p className="text-pretty font-body text-body-md text-text-secondary">
                {CHAT_PROCESSING_NOTE}
              </p>
            </div>
            <p
              role="status"
              aria-live="polite"
              className="font-body text-label text-primary-700"
            >
              {CHAT_PROCESSING_STATUS}
            </p>
          </div>

          <ol aria-label="Processing steps" className="flex w-full flex-col gap-space-3">
            {CHAT_PROCESSING_STEPS.map((step, index) => {
              const active = index === 0;
              return (
                <li
                  key={step.id}
                  aria-current={active ? 'step' : undefined}
                  className="flex items-start gap-space-3"
                >
                  <span
                    aria-hidden="true"
                    className={`mt-space-2 size-space-3 shrink-0 rounded-full ${
                      active
                        ? `bg-primary-700 ${styles.processingPulse}`
                        : 'border-1 border-neutral-500 bg-surface'
                    }`}
                  />
                  <div className="flex flex-col gap-space-1">
                    <p className="font-body text-label text-primary-900">
                      {step.label}{' '}
                      <span className="font-body text-caption text-text-secondary">
                        — {active ? CHAT_STEP_IN_PROGRESS_LABEL : CHAT_STEP_WAITING_LABEL}
                      </span>
                    </p>
                    <p className="font-body text-caption text-text-secondary">
                      {step.description}
                    </p>
                  </div>
                </li>
              );
            })}
          </ol>
        </section>
      )}

      {viewState === 'transcript' && (
        <TranscriptView segments={state.segments} audio={transcriptAudio} />
      )}

      {viewState === 'transcript_unavailable' && (
        <section
          aria-labelledby="transcript-unavailable-title"
          className="flex flex-col gap-space-4 rounded-lg border-1 border-warning-300 bg-warning-100 p-space-5 text-warning-900 shadow-1"
        >
          <div className="flex items-start gap-space-3">
            <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
            <div className="flex flex-col gap-space-2">
              <h2
                id="transcript-unavailable-title"
                className="font-display text-heading-md text-warning-900"
              >
                {CHAT_TRANSCRIPT_UNAVAILABLE_TITLE}
              </h2>
              <p className="font-body text-body-md">
                {CHAT_TRANSCRIPT_UNAVAILABLE_MESSAGE}
              </p>
            </div>
          </div>
          {state.retryFailure && (
            <p role="alert" className="font-body text-body-md text-error-900">
              {state.retryFailure}
            </p>
          )}
          <div>
            <button
              type="button"
              onClick={() => void handleRetryTranscription()}
              disabled={state.retrying || !isOnline}
              className={PRIMARY_BUTTON_CLASS}
            >
              <RetryIcon className="size-icon shrink-0" />
              <span>
                {state.retrying
                  ? CHAT_RETRYING_TRANSCRIPTION_STATUS
                  : CHAT_RETRY_TRANSCRIPTION_LABEL}
              </span>
            </button>
          </div>
          {state.retrying && (
            <p role="status" aria-live="polite" className="font-body text-caption">
              {CHAT_RETRYING_TRANSCRIPTION_STATUS}
            </p>
          )}
        </section>
      )}

      {viewState === 'no_usable_speech' && (
        <section
          aria-labelledby="no-speech-title"
          className="flex flex-col gap-space-4 rounded-lg border-1 border-warning-300 bg-warning-100 p-space-5 text-warning-900 shadow-1"
        >
          <div className="flex items-start gap-space-3">
            <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
            <div className="flex flex-col gap-space-2">
              <h2 id="no-speech-title" className="font-display text-heading-md text-warning-900">
                {state.rejectionReason === 'no_speech' || state.rejectionReason === null
                  ? CHAT_NO_SPEECH_TITLE
                  : CHAT_REJECTED_RECORDING_TITLE}
              </h2>
              <p className="font-body text-body-md">
                {state.rejectionReason === 'no_speech' || state.rejectionReason === null
                  ? CHAT_NO_SPEECH_MESSAGE
                  : CHAT_REJECTED_RECORDING_MESSAGE}
              </p>
            </div>
          </div>
          {replacementActions}
        </section>
      )}

      {viewState === 'retry_refused' && (
        <section
          aria-labelledby="retry-refused-title"
          className="flex flex-col gap-space-4 rounded-lg border-1 border-warning-300 bg-warning-100 p-space-5 text-warning-900 shadow-1"
        >
          <div className="flex items-start gap-space-3">
            <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
            <div className="flex flex-col gap-space-2">
              <h2 id="retry-refused-title" className="font-display text-heading-md text-warning-900">
                {CHAT_RETRY_REFUSED_TITLE}
              </h2>
              <p className="font-body text-body-md">{CHAT_RETRY_REFUSED_MESSAGE}</p>
            </div>
          </div>
          {replacementActions}
        </section>
      )}

      {viewState === 'empty' && (
        <section
          aria-labelledby="chat-empty-title"
          className="flex flex-col gap-space-4 rounded-lg border-1 border-neutral-300 bg-surface p-space-5 shadow-1"
        >
          <div className="flex flex-col gap-space-2">
            <h2 id="chat-empty-title" className="font-display text-heading-md text-primary-900">
              {CHAT_EMPTY_TITLE}
            </h2>
            <p className="font-body text-body-md text-text-secondary">{CHAT_EMPTY_MESSAGE}</p>
          </div>
          <div className="grid grid-cols-1 gap-space-3 phablet:grid-cols-2">
            <Link href="/" className={PRIMARY_BUTTON_CLASS}>
              {CHAT_START_CONSULTATION_LABEL}
            </Link>
            <Link href="/consultations" className={SECONDARY_LINK_CLASS}>
              {CHAT_HISTORY_LABEL}
            </Link>
          </div>
        </section>
      )}

      {viewState === 'expired' && (
        <section
          aria-labelledby="chat-expired-title"
          className="flex flex-col gap-space-4 rounded-lg border-1 border-warning-300 bg-warning-100 p-space-5 text-warning-900 shadow-1"
        >
          <div className="flex items-start gap-space-3">
            <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
            <div className="flex flex-col gap-space-2">
              <h2 id="chat-expired-title" className="font-display text-heading-md text-warning-900">
                {CHAT_EXPIRED_TITLE}
              </h2>
              <p className="font-body text-body-md">{CHAT_EXPIRED_MESSAGE}</p>
            </div>
          </div>
          <div>
            <Link href="/" className={PRIMARY_BUTTON_CLASS}>
              {CHAT_START_CONSULTATION_LABEL}
            </Link>
          </div>
        </section>
      )}

      {viewState === 'deleted' && (
        <section
          aria-labelledby="chat-deleted-title"
          className="flex flex-col gap-space-4 rounded-lg border-1 border-neutral-300 bg-surface p-space-5 shadow-1"
        >
          <div className="flex flex-col gap-space-2">
            <h2 id="chat-deleted-title" className="font-display text-heading-md text-primary-900">
              {CHAT_DELETED_TITLE}
            </h2>
            <p className="font-body text-body-md text-text-secondary">{CHAT_DELETED_MESSAGE}</p>
          </div>
          <div>
            <Link href="/consultations" className={SECONDARY_LINK_CLASS}>
              {CHAT_DELETED_ACTION}
            </Link>
          </div>
        </section>
      )}
    </main>
  );
}
