'use client';

import Link from 'next/link';
import {
  useCallback,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
} from 'react';
import {
  ApiError,
  createApiClient,
  type ConversationApi,
  type MedicineChecksApi,
  type MedClarityApi,
  type RecordingApi,
  type SummaryApi,
} from '@/lib/api/client';
import type {
  ClientRecording,
  Consultation,
  ConsultationAuth,
  ExplanationLanguage,
  GetExplanationResponse,
  RecordingRejectionReason,
  TranscriptSegment,
} from '@/lib/api/types';
import {
  clearConsultationContext,
  loadConsultationFlow,
  saveConsultationContext,
} from '@/lib/session/consultationFlow';
import { useOptionalPreferences } from '@/components/preferences/PreferencesProvider';
import { getOrCreateSessionKey } from '@/lib/session/sessionKey';
import { useOnlineStatus } from '@/components/consent/useOnlineStatus';
import {
  CHAT_DELETED_ACTION,
  CHAT_DELETED_MESSAGE,
  CHAT_DELETED_TITLE,
  CHAT_DELETE_ERROR_MESSAGE,
  CHAT_DELETE_LABEL,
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
  CHAT_TITLE,
  CHAT_TRANSCRIPT_UNAVAILABLE_MESSAGE,
  CHAT_TRANSCRIPT_UNAVAILABLE_TITLE,
  CHAT_UPLOAD_ANOTHER_LABEL,
} from '@/lib/transcript/transcriptCopy';
import { consultationCaption } from '@/lib/transcript/transcriptFormat';
import {
  chatFailureFromError,
  isAbortError,
  missingLinkFailure,
  offlineChatFailure,
  rejectionFromRecording,
} from '@/lib/transcript/transcriptState';
import {
  consultationChatReducer,
  consultationViewStateFor,
  hasTranscriptTabs,
  initialConsultationChatState,
} from '@/lib/summary/consultationChatState';
import {
  SUMMARY_NO_INSTRUCTIONS_MESSAGE,
  SUMMARY_PENDING_NOTE,
  SUMMARY_PENDING_STATUS,
  SUMMARY_PENDING_TITLE,
  SUMMARY_RETRY_FAILED_MESSAGE,
} from '@/lib/summary/summaryCopy';
import {
  EXPLANATION_PENDING_STATUS,
  EXPLANATION_RETRY_FAILED_MESSAGE,
} from '@/lib/explanation/explanationCopy';
import {
  explanationConflictState,
  explanationReducer,
  initialExplanationState,
} from '@/lib/explanation/explanationState';
import {
  AUDIO_UNAVAILABLE_ENGLISH_OFFER,
  TRANSLATION_DISMISS_LABEL,
  TRANSLATION_FAILED_TITLE,
  TRANSLATION_RETRY_LABEL,
  audioUnavailableMessage,
  translationFailedMessage,
  translatingStatus,
} from '@/lib/explanation/translationCopy';
import {
  canApplyExplanationLanguage,
  hasExplanationAudioVoice,
  initialTranslationState,
  translationReducer,
} from '@/lib/explanation/translationState';
import {
  FOLLOW_UP_LOAD_ERROR,
  FOLLOW_UP_OFFLINE_ERROR,
  FOLLOW_UP_VALIDATION_ERROR,
} from '@/lib/follow_up/followUpCopy';
import {
  blockReasonForStatus,
  canRetryPending,
  createFollowUpRequestToken,
  failureForProviderError,
  failureForRateLimit,
  followUpReducer,
  initialFollowUpState,
  rateLimitWaitCopy,
  validateQuestionDraft,
  type PendingQuestion,
} from '@/lib/follow_up/followUpState';
import {
  clearDismissedEmergencyId,
  loadDismissedEmergencyId,
  saveDismissedEmergencyId,
} from '@/lib/follow_up/followUpStorage';
import { latestEmergencyMessage } from '@/lib/follow_up/followUpView';
import { ChatLoadingSkeleton } from './ChatLoadingSkeleton';
import {
  AlertCircleIcon,
  AlertTriangleIcon,
  RetryIcon,
  TrashIcon,
  WifiOffIcon,
} from './ChatIcons';
import { DeleteConsultationDialog } from './DeleteConsultationDialog';
import { ExplanationEvidencePanel, type ExplanationCitationSelection } from './ExplanationEvidencePanel';
import { ExplanationFailedNotice, ExplanationPendingNotice } from './ExplanationStatusNotice';
import { ExplanationView } from './ExplanationView';
import { LanguagePicker, LanguagePickerTrigger } from './LanguagePicker';
import { FollowUpComposer } from './FollowUpComposer';
import { FollowUpSection } from './FollowUpSection';
import { MessageEvidencePanel, type MessageCitationSelection } from './MessageEvidencePanel';
import { PrescriptionPhoto, PrescriptionPhotoTrigger } from './PrescriptionPhoto';
import { visitMedicineCandidates } from '@/lib/medicine_check/medicineCheckState';
import { ProcessingPanel } from './ProcessingPanel';
import styles from './ConsultationChat.module.css';
import { SummaryEvidencePanel } from './SummaryEvidencePanel';
import { TranscriptView } from './TranscriptView';
import {
  ExtractionFailedView,
  NoInstructionsNotice,
  VisitSummaryView,
  type SummarySourceSelection,
} from './VisitSummaryView';
import { useTranscriptAudio } from './useTranscriptAudio';
import { ExplanationAudioPlayer } from './ExplanationAudioPlayer';
import { useExplanationAudio } from './useExplanationAudio';
import {
  buildExplanationSentences,
  sentenceWeights,
} from '@/lib/explanation/explanationAudio';

/**
 * Consultation Chat screen composition for FEAT-003-FEAT-008 and FEAT-010 (screen
 * 04-consultation-chat).
 *
 * Boots from the stored consultation flow (C-004 signed link) and reads C-006, C-013, C-015,
 * C-017, C-018, C-020, and C-021. Language switching loads other versions through C-019 (FEAT-007)
 * and stops explanation audio (FEAT-008); the audio player reads the ready explanation through
 * C-021 with play, pause, replay, and ordered part queueing. While transcription, summary extraction, or explanation generation
 * is processing it polls and stops cleanly on unmount or offline; a provider failure offers
 * C-016, C-028, or C-020 retry. The prescription photo dialog (FEAT-010, C-024-C-027) opens
 * from the explanation header or the visit-summary state and blocks the chat until closed. A ready explanation replaces the visit summary in the
 * Explanation tab while the Transcript tab stays available; no summary, explanation, or
 * transcript content is written to browser storage.
 */

export const RECORD_ROUTE = '/consultations/new/record';
export const DEFAULT_POLL_INTERVAL_MS = 2000;

export type ConsultationChatApi = Pick<
  MedClarityApi,
  | 'getConsultation'
  | 'deleteConsultation'
  | 'getTranscript'
  | 'retryTranscription'
  | 'getExplanation'
  | 'retryExplanation'
  | 'translateExplanation'
  | 'getExplanationAudio'
> &
  Pick<RecordingApi, 'getRecordingStatus' | 'getRecordingAudio'> &
  SummaryApi &
  ConversationApi &
  MedicineChecksApi;

export interface ConsultationChatScreenProps {
  consultationId: string;
  /**
   * Opened from History (FEAT-011): when no tab token for this consultation is stored,
   * restore through same-session authorization instead of the missing-link state.
   */
  restoreViaSession?: boolean;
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
  canDelete,
  onDeleteRequest,
}: {
  consultation: Consultation | null;
  recording: ClientRecording | null;
  canDelete: boolean;
  onDeleteRequest: () => void;
}) {
  const caption = consultationCaption(
    consultation?.createdAt,
    recording?.durationSeconds ?? null,
  );
  return (
    <section
      aria-labelledby="consultation-title"
      className="flex items-start justify-between gap-space-3"
    >
      <div className="flex min-w-0 flex-col gap-space-1">
        <h1
          id="consultation-title"
          className="font-display text-heading-lg text-primary-900"
        >
          {CHAT_TITLE}
        </h1>
        {caption && (
          <p className="font-body text-caption tabular-nums text-text-secondary">{caption}</p>
        )}
      </div>
      {canDelete && (
        <button
          type="button"
          onClick={onDeleteRequest}
          aria-label={CHAT_DELETE_LABEL}
          title={CHAT_DELETE_LABEL}
          className="inline-flex min-h-touch-target min-w-touch-target shrink-0 items-center justify-center rounded-md border-1 border-neutral-300 bg-surface p-space-2 text-text-secondary transition-colors hover:bg-primary-100 hover:text-primary-900"
        >
          <TrashIcon className="size-icon shrink-0" />
        </button>
      )}
    </section>
  );
}

export function ConsultationChatScreen({
  consultationId,
  restoreViaSession = false,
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
  const [state, dispatch] = useReducer(
    consultationChatReducer,
    initialConsultationChatState,
  );
  const [explanation, dispatchExplanation] = useReducer(
    explanationReducer,
    initialExplanationState,
  );
  const [followUp, dispatchFollowUp] = useReducer(
    followUpReducer,
    initialFollowUpState,
  );
  const [translation, dispatchTranslation] = useReducer(
    translationReducer,
    initialTranslationState,
  );
  const [languagePickerOpen, setLanguagePickerOpen] = useState(false);
  const [prescriptionPhotoOpen, setPrescriptionPhotoOpen] = useState(false);
  const [auth, setAuth] = useState<ConsultationAuth | null>(null);
  const [evidence, setEvidence] = useState<SummarySourceSelection | null>(null);
  const [citationSelection, setCitationSelection] =
    useState<ExplanationCitationSelection | null>(null);
  const [messageCitationSelection, setMessageCitationSelection] =
    useState<MessageCitationSelection | null>(null);
  const [draft, setDraft] = useState('');
  const [followUpEligible, setFollowUpEligible] = useState(false);
  const [clockTick, setClockTick] = useState(0);
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [deletingConsultation, setDeletingConsultation] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const isOnline = useOnlineStatus();

  const mountedRef = useRef(true);
  const initialLoadRef = useRef<Promise<void> | null>(null);
  const loadSeqRef = useRef(0);
  const loadAbortRef = useRef<AbortController | null>(null);
  const actionAbortRef = useRef<AbortController | null>(null);
  const explanationAbortRef = useRef<AbortController | null>(null);
  const explanationRequestKeyRef = useRef<string | null>(null);
  const followUpAbortRef = useRef<AbortController | null>(null);
  const followUpAskAbortRef = useRef<AbortController | null>(null);
  const followUpRequestKeyRef = useRef<string | null>(null);
  const translationAbortRef = useRef<AbortController | null>(null);
  // Explanation versions loaded this session, keyed by language (FEAT-007). In-memory only:
  // no explanation content is written to browser storage.
  const explanationVersionsRef = useRef(
    new Map<ExplanationLanguage, GetExplanationResponse>(),
  );
  // Preferred-language and autoplay application (FEAT-012): a manual picker
  // choice stands until the saved preference itself changes, the preferred
  // language is auto-applied once per ready explanation, and autoplay is
  // attempted once per explanation version.
  const manualLanguageRef = useRef(false);
  const prefLanguageSeenRef = useRef<ExplanationLanguage | null>(null);
  const prefAutoAttemptRef = useRef<string | null>(null);
  const autoplayAttemptRef = useRef<string | null>(null);
  const stateRef = useRef(state);
  stateRef.current = state;
  const explanationRef = useRef(explanation);
  explanationRef.current = explanation;
  const followUpRef = useRef(followUp);
  followUpRef.current = followUp;
  const translationRef = useRef(translation);
  translationRef.current = translation;
  const explanationTabRef = useRef<HTMLButtonElement>(null);
  const transcriptTabRef = useRef<HTMLButtonElement>(null);
  const explanationReadyForFollowUp =
    isOnline &&
    state.phase === 'visit_summary' &&
    explanation.phase === 'ready' &&
    explanation.explanation !== null;

  const fetchSummaryAndDispatch = useCallback(
    async (
      consultation: Consultation,
      recording: ClientRecording | null,
      segments: TranscriptSegment[],
      activeAuth: ConsultationAuth,
      signal: AbortSignal,
      isCurrent: () => boolean,
    ): Promise<void> => {
      try {
        const response = await api.getVisitSummary(consultationId, {
          auth: activeAuth,
          signal,
        });
        if (!isCurrent()) return;
        dispatch({
          type: 'load/ready',
          consultation,
          recording,
          segments,
          summary: response.summary,
          items: response.items,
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
            if (consultation.status === 'failed') {
              dispatch({
                type: 'load/extractionFailed',
                consultation,
                recording,
                segments,
              });
            } else {
              dispatch({
                type: 'load/extractionPending',
                consultation,
                recording,
                segments,
              });
            }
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


  const fetchExplanationAndDispatch = useCallback(
    async (
      consultation: Consultation,
      activeAuth: ConsultationAuth,
      signal: AbortSignal,
      isCurrent: () => boolean,
    ): Promise<void> => {
      dispatchExplanation({ type: 'load/start' });
      try {
        const response = await api.getExplanation(consultationId, {
          auth: activeAuth,
          signal,
        });
        if (!isCurrent()) return;
        dispatchExplanation({
          type: 'load/ready',
          explanation: response.explanation,
          statements: response.statements,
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
            // C-018 reports pending and failed explanations as 409; a failed generation
            // carries a retryable hint (FEAT-005).
            const conflict = explanationConflictState(error, consultation.status);
            dispatchExplanation({
              type: conflict === 'failed' ? 'load/failed' : 'load/pending',
            });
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

  const fetchConversationAndDispatch = useCallback(
    async (
      activeAuth: ConsultationAuth,
      signal: AbortSignal,
      isCurrent: () => boolean,
    ): Promise<void> => {
      dispatchFollowUp({ type: 'load/start' });
      try {
        const response = await api.getConversation(consultationId, {
          auth: activeAuth,
          signal,
        });
        if (!isCurrent()) return;
        dispatchFollowUp({ type: 'load/ready', messages: response.messages });
        const dismissedId = loadDismissedEmergencyId(consultationId);
        if (dismissedId) {
          dispatchFollowUp({ type: 'emergency/restore', messageId: dismissedId });
        }
      } catch (error) {
        if (!isCurrent() || isAbortError(error)) return;
        if (error instanceof ApiError) {
          if (error.status === 410) {
            clearDismissedEmergencyId(consultationId);
            dispatchFollowUp({ type: 'reset' });
            setMessageCitationSelection(null);
            setDraft('');
            const code = (error.code ?? '').toLowerCase();
            if (code.includes('deleted') && stateRef.current.consultation) {
              dispatch({
                type: 'load/deleted',
                consultation: { ...stateRef.current.consultation, status: 'deleted' },
              });
            } else {
              dispatch({ type: 'load/expired' });
            }
            return;
          }
          const blockedReason = blockReasonForStatus(error.status);
          if (blockedReason) {
            dispatchFollowUp({ type: 'load/blocked', reason: blockedReason });
            return;
          }
          dispatchFollowUp({ type: 'load/failed', message: FOLLOW_UP_LOAD_ERROR });
          return;
        }
        dispatchFollowUp({ type: 'load/failed', message: FOLLOW_UP_LOAD_ERROR });
      }
    },
    [api, consultationId],
  );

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
        await fetchSummaryAndDispatch(
          consultation,
          recording,
          response.segments,
          activeAuth,
          signal,
          isCurrent,
        );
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
            dispatch({
              type: 'load/transcriptUnavailable',
              consultation,
              recording,
            });
            return;
          }
          dispatch({ type: 'load/failed', failure: chatFailureFromError(error) });
          return;
        }
        dispatch({ type: 'load/failed', failure: chatFailureFromError(error) });
      }
    },
    [api, consultationId, fetchSummaryAndDispatch],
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
      if (
        consultation.status === 'processing' ||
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
    explanationAbortRef.current?.abort();
    explanationRequestKeyRef.current = null;
    followUpAbortRef.current?.abort();
    followUpAskAbortRef.current?.abort();
    followUpRequestKeyRef.current = null;
    dispatch({ type: 'load/start' });
    dispatchExplanation({ type: 'reset' });
    dispatchFollowUp({ type: 'reset' });
    setCitationSelection(null);
    setMessageCitationSelection(null);

    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      dispatch({ type: 'connectivity/lost', failure: offlineChatFailure() });
      return;
    }

    const flow = loadConsultationFlow();
    const sessionKey = getOrCreateSessionKey();
    let activeAuth: ConsultationAuth;
    if (flow && flow.consultationId === consultationId) {
      activeAuth = {
        accessToken: flow.accessToken,
        sessionKey,
      };
    } else if (restoreViaSession) {
      // History restore (FEAT-011): the browser session key that listed this consultation
      // authorizes reopening it without the original tab token. No bearer is sent, so the
      // server resolves owning-session access and a foreign session stays unauthorized (C-006).
      activeAuth = { sessionKey };
    } else {
      setAuth(null);
      dispatch({
        type: 'load/failed',
        failure: missingLinkFailure(CHAT_MISSING_LINK_MESSAGE),
      });
      return;
    }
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
  }, [api, consultationId, restoreViaSession, resolveConsultation]);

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
        explanationAbortRef.current?.abort();
        followUpAbortRef.current?.abort();
        followUpAskAbortRef.current?.abort();
      }, 0);
    };
  }, [loadConsultation]);

  const previousOnlineRef = useRef(isOnline);
  useEffect(() => {
    const wasOnline = previousOnlineRef.current;
    previousOnlineRef.current = isOnline;
    if (!isOnline) {
      dispatch({ type: 'connectivity/lost', failure: offlineChatFailure() });
      explanationAbortRef.current?.abort();
      explanationRequestKeyRef.current = null;
      dispatchExplanation({ type: 'reset' });
      const pending = followUpRef.current.pending;
      if (pending?.status === 'submitting') setDraft(pending.text);
      followUpAbortRef.current?.abort();
      followUpAskAbortRef.current?.abort();
      followUpRequestKeyRef.current = null;
      dispatchFollowUp({ type: 'reset' });
      setEvidence(null);
      setCitationSelection(null);
      setMessageCitationSelection(null);
      setDeleteDialogOpen(false);
      setDeletingConsultation(false);
      setDeleteError(null);
      return;
    }
    if (!wasOnline) {
      void loadConsultation();
    }
  }, [isOnline, loadConsultation]);

  useEffect(() => {
    if (!hasTranscriptTabs(state.phase)) setEvidence(null);
  }, [state.phase]);

  // Poll while transcription (C-015) or visit summary extraction (C-017) is processing; cleanup
  // aborts the in-flight request and interval so polling stops cleanly on unmount, view change,
  // or offline transitions.
  useEffect(() => {
    if (
      (state.phase !== 'processing' && state.phase !== 'extraction_pending') ||
      !isOnline ||
      !auth
    ) {
      return;
    }
    const phaseAtStart = state.phase;
    let cancelled = false;
    const controller = new AbortController();
    let timer: number | null = null;
    const isCurrent = () => mountedRef.current && !cancelled;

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

        if (phaseAtStart === 'extraction_pending') {
          try {
            const response = await api.getVisitSummary(consultationId, {
              auth,
              signal: controller.signal,
            });
            if (cancelled) return;
            dispatch({
              type: 'summary/ready',
              consultation,
              recording: stateRef.current.recording,
              summary: response.summary,
              items: response.items,
            });
            if (response.summary.status === 'pending') schedule();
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
                if (consultation.status === 'failed') {
                  dispatch({
                    type: 'load/extractionFailed',
                    consultation,
                    recording: stateRef.current.recording,
                    segments: stateRef.current.segments,
                  });
                  return;
                }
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
            await fetchSummaryAndDispatch(
              consultation,
              recording,
              response.segments,
              auth,
              controller.signal,
              isCurrent,
            );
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
            isCurrent,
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
  }, [
    api,
    auth,
    consultationId,
    fetchSummaryAndDispatch,
    fetchTranscriptAndDispatch,
    isOnline,
    pollIntervalMs,
    state.phase,
  ]);


  // Reset explanation content whenever the summary leaves the ready-with-items state.
  useEffect(() => {
    if (state.phase === 'visit_summary') return;
    explanationAbortRef.current?.abort();
    explanationRequestKeyRef.current = null;
    if (
      explanation.phase !== 'idle' ||
      explanation.statements.length > 0 ||
      explanation.retrying
    ) {
      dispatchExplanation({ type: 'reset' });
    }
    setCitationSelection(null);
  }, [explanation.phase, explanation.retrying, explanation.statements.length, state.phase]);

  // Remember every ready explanation version loaded this session so switching back to an
  // already shown language needs no new request (FEAT-007).
  useEffect(() => {
    if (
      state.phase === 'visit_summary' &&
      explanation.phase === 'ready' &&
      explanation.explanation
    ) {
      explanationVersionsRef.current.set(explanation.explanation.language, {
        explanation: explanation.explanation,
        statements: explanation.statements,
      });
    }
  }, [explanation.explanation, explanation.phase, explanation.statements, state.phase]);

  // Leaving the ready-summary context aborts an in-flight translation and clears its
  // session cache and picker (FEAT-007).
  useEffect(() => {
    if (state.phase === 'visit_summary') return;
    translationAbortRef.current?.abort();
    explanationVersionsRef.current.clear();
    setLanguagePickerOpen(false);
    if (translationRef.current.status !== 'idle') {
      dispatchTranslation({ type: 'reset' });
    }
  }, [state.phase, translation.status]);

  useEffect(() => {
    return () => {
      translationAbortRef.current?.abort();
    };
  }, []);

  // Fetch C-018 as soon as a ready summary with at least one item is shown (FEAT-005).
  useEffect(() => {
    if (!auth || state.phase !== 'visit_summary' || state.summaryItems.length === 0) return;
    if (explanation.phase !== 'idle') return;
    if (typeof navigator !== 'undefined' && navigator.onLine === false) return;
    const consultation = stateRef.current.consultation;
    if (!consultation) return;
    const requestKey = `${state.summary?.id ?? ''}:${state.summaryItems.length}`;
    if (explanationRequestKeyRef.current === requestKey) return;
    explanationRequestKeyRef.current = requestKey;
    explanationAbortRef.current?.abort();
    const controller = new AbortController();
    explanationAbortRef.current = controller;
    const isCurrent = () => mountedRef.current && explanationAbortRef.current === controller;
    void fetchExplanationAndDispatch(consultation, auth, controller.signal, isCurrent);
  }, [
    auth,
    explanation.phase,
    fetchExplanationAndDispatch,
    state.phase,
    state.summary,
    state.summaryItems.length,
  ]);

  // Poll C-018 while the explanation is pending; cleanup aborts in-flight requests and the
  // interval on unmount, view change, or offline transitions.
  useEffect(() => {
    if (
      state.phase !== 'visit_summary' ||
      explanation.phase !== 'pending' ||
      !isOnline ||
      !auth
    ) {
      return;
    }
    let cancelled = false;
    const controller = new AbortController();
    let timer: number | null = null;
    const isCurrent = () => !cancelled;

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
        try {
          const response = await api.getExplanation(consultationId, {
            auth,
            signal: controller.signal,
          });
          if (cancelled) return;
          dispatchExplanation({
            type: 'load/ready',
            explanation: response.explanation,
            statements: response.statements,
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
              const conflict = explanationConflictState(error, consultation.status);
              if (conflict === 'failed') {
                dispatchExplanation({ type: 'load/failed' });
                return;
              }
              schedule();
              return;
            }
            dispatch({ type: 'load/failed', failure: chatFailureFromError(error) });
            return;
          }
          dispatch({ type: 'load/failed', failure: chatFailureFromError(error) });
        }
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
  }, [
    api,
    auth,
    consultationId,
    explanation.phase,
    isOnline,
    pollIntervalMs,
    state.phase,
  ]);

  // Remember the last ready explanation context so the offline state can keep the disabled
  // composer and draft in memory without writing conversation content to storage (FEAT-006).
  useEffect(() => {
    if (
      state.phase === 'visit_summary' &&
      explanation.phase === 'ready' &&
      explanation.explanation
    ) {
      setFollowUpEligible(true);
      return;
    }
    if (state.phase !== 'visit_summary') {
      setFollowUpEligible(false);
      return;
    }
    if (isOnline) setFollowUpEligible(false);
  }, [explanation.explanation, explanation.phase, isOnline, state.phase]);

  // The follow-up conversation exists only while a ready Explanation is shown; leaving that
  // context clears in-memory conversation content.
  useEffect(() => {
    if (explanationReadyForFollowUp) return;
    if (!isOnline) return;
    followUpAbortRef.current?.abort();
    followUpAskAbortRef.current?.abort();
    followUpRequestKeyRef.current = null;
    dispatchFollowUp({ type: 'reset' });
    setMessageCitationSelection(null);
  }, [explanationReadyForFollowUp, isOnline]);

  // Read C-022 once a ready Explanation is present and the conversation is idle.
  useEffect(() => {
    if (!auth || !explanationReadyForFollowUp) return;
    if (followUp.phase !== 'idle') return;
    if (!explanation.explanation) return;
    const requestKey = explanation.explanation.id;
    if (followUpRequestKeyRef.current === requestKey) return;
    followUpRequestKeyRef.current = requestKey;
    followUpAbortRef.current?.abort();
    const controller = new AbortController();
    followUpAbortRef.current = controller;
    const isCurrent = () =>
      mountedRef.current && followUpAbortRef.current === controller;
    void fetchConversationAndDispatch(auth, controller.signal, isCurrent);
  }, [
    auth,
    explanation.explanation,
    explanationReadyForFollowUp,
    fetchConversationAndDispatch,
    followUp.phase,
  ]);

  // Re-render when a 429 Retry-After wait elapses so the pending Try again control unlocks.
  useEffect(() => {
    const failure = followUp.pending?.failure;
    if (!failure || failure.kind !== 'rate_limit' || failure.retryAvailableAt === null) {
      return;
    }
    const delay = failure.retryAvailableAt - Date.now();
    if (delay <= 0) return;
    const timer = window.setTimeout(() => setClockTick((value) => value + 1), delay + 10);
    return () => window.clearTimeout(timer);
  }, [clockTick, followUp.pending]);

  const handleRetryExplanation = useCallback(async (): Promise<void> => {
    if (!auth || explanationRef.current.retrying) return;
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      dispatchExplanation({
        type: 'retry/failed',
        message: EXPLANATION_RETRY_FAILED_MESSAGE,
      });
      return;
    }
    actionAbortRef.current?.abort();
    const controller = new AbortController();
    actionAbortRef.current = controller;
    dispatchExplanation({ type: 'retry/start' });
    try {
      const consultation = await api.retryExplanation(consultationId, auth, {
        signal: controller.signal,
      });
      if (!mountedRef.current) return;
      if (consultation.status === 'deleted') {
        dispatch({ type: 'load/deleted', consultation });
        return;
      }
      dispatchExplanation({ type: 'retry/accepted' });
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
          await loadConsultation();
          return;
        }
        dispatchExplanation({
          type: 'retry/failed',
          message: EXPLANATION_RETRY_FAILED_MESSAGE,
        });
        return;
      }
      dispatchExplanation({
        type: 'retry/failed',
        message: EXPLANATION_RETRY_FAILED_MESSAGE,
      });
    }
  }, [api, auth, consultationId, loadConsultation]);

  // Switch the displayed explanation to another language (FEAT-007, C-018, C-019). The
  // current version stays visible while the requested one loads; a failure keeps it and
  // offers a retry. Already loaded versions are shown from the session cache, en-NG loads
  // through C-018, and other languages are created through C-019.
  const handleApplyLanguage = useCallback(
    async (targetLanguage: ExplanationLanguage): Promise<void> => {
      const current = explanationRef.current;
      if (!auth || current.phase !== 'ready' || !current.explanation) return;
      if (!canApplyExplanationLanguage(current.explanation.language, targetLanguage)) {
        setLanguagePickerOpen(false);
        return;
      }
      setLanguagePickerOpen(false);
      // Changing language stops audio playback; the new language is offered for play (FEAT-008).
      explanationAudioRef.current.stop();
      if (typeof navigator !== 'undefined' && navigator.onLine === false) {
        dispatchTranslation({ type: 'translation/failed', language: targetLanguage });
        return;
      }
      const cached = explanationVersionsRef.current.get(targetLanguage);
      if (cached) {
        dispatchTranslation({ type: 'translation/succeeded' });
        dispatchExplanation({
          type: 'load/ready',
          explanation: cached.explanation,
          statements: cached.statements,
        });
        setCitationSelection(null);
        return;
      }
      translationAbortRef.current?.abort();
      const controller = new AbortController();
      translationAbortRef.current = controller;
      dispatchTranslation({ type: 'translation/start', language: targetLanguage });
      try {
        const response =
          targetLanguage === 'en-NG'
            ? await api.getExplanation(consultationId, {
                auth,
                language: 'en-NG',
                signal: controller.signal,
              })
            : await api.translateExplanation(
                consultationId,
                auth,
                { language: targetLanguage },
                { signal: controller.signal },
              );
        if (!mountedRef.current || controller.signal.aborted) return;
        dispatchTranslation({ type: 'translation/succeeded' });
        dispatchExplanation({
          type: 'load/ready',
          explanation: response.explanation,
          statements: response.statements,
        });
        setCitationSelection(null);
      } catch (error) {
        if (!mountedRef.current || controller.signal.aborted || isAbortError(error)) return;
        if (error instanceof ApiError && error.status === 410) {
          dispatchTranslation({ type: 'reset' });
          setCitationSelection(null);
          dispatch({ type: 'load/expired' });
          return;
        }
        // 502 and network failures keep the current explanation (FEAT-007): the retry
        // notice re-offers the same target language.
        dispatchTranslation({ type: 'translation/failed', language: targetLanguage });
      }
    },
    [api, auth, consultationId],
  );

  const handleRetryTranslation = useCallback((): void => {
    const targetLanguage = translationRef.current.targetLanguage;
    if (!targetLanguage || translationRef.current.status === 'translating') return;
    void handleApplyLanguage(targetLanguage);
  }, [handleApplyLanguage]);

  const handleRetryTranscription = useCallback(async (): Promise<void> => {
    if (!auth || stateRef.current.retryingTranscription) return;
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      dispatch({ type: 'transcriptionRetry/failed', message: CHAT_OFFLINE_MESSAGE });
      return;
    }
    actionAbortRef.current?.abort();
    const controller = new AbortController();
    actionAbortRef.current = controller;
    dispatch({ type: 'transcriptionRetry/start' });
    try {
      const consultation = await api.retryTranscription(consultationId, auth, {
        signal: controller.signal,
      });
      if (!mountedRef.current) return;
      if (consultation.status === 'deleted') {
        dispatch({ type: 'load/deleted', consultation });
        return;
      }
      dispatch({ type: 'transcriptionRetry/accepted', consultation });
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
              type: 'transcriptionRetry/refused',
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
            dispatch({ type: 'transcriptionRetry/failed', message: CHAT_ERROR_MESSAGE });
          }
          return;
        }
        dispatch({ type: 'transcriptionRetry/failed', message: CHAT_ERROR_MESSAGE });
        return;
      }
      dispatch({ type: 'transcriptionRetry/failed', message: CHAT_ERROR_MESSAGE });
    }
  }, [api, auth, consultationId, fetchTranscriptAndDispatch]);

  const handleRetrySummary = useCallback(async (): Promise<void> => {
    if (!auth || stateRef.current.retryingSummary) return;
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      dispatch({ type: 'summaryRetry/failed', message: SUMMARY_RETRY_FAILED_MESSAGE });
      return;
    }
    actionAbortRef.current?.abort();
    const controller = new AbortController();
    actionAbortRef.current = controller;
    dispatch({ type: 'summaryRetry/start' });
    try {
      const consultation = await api.retrySummary(consultationId, auth, {
        signal: controller.signal,
      });
      if (!mountedRef.current) return;
      if (consultation.status === 'deleted') {
        dispatch({ type: 'load/deleted', consultation });
        return;
      }
      dispatch({ type: 'summaryRetry/accepted', consultation });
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
          await loadConsultation();
          return;
        }
        dispatch({ type: 'summaryRetry/failed', message: SUMMARY_RETRY_FAILED_MESSAGE });
        return;
      }
      dispatch({ type: 'summaryRetry/failed', message: SUMMARY_RETRY_FAILED_MESSAGE });
    }
  }, [api, auth, consultationId, loadConsultation]);

  const handleAskFailure = useCallback(
    (error: unknown, pending: PendingQuestion, restoreDraft: boolean): void => {
      if (error instanceof ApiError) {
        if (error.status === 410) {
          clearDismissedEmergencyId(consultationId);
          dispatchFollowUp({ type: 'reset' });
          setMessageCitationSelection(null);
          setDraft('');
          const code = (error.code ?? '').toLowerCase();
          if (code.includes('deleted') && stateRef.current.consultation) {
            dispatch({
              type: 'load/deleted',
              consultation: { ...stateRef.current.consultation, status: 'deleted' },
            });
          } else {
            dispatch({ type: 'load/expired' });
          }
          return;
        }
        const blockedReason = blockReasonForStatus(error.status);
        if (blockedReason) {
          if (restoreDraft) setDraft(pending.text);
          dispatchFollowUp({ type: 'block', reason: blockedReason });
          return;
        }
        if (error.status === 422) {
          if (restoreDraft) setDraft(pending.text);
          dispatchFollowUp({
            type: 'validation/failed',
            message: FOLLOW_UP_VALIDATION_ERROR,
          });
          return;
        }
        if (error.status === 429) {
          dispatchFollowUp({
            type: 'ask/failed',
            failure: failureForRateLimit(error, Date.now()),
          });
          return;
        }
      }
      dispatchFollowUp({ type: 'ask/failed', failure: failureForProviderError() });
    },
    [consultationId],
  );

  const handleDraftChange = useCallback((value: string): void => {
    setDraft(value);
    if (followUpRef.current.composerError) {
      dispatchFollowUp({ type: 'composer/clearError' });
    }
  }, []);

  const handleSendQuestion = useCallback((): void => {
    const current = followUpRef.current;
    if (!auth || !explanation.explanation || !explanationReadyForFollowUp) return;
    if (current.blocked || current.phase === 'error' || current.pending) return;
    const validation = validateQuestionDraft(draft);
    if (validation !== null) {
      if (validation.length > 0) {
        dispatchFollowUp({ type: 'validation/failed', message: validation });
      }
      return;
    }
    if (
      !isOnline ||
      (typeof navigator !== 'undefined' && navigator.onLine === false)
    ) {
      dispatchFollowUp({ type: 'composer/error', message: FOLLOW_UP_OFFLINE_ERROR });
      return;
    }
    const text = draft.trim();
    const language = explanation.explanation.language;
    const requestToken = createFollowUpRequestToken();
    const pending: PendingQuestion = {
      text,
      language,
      requestToken,
      status: 'submitting',
      failure: null,
    };
    dispatchFollowUp({ type: 'ask/start', text, language, requestToken });
    setDraft('');
    followUpAskAbortRef.current?.abort();
    const controller = new AbortController();
    followUpAskAbortRef.current = controller;
    void (async () => {
      try {
        const response = await api.askFollowUp(
          consultationId,
          auth,
          { text, language, requestToken },
          { signal: controller.signal },
        );
        if (!mountedRef.current || controller.signal.aborted) return;
        dispatchFollowUp({ type: 'ask/succeeded', response });
      } catch (error) {
        if (controller.signal.aborted || !mountedRef.current || isAbortError(error)) return;
        handleAskFailure(error, pending, true);
      }
    })();
  }, [
    api,
    auth,
    consultationId,
    draft,
    explanation.explanation,
    explanationReadyForFollowUp,
    handleAskFailure,
    isOnline,
  ]);

  const handleRetryPending = useCallback((): void => {
    const pending = followUpRef.current.pending;
    if (!pending || pending.status !== 'failed') return;
    if (!auth || !isOnline) return;
    if (typeof navigator !== 'undefined' && navigator.onLine === false) return;
    if (!canRetryPending(pending, Date.now())) return;
    dispatchFollowUp({ type: 'ask/retryStart' });
    followUpAskAbortRef.current?.abort();
    const controller = new AbortController();
    followUpAskAbortRef.current = controller;
    const retrying: PendingQuestion = {
      ...pending,
      status: 'submitting',
      failure: null,
    };
    void (async () => {
      try {
        const response = await api.askFollowUp(
          consultationId,
          auth,
          {
            text: pending.text,
            language: pending.language,
            requestToken: pending.requestToken,
          },
          { signal: controller.signal },
        );
        if (!mountedRef.current || controller.signal.aborted) return;
        dispatchFollowUp({ type: 'ask/succeeded', response });
      } catch (error) {
        if (controller.signal.aborted || !mountedRef.current || isAbortError(error)) return;
        handleAskFailure(error, retrying, true);
      }
    })();
  }, [api, auth, consultationId, handleAskFailure, isOnline]);

  const handleRetryLoadConversation = useCallback((): void => {
    if (!auth || !explanationReadyForFollowUp || !isOnline) return;
    followUpAbortRef.current?.abort();
    const controller = new AbortController();
    followUpAbortRef.current = controller;
    const isCurrent = () =>
      mountedRef.current && followUpAbortRef.current === controller;
    void fetchConversationAndDispatch(auth, controller.signal, isCurrent);
  }, [auth, explanationReadyForFollowUp, fetchConversationAndDispatch, isOnline]);

  const handleDismissEmergency = useCallback((): void => {
    const latest = latestEmergencyMessage(followUpRef.current.messages);
    if (!latest) return;
    saveDismissedEmergencyId(consultationId, latest.id);
    dispatchFollowUp({ type: 'emergency/dismiss', messageId: latest.id });
  }, [consultationId]);

  const handleReopenEmergency = useCallback((): void => {
    clearDismissedEmergencyId(consultationId);
    dispatchFollowUp({ type: 'emergency/reopen' });
  }, [consultationId]);

  const baseViewState = consultationViewStateFor(state, isOnline);
  const explanationReady =
    state.phase === 'visit_summary' && explanation.phase === 'ready';
  const viewState =
    baseViewState === 'visit_summary' && explanationReady ? 'explanation' : baseViewState;
  const summaryVisible =
    state.phase === 'visit_summary' && explanation.phase !== 'ready';
  const tabbed = hasTranscriptTabs(state.phase) && viewState !== 'offline';
  const transcriptAudio = useTranscriptAudio({
    api,
    consultationId,
    auth,
    enabled: Boolean(auth) && isOnline && tabbed,
    audioFactory,
    createObjectUrl,
    revokeObjectUrl,
  });

  // Explanation audio (FEAT-008, C-021): voice languages play their own version;
  // voice-less languages (pcm, yo, ig) offer the English audio, which reads the
  // en-NG explanation while the translated text and notice stay visible.
  const displayedExplanationLanguage = explanation.explanation?.language ?? null;
  const explanationAudioLanguage =
    displayedExplanationLanguage === null
      ? null
      : hasExplanationAudioVoice(displayedExplanationLanguage)
        ? displayedExplanationLanguage
        : 'en-NG';
  const explanationSentences = useMemo(
    () =>
      buildExplanationSentences(
        explanation.statements,
        displayedExplanationLanguage ?? 'en-NG',
      ),
    [displayedExplanationLanguage, explanation.explanation?.id, explanation.statements],
  );
  const explanationSentenceWeights = useMemo(
    () => sentenceWeights(explanationSentences),
    [explanationSentences],
  );
  const explanationAudio = useExplanationAudio({
    api,
    consultationId,
    auth,
    language: explanationAudioLanguage,
    sentenceWeights: explanationSentenceWeights,
    enabled: Boolean(auth && explanationAudioLanguage),
    audioFactory,
    createObjectUrl,
    revokeObjectUrl,
  });
  const explanationAudioRef = useRef(explanationAudio);
  explanationAudioRef.current = explanationAudio;
  const optionalPreferences = useOptionalPreferences();

  // Record this chat as the tab consultation context so Settings reached from
  // the app header can return here and offer revoke (FEAT-012).
  useEffect(() => {
    saveConsultationContext(consultationId);
  }, [consultationId]);

  // Preferred language (FEAT-012): when the saved preference is known and a
  // ready explanation is showing another language, load the preferred version
  // once (new consultations open in the preferred language). A manual picker
  // choice stands until the saved preference itself changes; re-selecting
  // back through the picker stays manual. Without a mounted provider (tests)
  // the initial en-NG version is kept.
  useEffect(() => {
    if (!optionalPreferences || optionalPreferences.status !== 'ready') return;
    if (explanation.phase !== 'ready' || !explanation.explanation) return;
    const prefLanguage = optionalPreferences.values.language;
    const seenLanguage = prefLanguageSeenRef.current;
    prefLanguageSeenRef.current = prefLanguage;
    if (explanation.explanation.language === prefLanguage) return;
    const prefChanged = seenLanguage !== null && seenLanguage !== prefLanguage;
    if (!prefChanged && seenLanguage !== null) return;
    if (manualLanguageRef.current && !prefChanged) return;
    if (translation.status === 'translating') return;
    const attemptKey = `${consultationId}:${explanation.explanation.id}:${prefLanguage}:${seenLanguage ?? 'initial'}`;
    if (prefAutoAttemptRef.current === attemptKey) return;
    prefAutoAttemptRef.current = attemptKey;
    void handleApplyLanguage(prefLanguage);
  }, [
    consultationId,
    explanation.explanation,
    explanation.phase,
    handleApplyLanguage,
    optionalPreferences,
    translation.status,
  ]);

  // Autoplay (FEAT-012): only when the saved preference enables it and the
  // displayed language has a voice. A browser-blocked start lands in the
  // player's blocked state with its play control as the fallback, and the
  // attempt key keeps it to one try per explanation version.
  useEffect(() => {
    if (!optionalPreferences || optionalPreferences.status !== 'ready') return;
    if (!optionalPreferences.values.autoplay) return;
    if (!auth || explanation.phase !== 'ready' || !explanation.explanation) return;
    if (!hasExplanationAudioVoice(explanation.explanation.language)) return;
    // While the preferred-language switch is still pending, the version on
    // screen is about to be replaced; never start its audio first.
    if (
      !manualLanguageRef.current &&
      optionalPreferences.values.language !== explanation.explanation.language
    ) {
      return;
    }
    if (explanationAudio.state.status !== 'idle') return;
    const attemptKey = `${explanation.explanation.id}:${explanation.explanation.language}`;
    if (autoplayAttemptRef.current === attemptKey) return;
    autoplayAttemptRef.current = attemptKey;
    void explanationAudioRef.current.play();
  }, [
    auth,
    explanation.explanation,
    explanation.phase,
    explanationAudio.state.status,
    optionalPreferences,
  ]);
  const highlightedSentenceRef =
    explanationAudio.state.highlightedSentenceIndex !== null
      ? (explanationSentences[explanationAudio.state.highlightedSentenceIndex] ?? null)
      : null;
  const transcriptAudioStatus = transcriptAudio.state.status;
  useEffect(() => {
    if (transcriptAudioStatus === 'playing') {
      explanationAudioRef.current.pause();
    }
  }, [transcriptAudioStatus]);

  // Medicines named in the visit summary, offered on a photo mismatch (FEAT-010, C-027).
  const visitCandidates = useMemo(
    () => visitMedicineCandidates(state.summaryItems),
    [state.summaryItems],
  );

  const handleOpenPrescriptionPhoto = useCallback((): void => {
    if (transcriptAudio.state.status === 'playing') transcriptAudio.pause();
    explanationAudioRef.current.pause();
    setPrescriptionPhotoOpen(true);
  }, [transcriptAudio]);

  const segmentsById = useMemo(() => {
    const map = new Map<string, TranscriptSegment>();
    for (const segment of state.segments) map.set(segment.id, segment);
    return map;
  }, [state.segments]);

  const handleSelectTab = useCallback(
    (tab: 'explanation' | 'transcript'): void => {
      if (tab === stateRef.current.activeTab) return;
      if (transcriptAudio.state.status === 'playing') transcriptAudio.pause();
      explanationAudioRef.current.pause();
      setEvidence(null);
      setCitationSelection(null);
      setMessageCitationSelection(null);
      dispatch({ type: 'tab/select', tab });
    },
    [transcriptAudio],
  );

  const handleTabKeyDown = useCallback(
    (event: ReactKeyboardEvent<HTMLButtonElement>): void => {
      const current = stateRef.current.activeTab;
      let next: 'explanation' | 'transcript' | null = null;
      if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
        next = current === 'explanation' ? 'transcript' : 'explanation';
      } else if (event.key === 'Home') {
        next = 'explanation';
      } else if (event.key === 'End') {
        next = 'transcript';
      }
      if (!next) return;
      event.preventDefault();
      handleSelectTab(next);
      const target = next === 'explanation' ? explanationTabRef.current : transcriptTabRef.current;
      target?.focus();
    },
    [handleSelectTab],
  );

  const handleOpenSource = useCallback(
    (selection: SummarySourceSelection): void => {
      setEvidence(selection);
      if (selection.segment) void transcriptAudio.prepareSegment(selection.segment);
    },
    [transcriptAudio],
  );

  const handleCloseEvidence = useCallback((): void => {
    if (transcriptAudio.state.status === 'playing') transcriptAudio.pause();
    setEvidence(null);
  }, [transcriptAudio]);

  const handleOpenCitation = useCallback(
    (selection: ExplanationCitationSelection): void => {
      const citation = selection.citation;
      const isReference = citation.medicineReferenceId !== null;
      let segment = selection.segment;
      if (!isReference && segment && citation.quoteStartSeconds !== null) {
        // Transcript citations play from the cited segment start (C-018, FEAT-005).
        if (segment.startSeconds !== citation.quoteStartSeconds) {
          segment = { ...segment, startSeconds: citation.quoteStartSeconds };
        }
      }
      setMessageCitationSelection(null);
      setCitationSelection({ ...selection, segment });
      if (!isReference && segment) void transcriptAudio.prepareSegment(segment);
    },
    [transcriptAudio],
  );

  const handleCloseCitation = useCallback((): void => {
    if (transcriptAudio.state.status === 'playing') transcriptAudio.pause();
    setCitationSelection(null);
  }, [transcriptAudio]);

  const handleOpenMessageCitation = useCallback(
    (selection: MessageCitationSelection): void => {
      const citation = selection.citation;
      const isReference = citation.medicineReferenceId !== null;
      let segment = selection.segment;
      if (!isReference && segment && citation.quoteStartSeconds !== null) {
        // Follow-up transcript citations play from the cited segment start (C-022, FEAT-006).
        if (segment.startSeconds !== citation.quoteStartSeconds) {
          segment = { ...segment, startSeconds: citation.quoteStartSeconds };
        }
      }
      setEvidence(null);
      setCitationSelection(null);
      setMessageCitationSelection({ ...selection, segment });
      if (!isReference && segment) void transcriptAudio.prepareSegment(segment);
    },
    [transcriptAudio],
  );

  const handleCloseMessageCitation = useCallback((): void => {
    if (transcriptAudio.state.status === 'playing') transcriptAudio.pause();
    setMessageCitationSelection(null);
  }, [transcriptAudio]);

  useEffect(() => {
    if (explanation.phase === 'ready') setEvidence(null);
  }, [explanation.phase]);

  const handleOpenDeleteDialog = useCallback((): void => {
    if (!auth || !stateRef.current.consultation) return;
    setDeleteError(null);
    setDeleteDialogOpen(true);
  }, [auth]);

  const handleCancelDelete = useCallback((): void => {
    if (deletingConsultation) return;
    setDeleteError(null);
    setDeleteDialogOpen(false);
  }, [deletingConsultation]);

  const handleConfirmDelete = useCallback(async (): Promise<void> => {
    if (!auth || deletingConsultation) return;
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      setDeleteError(CHAT_DELETE_ERROR_MESSAGE);
      return;
    }
    actionAbortRef.current?.abort();
    const controller = new AbortController();
    actionAbortRef.current = controller;
    setDeletingConsultation(true);
    setDeleteError(null);
    try {
      const updated = await api.deleteConsultation(consultationId, auth, {
        signal: controller.signal,
      });
      if (!mountedRef.current) return;
      setDeletingConsultation(false);
      setDeleteDialogOpen(false);
      clearDismissedEmergencyId(consultationId);
      dispatch({ type: 'load/deleted', consultation: updated });
    } catch (error) {
      if (!mountedRef.current || isAbortError(error)) return;
      setDeletingConsultation(false);
      if (error instanceof ApiError) {
        if (error.kind === 'network') {
          setDeleteError(CHAT_DELETE_ERROR_MESSAGE);
          return;
        }
        if (error.status === 410) {
          setDeleteDialogOpen(false);
          dispatch({ type: 'load/expired' });
          return;
        }
      }
      setDeleteError(CHAT_DELETE_ERROR_MESSAGE);
    }
  }, [api, auth, consultationId, deletingConsultation]);

  useEffect(() => {
    if (viewState === 'deleted' || viewState === 'expired') {
      setDeleteDialogOpen(false);
      setDeletingConsultation(false);
      setDeleteError(null);
      clearConsultationContext();
      clearDismissedEmergencyId(consultationId);
      followUpAbortRef.current?.abort();
      followUpAskAbortRef.current?.abort();
      followUpRequestKeyRef.current = null;
      dispatchFollowUp({ type: 'reset' });
      setMessageCitationSelection(null);
      setDraft('');
    }
  }, [consultationId, viewState]);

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

  const canDelete =
    Boolean(state.consultation && auth) &&
    viewState !== 'deleted' &&
    viewState !== 'expired' &&
    viewState !== 'offline';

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

  const explanationTabSelected = state.activeTab === 'explanation';
  const now = Date.now();
  const retryEnabled = canRetryPending(followUp.pending, now);
  const retryWaitCopy = rateLimitWaitCopy(followUp.pending, now);
  const followUpOffline = viewState === 'offline' || !isOnline;
  const followUpSubmitting = followUp.pending?.status === 'submitting';
  const showFollowUpComposer =
    (followUpEligible || explanationReady) &&
    explanationTabSelected &&
    viewState !== 'expired' &&
    viewState !== 'deleted' &&
    followUp.blocked === null &&
    (followUpOffline || viewState === 'explanation') &&
    (followUpOffline || followUp.phase !== 'error');
  const followUpComposerInputDisabled =
    followUpOffline || followUpSubmitting || followUp.blocked !== null;
  const followUpComposerSendDisabled =
    followUpComposerInputDisabled ||
    followUp.pending !== null ||
    draft.trim().length === 0 ||
    !auth;

  return (
    <>
      <main
        id="main-content"
        data-chat-state={viewState}
      data-explanation-state={
        state.phase === 'visit_summary' ? explanation.phase : undefined
      }
      data-translation-state={translation.status}
      data-retrying={
        state.retryingTranscription || state.retryingSummary || explanation.retrying
          ? 'true'
          : 'false'
      }
      aria-busy={
        viewState === 'processing' ||
        state.phase === 'extraction_pending' ||
        state.retryingTranscription ||
        state.retryingSummary ||
        explanation.phase === 'loading' ||
        explanation.retrying ||
        translation.status === 'translating'
      }
        className={`mx-auto flex w-full max-w-tablet flex-1 flex-col gap-space-5 px-screen-margin py-space-5 ${
          showFollowUpComposer ? styles.mainWithComposer : ''
        }`}
      >
        <ChatHeader
        consultation={state.consultation}
        recording={state.recording}
        canDelete={canDelete}
        onDeleteRequest={handleOpenDeleteDialog}
      />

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
        <ProcessingPanel
          title={CHAT_PROCESSING_TITLE}
          note={CHAT_PROCESSING_NOTE}
          status={CHAT_PROCESSING_STATUS}
          activeStepIndex={0}
        />
      )}

      {tabbed && (
        <div className="flex flex-col gap-space-4">
          <div
            role="tablist"
            aria-label="Consultation views"
            className="inline-flex self-start gap-space-1 rounded-md bg-surface-secondary p-space-1"
          >
            <button
              ref={explanationTabRef}
              type="button"
              role="tab"
              id="tab-explanation"
              aria-selected={explanationTabSelected}
              aria-controls="panel-explanation"
              tabIndex={explanationTabSelected ? 0 : -1}
              onClick={() => handleSelectTab('explanation')}
              onKeyDown={handleTabKeyDown}
              className={`min-h-touch-target rounded-sm px-space-3 py-space-1 font-body text-label transition-colors ${
                explanationTabSelected
                  ? 'bg-surface text-primary-900 shadow-1'
                  : 'text-text-secondary hover:text-text-primary'
              }`}
            >
              Explanation
            </button>
            <button
              ref={transcriptTabRef}
              type="button"
              role="tab"
              id="tab-transcript"
              aria-selected={!explanationTabSelected}
              aria-controls="panel-transcript"
              tabIndex={explanationTabSelected ? -1 : 0}
              onClick={() => handleSelectTab('transcript')}
              onKeyDown={handleTabKeyDown}
              className={`min-h-touch-target rounded-sm px-space-3 py-space-1 font-body text-label transition-colors ${
                !explanationTabSelected
                  ? 'bg-surface text-primary-900 shadow-1'
                  : 'text-text-secondary hover:text-text-primary'
              }`}
            >
              Transcript
            </button>
          </div>

          <section
            id="panel-explanation"
            role="tabpanel"
            aria-labelledby="tab-explanation"
            hidden={!explanationTabSelected}
            className={
              explanationTabSelected ? 'flex flex-col gap-space-4' : 'hidden'
            }
          >
            {explanationReady && (
              <>
                {translation.status === 'translating' && translation.targetLanguage && (
                  <p
                    role="status"
                    aria-live="polite"
                    className="rounded-md border-1 border-primary-300 bg-primary-100 p-space-3 font-body text-body-md text-primary-900"
                  >
                    {translatingStatus(translation.targetLanguage)}
                  </p>
                )}
                {translation.status === 'failed' &&
                  translation.targetLanguage &&
                  explanation.explanation && (
                    <section
                      role="alert"
                      aria-labelledby="translation-failed-title"
                      className="flex flex-col gap-space-4 rounded-lg border-1 border-warning-500 bg-warning-100 p-space-4 text-warning-900 shadow-1"
                    >
                      <div className="flex items-start gap-space-3">
                        <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
                        <div className="flex flex-col gap-space-2">
                          <h3
                            id="translation-failed-title"
                            className="font-display text-heading-md text-warning-900"
                          >
                            {TRANSLATION_FAILED_TITLE}
                          </h3>
                          <p className="font-body text-body-md">
                            {translationFailedMessage(
                              translation.targetLanguage,
                              explanation.explanation.language,
                            )}
                          </p>
                        </div>
                      </div>
                      <div className="flex flex-col gap-space-3 phablet:flex-row">
                        <button
                          type="button"
                          onClick={handleRetryTranslation}
                          disabled={!isOnline}
                          className={PRIMARY_BUTTON_CLASS}
                        >
                          <RetryIcon className="size-icon shrink-0" />
                          <span>{TRANSLATION_RETRY_LABEL}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => dispatchTranslation({ type: 'translation/dismiss' })}
                          className={SECONDARY_BUTTON_CLASS}
                        >
                          <span>{TRANSLATION_DISMISS_LABEL}</span>
                        </button>
                      </div>
                    </section>
                  )}
                {explanation.explanation &&
                  !hasExplanationAudioVoice(explanation.explanation.language) && (
                    <section className="flex flex-col gap-space-3 rounded-lg border-1 border-warning-300 bg-warning-100 p-space-4 text-warning-900">
                      <p
                        id="explanation-audio-unavailable"
                        className="font-body text-body-md"
                      >
                        <span className="font-medium">
                          {audioUnavailableMessage(explanation.explanation.language)}
                        </span>{' '}
                        {AUDIO_UNAVAILABLE_ENGLISH_OFFER}
                      </p>
                    </section>
                  )}
                {explanation.explanation && explanationAudioLanguage && (
                  <ExplanationAudioPlayer
                    audio={explanationAudio}
                    audioLanguage={explanationAudioLanguage}
                    onPlayIntent={() => {
                      if (transcriptAudio.state.status === 'playing') {
                        transcriptAudio.pause();
                      }
                    }}
                  />
                )}
                <ExplanationView
                  statements={explanation.statements}
                  segmentsById={segmentsById}
                  selectedCitationId={citationSelection?.citation.id ?? null}
                  onOpenCitation={handleOpenCitation}
                  language={explanation.explanation?.language ?? 'en-NG'}
                  highlightedSentence={
                    highlightedSentenceRef
                      ? {
                          statementId: highlightedSentenceRef.statementId,
                          sentenceIndex: highlightedSentenceRef.sentenceIndex,
                        }
                      : null
                  }
                  headerAction={
                    explanation.explanation ? (
                      <div className="flex flex-wrap items-center gap-space-2">
                        <PrescriptionPhotoTrigger
                          onOpen={handleOpenPrescriptionPhoto}
                          disabled={!auth}
                        />
                        <LanguagePickerTrigger
                          language={explanation.explanation.language}
                          onOpen={() => setLanguagePickerOpen(true)}
                        />
                      </div>
                    ) : undefined
                  }
                />
                <FollowUpSection
                  state={followUp}
                  pending={followUp.pending}
                  segmentsById={segmentsById}
                  selectedCitationId={messageCitationSelection?.citation.id ?? null}
                  retryEnabled={retryEnabled}
                  retryWaitCopy={retryWaitCopy}
                  onRetryLoad={handleRetryLoadConversation}
                  onRetryPending={handleRetryPending}
                  onOpenCitation={handleOpenMessageCitation}
                  onDismissEmergency={handleDismissEmergency}
                  onReopenEmergency={handleReopenEmergency}
                />
              </>
            )}
            {summaryVisible && (
              <>
                {explanation.phase === 'failed' ? (
                  <ExplanationFailedNotice
                    retrying={explanation.retrying}
                    retryFailure={explanation.retryFailure}
                    canRetry={isOnline}
                    onRetry={() => void handleRetryExplanation()}
                  />
                ) : (
                  <ExplanationPendingNotice status={EXPLANATION_PENDING_STATUS} />
                )}
                <div>
                  <PrescriptionPhotoTrigger
                    onOpen={handleOpenPrescriptionPhoto}
                    disabled={!auth}
                  />
                </div>
                <VisitSummaryView
                  items={state.summaryItems}
                  segmentsById={segmentsById}
                  selectedSourceId={evidence?.sourceId ?? null}
                  onOpenSource={handleOpenSource}
                />
              </>
            )}
            {state.phase === 'extraction_pending' && (
              <ProcessingPanel
                title={SUMMARY_PENDING_TITLE}
                note={SUMMARY_PENDING_NOTE}
                status={SUMMARY_PENDING_STATUS}
                activeStepIndex={1}
              />
            )}
            {state.phase === 'extraction_failed' && (
              <ExtractionFailedView
                retrying={state.retryingSummary}
                retryFailure={state.summaryRetryFailure}
                canRetry={isOnline}
                onRetry={() => void handleRetrySummary()}
              />
            )}
            {state.phase === 'no_instructions' && (
              <NoInstructionsNotice message={SUMMARY_NO_INSTRUCTIONS_MESSAGE} />
            )}
          </section>

          <TranscriptView
            segments={state.segments}
            audio={transcriptAudio}
            hidden={explanationTabSelected}
          />
        </div>
      )}

      {evidence && summaryVisible && (
        <SummaryEvidencePanel
          selection={evidence}
          audio={transcriptAudio}
          onClose={handleCloseEvidence}
        />
      )}

      {citationSelection && explanationReady && (
        <ExplanationEvidencePanel
          selection={citationSelection}
          audio={transcriptAudio}
          onClose={handleCloseCitation}
          language={explanation.explanation?.language ?? 'en-NG'}
        />
      )}

      {languagePickerOpen && explanationReady && explanation.explanation && (
        <LanguagePicker
          currentLanguage={explanation.explanation.language}
          onApply={(language) => {
            manualLanguageRef.current = true;
            void handleApplyLanguage(language);
          }}
          onClose={() => setLanguagePickerOpen(false)}
        />
      )}

      {prescriptionPhotoOpen && auth && (
        <PrescriptionPhoto
          api={api}
          consultationId={consultationId}
          auth={auth}
          visitCandidates={visitCandidates}
          isOnline={isOnline}
          onClose={() => setPrescriptionPhotoOpen(false)}
        />
      )}

      {messageCitationSelection && explanationReady && (
        <MessageEvidencePanel
          selection={messageCitationSelection}
          audio={transcriptAudio}
          onClose={handleCloseMessageCitation}
        />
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
          {state.transcriptionRetryFailure && (
            <p role="alert" className="font-body text-body-md text-error-900">
              {state.transcriptionRetryFailure}
            </p>
          )}
          <div>
            <button
              type="button"
              onClick={() => void handleRetryTranscription()}
              disabled={state.retryingTranscription || !isOnline}
              className={PRIMARY_BUTTON_CLASS}
            >
              <RetryIcon className="size-icon shrink-0" />
              <span>
                {state.retryingTranscription
                  ? CHAT_RETRYING_TRANSCRIPTION_STATUS
                  : CHAT_RETRY_TRANSCRIPTION_LABEL}
              </span>
            </button>
          </div>
          {state.retryingTranscription && (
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

      {deleteDialogOpen && (
        <DeleteConsultationDialog
          busy={deletingConsultation}
          error={deleteError}
          onCancel={handleCancelDelete}
          onConfirm={() => void handleConfirmDelete()}
        />
      )}
      </main>
      {showFollowUpComposer && (
        <FollowUpComposer
          draft={draft}
          onDraftChange={handleDraftChange}
          onSubmit={handleSendQuestion}
          inputDisabled={followUpComposerInputDisabled}
          sendDisabled={followUpComposerSendDisabled}
          offline={followUpOffline}
          errorMessage={followUpOffline ? null : followUp.composerError}
        />
      )}
    </>
  );
}
