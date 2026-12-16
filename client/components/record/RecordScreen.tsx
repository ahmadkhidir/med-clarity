'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useMemo, useReducer, useRef, type ChangeEvent } from 'react';
import { useOnlineStatus } from '@/components/consent/useOnlineStatus';
import {
  createApiClient,
  type MedClarityApi,
  type RecordingApi,
} from '@/lib/api/client';
import type { AcceptedAudioMimeType, ClientRecording } from '@/lib/api/types';
import { loadConsultationFlow } from '@/lib/session/consultationFlow';
import { getOrCreateSessionKey } from '@/lib/session/sessionKey';
import { readAudioDuration } from '@/lib/recording/audioDuration';
import {
  ACCEPTED_UPLOAD_ACCEPT_ATTRIBUTE,
  MAX_RECORDING_SECONDS,
} from '@/lib/recording/constants';
import { formatRecordingTimer } from '@/lib/recording/format';
import {
  RECORD_BACK_TO_CONSENT_LABEL,
  RECORD_BLOCKED_TITLE,
  RECORD_BUTTON_LABEL,
  RECORD_BUTTON_LISTENING,
  RECORD_BUTTON_PAUSED,
  RECORD_BUTTON_SAVING,
  RECORD_BUTTON_UPLOADING,
  RECORD_CONSENT_INCOMPLETE_MESSAGE,
  RECORD_CONSENT_MISSING_MESSAGE,
  RECORD_CONSENT_SAVED_LABEL,
  RECORD_GO_TO_CONSENT_LABEL,
  RECORD_HELP_LIMIT_LABEL,
  RECORD_HELP_TEXT,
  RECORD_INTRO,
  RECORD_LIMIT_NOTICE,
  RECORD_NO_SPEECH_NOTICE,
  RECORD_OFFLINE_NOTICE,
  RECORD_OFFLINE_RECORDING_NOTICE,
  RECORD_OFFLINE_UPLOAD_NOTICE,
  RECORD_PAUSE_LABEL,
  RECORD_RETAKE_LABEL,
  RECORD_RESUME_LABEL,
  RECORD_RETRY_UPLOAD_LABEL,
  RECORD_STATUS_ERROR,
  RECORD_STATUS_LIMIT,
  RECORD_STATUS_NO_SPEECH,
  RECORD_STATUS_OFFLINE,
  RECORD_STATUS_PAUSED,
  RECORD_STATUS_PAUSED_OFFLINE,
  RECORD_STATUS_READY,
  RECORD_STATUS_RECORDING,
  RECORD_STATUS_STARTING,
  RECORD_STATUS_TOO_SHORT,
  RECORD_STATUS_UPLOADING,
  RECORD_STOP_LABEL,
  RECORD_TITLE,
  RECORD_TOO_SHORT_NOTICE,
  RECORD_TRY_AGAIN_LABEL,
  RECORD_UPLOAD_LABEL,
} from '@/lib/recording/recordCopy';
import {
  bootFailureFromError,
  fileValidationFailure,
  microphoneFailureFromError,
  offlineBootFailure,
  offlineUploadFailure,
  recorderUnsupportedFailure,
  recordingFailedFailure,
  rejectionFailure,
  uploadFailureFromError,
} from '@/lib/recording/recordFailure';
import {
  canSelectUpload,
  canStartRecording,
  initialRecordState,
  isConsentApproved,
  recordReducer,
  viewStateFor,
  type PauseReason,
  type RecordState,
  type RecordViewState,
  type UploadSource,
} from '@/lib/recording/recordState';
import {
  chooseRecorderMimeType,
  clampDurationForUpload,
  isTooShort,
  normalizeAudioMimeType,
  recordingFilenameForMime,
  validateUploadFile,
} from '@/lib/recording/validation';
import styles from './Record.module.css';
import {
  AlertCircleIcon,
  AlertTriangleIcon,
  CheckIcon,
  LoaderCircleIcon,
  MicrophoneIcon,
  PauseIcon,
  PlayIcon,
  StopIcon,
  UploadIcon,
  WifiOffIcon,
} from './RecordIcons';

const TIMER_TICK_MS = 1000;
const RECORDER_TIMESLICE_MS = 1000;
export const CONSENT_ROUTE = '/consultations/new/consent';

export type RecordScreenApi = Pick<MedClarityApi, 'getConsent'> & RecordingApi;

export interface RecordScreenProps {
  /** Injectable typed API client for deterministic component tests. */
  api?: RecordScreenApi;
  /** Injectable navigation callback for tests; defaults to the Next App Router. */
  navigateToConsultation?: (consultationId: string) => void;
  /** Injectable audio-duration probe for deterministic component tests. */
  probeDuration?: (file: Blob) => Promise<number | null>;
}

interface ActiveFlow {
  consultationId: string;
  accessToken: string;
  sessionKey: string;
}

interface PendingUpload {
  source: UploadSource;
  file: Blob;
  filename: string;
  durationSeconds: number;
  mimeType: AcceptedAudioMimeType;
}

interface RecorderMeta {
  uploadMimeType: AcceptedAudioMimeType;
}

interface StopContext {
  durationSeconds: number;
}

function browserIsOffline(): boolean {
  return typeof navigator !== 'undefined' && navigator.onLine === false;
}

function normalizeUploadFile(file: File, mimeType: AcceptedAudioMimeType): Blob {
  return file.type === mimeType ? file : new Blob([file], { type: mimeType });
}

function statusLabelFor(
  state: RecordState,
  viewState: RecordViewState,
  isOnline: boolean,
): string {
  if (state.phase === 'boot' || state.phase === 'requesting') return RECORD_STATUS_STARTING;
  if (state.phase === 'stopping' || state.phase === 'uploading') return RECORD_STATUS_UPLOADING;
  if (state.phase === 'limit') return RECORD_STATUS_LIMIT;
  if (state.phase === 'recording') return RECORD_STATUS_RECORDING;
  if (state.phase === 'paused') {
    return !isOnline || state.pauseReason === 'offline'
      ? RECORD_STATUS_PAUSED_OFFLINE
      : RECORD_STATUS_PAUSED;
  }
  if (state.phase === 'too_short') return RECORD_STATUS_TOO_SHORT;
  if (state.phase === 'no_speech') return RECORD_STATUS_NO_SPEECH;
  if (state.phase === 'error') {
    return state.failure?.kind === 'offline' ? RECORD_STATUS_OFFLINE : RECORD_STATUS_ERROR;
  }
  if (viewState === 'offline') return RECORD_STATUS_OFFLINE;
  return RECORD_STATUS_READY;
}

function dotColorClass(viewState: RecordViewState): string {
  if (viewState === 'recording') return 'bg-primary-500';
  if (
    viewState === 'paused' ||
    viewState === 'offline' ||
    viewState === 'over_ten_minutes' ||
    viewState === 'too_short' ||
    viewState === 'no_speech'
  ) {
    return 'bg-warning-500';
  }
  if (viewState === 'error') return 'bg-error-500';
  return 'bg-neutral-500';
}

/**
 * Record screen composition and browser capture/upload orchestration (screen 03-record,
 * FEAT-002, C-012). Consent gating uses the Phase 1 consultation flow and C-008; live capture
 * uses MediaRecorder with a 10-minute cap, pause on app switch/offline, and automatic upload.
 */
export function RecordScreen({
  api: injectedApi,
  navigateToConsultation,
  probeDuration,
}: RecordScreenProps) {
  const router = useRouter();
  const api = useMemo(() => injectedApi ?? createApiClient(), [injectedApi]);
  const [state, dispatch] = useReducer(recordReducer, initialRecordState);
  const isOnline = useOnlineStatus();

  const stateRef = useRef(state);
  stateRef.current = state;

  const mountedRef = useRef(true);
  const flowRef = useRef<ActiveFlow | null>(null);
  const bootPromiseRef = useRef<Promise<void> | null>(null);
  const navigateRef = useRef<(consultationId: string) => void>(() => undefined);
  navigateRef.current =
    navigateToConsultation ??
    ((consultationId: string) => {
      router.push(`/consultations/${encodeURIComponent(consultationId)}`);
    });

  const probeRef = useRef<(file: Blob) => Promise<number | null>>(
    probeDuration ?? readAudioDuration,
  );
  probeRef.current = probeDuration ?? readAudioDuration;

  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const recorderMetaRef = useRef<RecorderMeta | null>(null);
  const stopContextRef = useRef<StopContext | null>(null);
  const timerIdRef = useRef<number | null>(null);
  const discardRecorderRef = useRef(false);
  const limitStopStartedRef = useRef(false);
  const pendingUploadRef = useRef<PendingUpload | null>(null);
  const fileSelectionRef = useRef(0);
  const wasOnlineRef = useRef(isOnline);

  const stopStreamTracks = useCallback(() => {
    const stream = streamRef.current;
    if (!stream) return;
    streamRef.current = null;
    stream.getTracks().forEach((track) => {
      try {
        track.stop();
      } catch {
        // Stream cleanup is best effort on unmount and error paths.
      }
    });
  }, []);

  const submitUpload = useCallback(
    async (pending: PendingUpload): Promise<void> => {
      pendingUploadRef.current = pending;
      dispatch({ type: 'upload/start', source: pending.source });
      const active = flowRef.current;
      if (!active) {
        pendingUploadRef.current = null;
        dispatch({ type: 'boot/blocked', reason: 'missing_flow' });
        return;
      }
      if (browserIsOffline()) {
        dispatch({ type: 'upload/failed', failure: offlineUploadFailure() });
        return;
      }
      const auth = {
        accessToken: active.accessToken,
        sessionKey: active.sessionKey,
      };
      try {
        const response = await api.uploadRecording(active.consultationId, auth, {
          file: pending.file,
          filename: pending.filename,
          durationSeconds: pending.durationSeconds,
          mimeType: pending.mimeType,
        });
        if (!mountedRef.current) return;
        const recording: ClientRecording = response.recording;
        if (recording.status === 'rejected') {
          pendingUploadRef.current = null;
          const rejection = rejectionFailure(recording.rejectionReason);
          if ('kind' in rejection) {
            dispatch({ type: 'record/noSpeech' });
          } else {
            dispatch({ type: 'upload/failed', failure: rejection.failure });
          }
          return;
        }
        if (recording.status === 'deleted') {
          pendingUploadRef.current = null;
          const rejection = rejectionFailure(null);
          if ('failure' in rejection) {
            dispatch({ type: 'upload/failed', failure: rejection.failure });
          }
          return;
        }
        pendingUploadRef.current = null;
        navigateRef.current(active.consultationId);
      } catch (error) {
        if (!mountedRef.current) return;
        const failure = uploadFailureFromError(error);
        const keepPending =
          (failure.kind === 'offline' || failure.kind === 'upload_failed') &&
          failure.retryable;
        if (!keepPending) pendingUploadRef.current = null;
        dispatch({ type: 'upload/failed', failure });
      }
    },
    [api],
  );

  const finalizeRecorderStop = useCallback(() => {
    const context = stopContextRef.current;
    const meta = recorderMetaRef.current;
    const chunks = chunksRef.current;
    stopContextRef.current = null;
    recorderRef.current = null;
    recorderMetaRef.current = null;
    chunksRef.current = [];
    limitStopStartedRef.current = false;
    stopStreamTracks();
    if (discardRecorderRef.current) {
      discardRecorderRef.current = false;
      return;
    }
    if (!mountedRef.current || !context || !meta) return;
    if (isTooShort(context.durationSeconds)) {
      pendingUploadRef.current = null;
      dispatch({ type: 'record/tooShort' });
      return;
    }
    const file = new Blob(chunks, { type: meta.uploadMimeType });
    void submitUpload({
      source: 'live',
      file,
      filename: recordingFilenameForMime(meta.uploadMimeType),
      durationSeconds: clampDurationForUpload(context.durationSeconds),
      mimeType: meta.uploadMimeType,
    });
  }, [submitUpload, stopStreamTracks]);

  const runBoot = useCallback(async (): Promise<void> => {
    dispatch({ type: 'boot/start' });
    const stored = loadConsultationFlow();
    if (!stored) {
      flowRef.current = null;
      dispatch({ type: 'boot/blocked', reason: 'missing_flow' });
      return;
    }
    if (browserIsOffline()) {
      flowRef.current = null;
      dispatch({ type: 'boot/failed', failure: offlineBootFailure() });
      return;
    }
    const sessionKey = getOrCreateSessionKey();
    const active: ActiveFlow = {
      consultationId: stored.consultationId,
      accessToken: stored.accessToken,
      sessionKey,
    };
    flowRef.current = active;
    try {
      const loaded = await api.getConsent(active.consultationId, {
        auth: { accessToken: active.accessToken, sessionKey },
      });
      if (!mountedRef.current) return;
      if (isConsentApproved(loaded.consent)) {
        dispatch({ type: 'boot/approved' });
      } else {
        dispatch({ type: 'boot/blocked', reason: 'consent_incomplete' });
      }
    } catch (error) {
      if (!mountedRef.current) return;
      dispatch({ type: 'boot/failed', failure: bootFailureFromError(error) });
    }
  }, [api]);

  const retryBoot = useCallback(() => {
    if (bootPromiseRef.current) return;
    const promise = runBoot().finally(() => {
      if (bootPromiseRef.current === promise) bootPromiseRef.current = null;
    });
    bootPromiseRef.current = promise;
  }, [runBoot]);

  const startLiveRecording = useCallback(async (): Promise<void> => {
    const current = stateRef.current;
    if (!current.consentVerified || browserIsOffline()) return;
    if (
      current.phase === 'requesting' ||
      current.phase === 'recording' ||
      current.phase === 'paused' ||
      current.phase === 'stopping' ||
      current.phase === 'uploading' ||
      current.phase === 'limit'
    ) {
      return;
    }

    fileSelectionRef.current += 1;
    pendingUploadRef.current = null;
    stopStreamTracks();

    const mediaDevices = typeof navigator !== 'undefined' ? navigator.mediaDevices : undefined;
    const RecorderCtor = typeof MediaRecorder !== 'undefined' ? MediaRecorder : null;
    if (!mediaDevices?.getUserMedia || !RecorderCtor) {
      dispatch({ type: 'record/request' });
      dispatch({ type: 'record/failed', failure: recorderUnsupportedFailure() });
      return;
    }

    dispatch({ type: 'record/request' });
    let stream: MediaStream;
    try {
      stream = await mediaDevices.getUserMedia({ audio: true });
    } catch (error) {
      if (!mountedRef.current) return;
      dispatch({ type: 'record/failed', failure: microphoneFailureFromError(error) });
      return;
    }
    if (!mountedRef.current) {
      stream.getTracks().forEach((track) => {
        try {
          track.stop();
        } catch {
          // Best effort when the component unmounted during the permission prompt.
        }
      });
      return;
    }
    streamRef.current = stream;

    const chosen = chooseRecorderMimeType(
      (mimeType) =>
        typeof RecorderCtor.isTypeSupported === 'function' &&
        RecorderCtor.isTypeSupported(mimeType),
    );
    let recorder: MediaRecorder | null = null;
    let uploadMimeType: AcceptedAudioMimeType | null = null;
    if (chosen) {
      try {
        recorder = new RecorderCtor(stream, { mimeType: chosen.recorderMimeType });
        uploadMimeType = chosen.uploadMimeType;
      } catch {
        recorder = null;
        uploadMimeType = null;
      }
    }
    if (!recorder) {
      try {
        const fallback = new RecorderCtor(stream);
        const normalized =
          normalizeAudioMimeType(fallback.mimeType) ??
          normalizeAudioMimeType(chosen?.uploadMimeType);
        if (!normalized) throw new Error('Unsupported recorder MIME type');
        recorder = fallback;
        uploadMimeType = normalized;
      } catch {
        recorder = null;
        uploadMimeType = null;
      }
    }
    if (!recorder || !uploadMimeType) {
      stopStreamTracks();
      dispatch({ type: 'record/failed', failure: recorderUnsupportedFailure() });
      return;
    }

    recorderRef.current = recorder;
    recorderMetaRef.current = { uploadMimeType };
    chunksRef.current = [];
    stopContextRef.current = null;
    discardRecorderRef.current = false;
    limitStopStartedRef.current = false;

    recorder.ondataavailable = (event: BlobEvent) => {
      if (event.data && event.data.size > 0) chunksRef.current.push(event.data);
    };
    recorder.onerror = () => {
      if (!mountedRef.current) return;
      discardRecorderRef.current = true;
      stopStreamTracks();
      const activeRecorder = recorderRef.current;
      recorderRef.current = null;
      if (activeRecorder && activeRecorder.state !== 'inactive') {
        try {
          activeRecorder.stop();
        } catch {
          // An errored recorder may already be inactive.
        }
      }
      dispatch({ type: 'record/failed', failure: recordingFailedFailure() });
    };
    recorder.onstop = () => {
      finalizeRecorderStop();
    };

    try {
      recorder.start(RECORDER_TIMESLICE_MS);
    } catch {
      recorderRef.current = null;
      recorderMetaRef.current = null;
      chunksRef.current = [];
      stopStreamTracks();
      dispatch({ type: 'record/failed', failure: recordingFailedFailure() });
      return;
    }
    dispatch({ type: 'record/started' });
  }, [finalizeRecorderStop, stopStreamTracks]);

  const pauseActiveRecording = useCallback(
    (reason: PauseReason) => {
      if (stateRef.current.phase !== 'recording') return;
      const recorder = recorderRef.current;
      if (recorder && recorder.state === 'recording') {
        try {
          recorder.pause();
        } catch {
          stopStreamTracks();
          dispatch({ type: 'record/failed', failure: recordingFailedFailure() });
          return;
        }
      }
      dispatch({ type: 'record/pause', reason });
    },
    [stopStreamTracks],
  );

  const resumeActiveRecording = useCallback(() => {
    const current = stateRef.current;
    if (current.phase !== 'paused' || browserIsOffline()) return;
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
    const recorder = recorderRef.current;
    if (recorder && recorder.state === 'paused') {
      try {
        recorder.resume();
      } catch {
        stopStreamTracks();
        dispatch({ type: 'record/failed', failure: recordingFailedFailure() });
        return;
      }
    }
    dispatch({ type: 'record/resume' });
  }, [stopStreamTracks]);

  const retryPendingUpload = useCallback(() => {
    const pending = pendingUploadRef.current;
    if (!pending) return;
    void submitUpload(pending);
  }, [submitUpload]);

  const handlePauseToggle = useCallback(() => {
    if (stateRef.current.phase === 'recording') {
      pauseActiveRecording('user');
    } else if (stateRef.current.phase === 'paused') {
      resumeActiveRecording();
    }
  }, [pauseActiveRecording, resumeActiveRecording]);

  const handleStop = useCallback(() => {
    const current = stateRef.current;
    if (current.phase !== 'recording' && current.phase !== 'paused') return;
    const recorder = recorderRef.current;
    if (!recorder || recorder.state === 'inactive') {
      stopStreamTracks();
      recorderRef.current = null;
      dispatch({ type: 'record/failed', failure: recordingFailedFailure() });
      return;
    }
    stopContextRef.current = { durationSeconds: current.elapsedSeconds };
    dispatch({ type: 'record/stopping' });
    try {
      recorder.stop();
    } catch {
      stopStreamTracks();
      recorderRef.current = null;
      dispatch({ type: 'record/failed', failure: recordingFailedFailure() });
    }
  }, [stopStreamTracks]);

  const handleFileChange = useCallback(
    async (event: ChangeEvent<HTMLInputElement>): Promise<void> => {
      const input = event.currentTarget;
      const file = input.files && input.files[0] ? input.files[0] : null;
      input.value = '';
      if (!file) return;
      if (!canSelectUpload(stateRef.current)) return;
      if (!stateRef.current.consentVerified) return;

      const selectionId = fileSelectionRef.current + 1;
      fileSelectionRef.current = selectionId;
      const validation = validateUploadFile({ type: file.type, size: file.size });
      if (!validation.ok) {
        pendingUploadRef.current = null;
        dispatch({
          type: 'upload/failed',
          failure: fileValidationFailure(validation.reason),
        });
        return;
      }

      let duration: number | null = null;
      try {
        duration = await probeRef.current(file);
      } catch {
        duration = null;
      }
      if (!mountedRef.current || selectionId !== fileSelectionRef.current) return;
      if (duration !== null && Number.isFinite(duration) && isTooShort(duration)) {
        pendingUploadRef.current = null;
        dispatch({ type: 'record/tooShort' });
        return;
      }

      const mimeType = validation.mimeType;
      const pending: PendingUpload = {
        source: 'file',
        file: normalizeUploadFile(file, mimeType),
        filename: file.name || recordingFilenameForMime(mimeType),
        durationSeconds: clampDurationForUpload(duration),
        mimeType,
      };
      void submitUpload(pending);
    },
    [submitUpload],
  );

  const handleRetake = useCallback(() => {
    if (!stateRef.current.consentVerified || browserIsOffline()) return;
    pendingUploadRef.current = null;
    void startLiveRecording();
  }, [startLiveRecording]);

  const handleRetry = useCallback(() => {
    const current = stateRef.current;
    const failure = current.failure;
    if (!failure) return;
    if (failure.origin === 'boot') {
      retryBoot();
      return;
    }
    if (
      failure.kind === 'mic_denied' ||
      failure.kind === 'mic_unavailable' ||
      failure.kind === 'recording_failed'
    ) {
      pendingUploadRef.current = null;
      void startLiveRecording();
      return;
    }
    if (failure.retryable && pendingUploadRef.current) {
      retryPendingUpload();
      return;
    }
    pendingUploadRef.current = null;
    dispatch({ type: 'error/reset' });
  }, [dispatch, retryBoot, retryPendingUpload, startLiveRecording]);

  useEffect(() => {
    mountedRef.current = true;
    if (!bootPromiseRef.current) {
      const promise = runBoot().finally(() => {
        if (bootPromiseRef.current === promise) bootPromiseRef.current = null;
      });
      bootPromiseRef.current = promise;
    }
    return () => {
      mountedRef.current = false;
    };
  }, [runBoot]);

  useEffect(() => {
    if (state.phase !== 'recording') return;
    const timer = window.setInterval(() => {
      dispatch({ type: 'record/tick' });
    }, TIMER_TICK_MS);
    timerIdRef.current = timer;
    return () => {
      window.clearInterval(timer);
      if (timerIdRef.current === timer) timerIdRef.current = null;
    };
  }, [state.phase]);

  useEffect(() => {
    if (state.phase !== 'limit' || limitStopStartedRef.current) return;
    limitStopStartedRef.current = true;
    const recorder = recorderRef.current;
    if (!recorder || recorder.state === 'inactive') return;
    stopContextRef.current = { durationSeconds: MAX_RECORDING_SECONDS };
    try {
      recorder.stop();
    } catch {
      stopStreamTracks();
      recorderRef.current = null;
      dispatch({ type: 'record/failed', failure: recordingFailedFailure() });
    }
  }, [state.phase, stopStreamTracks]);

  useEffect(() => {
    const wasOnline = wasOnlineRef.current;
    wasOnlineRef.current = isOnline;
    if (!isOnline) {
      if (stateRef.current.phase === 'recording') {
        pauseActiveRecording('offline');
      }
      return;
    }
    if (wasOnline) return;
    // Only the offline-to-online transition retries work, so a server failure while the
    // browser still reports a connection waits for the patient instead of looping.
    if (state.phase === 'error' && state.failure?.kind === 'offline') {
      if (state.failure.origin === 'upload' && pendingUploadRef.current) {
        retryPendingUpload();
      } else if (state.failure.origin === 'boot') {
        retryBoot();
      }
    }
    if (
      state.phase === 'paused' &&
      (state.pauseReason === 'offline' || state.pauseReason === 'visibility') &&
      document.visibilityState !== 'hidden'
    ) {
      resumeActiveRecording();
    }
  }, [
    isOnline,
    state.phase,
    state.pauseReason,
    state.failure,
    pauseActiveRecording,
    resumeActiveRecording,
    retryPendingUpload,
    retryBoot,
  ]);

  useEffect(() => {
    const onVisibilityChange = () => {
      if (document.visibilityState === 'hidden') {
        if (stateRef.current.phase === 'recording') {
          pauseActiveRecording('visibility');
        }
        return;
      }
      const current = stateRef.current;
      if (
        current.phase === 'paused' &&
        (current.pauseReason === 'visibility' || current.pauseReason === 'offline')
      ) {
        resumeActiveRecording();
      }
    };
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => {
      document.removeEventListener('visibilitychange', onVisibilityChange);
    };
  }, [pauseActiveRecording, resumeActiveRecording]);

  useEffect(() => {
    return () => {
      if (timerIdRef.current !== null) {
        window.clearInterval(timerIdRef.current);
        timerIdRef.current = null;
      }
      fileSelectionRef.current += 1;
      pendingUploadRef.current = null;
      discardRecorderRef.current = true;
      const recorder = recorderRef.current;
      recorderRef.current = null;
      if (recorder && recorder.state !== 'inactive') {
        try {
          recorder.stop();
        } catch {
          // The recorder may already be inactive during teardown.
        }
      }
      stopStreamTracks();
    };
  }, [stopStreamTracks]);

  const viewState = viewStateFor(state, isOnline);
  const hasPendingUpload = Boolean(pendingUploadRef.current);
  const consentVerified = state.consentVerified;

  if (viewState === 'blocked') {
    const blockedMessage =
      state.blockedReason === 'missing_flow'
        ? RECORD_CONSENT_MISSING_MESSAGE
        : RECORD_CONSENT_INCOMPLETE_MESSAGE;
    return (
      <main
        id="main-content"
        data-record-state="blocked"
        className="mx-auto flex w-full max-w-tablet flex-1 flex-col gap-space-5 px-screen-margin py-space-6"
      >
        <section
          aria-labelledby="record-blocked-title"
          className="flex flex-col gap-space-4 rounded-xl border-1 border-warning-300 bg-warning-100 p-space-5 text-warning-900 shadow-1"
        >
          <div className="flex items-start gap-space-3">
            <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
            <div className="flex flex-col gap-space-2">
              <h1
                id="record-blocked-title"
                className="text-balance font-display text-heading-lg text-warning-900"
              >
                {RECORD_BLOCKED_TITLE}
              </h1>
              <p className="text-pretty font-body text-body-md">{blockedMessage}</p>
            </div>
          </div>
          <Link
            href={CONSENT_ROUTE}
            className="inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md bg-primary-700 p-space-4 font-body text-label text-primary-100 transition-colors hover:bg-primary-900"
          >
            {RECORD_GO_TO_CONSENT_LABEL}
          </Link>
        </section>
      </main>
    );
  }

  const isSessionActive =
    state.phase === 'recording' || state.phase === 'paused';
  const showSpinner =
    state.phase === 'boot' ||
    state.phase === 'requesting' ||
    state.phase === 'stopping' ||
    state.phase === 'uploading' ||
    state.phase === 'limit';
  const showBreathe = state.phase === 'recording' && viewState === 'recording';
  const ariaBusy = viewState === 'loading' || state.phase === 'limit';
  const uploadDisabled = !canSelectUpload(state);
  const canStart = canStartRecording(state, isOnline);
  const statusLabel = statusLabelFor(state, viewState, isOnline);
  const timerText = formatRecordingTimer(state.elapsedSeconds);

  let recordButtonLabel = RECORD_BUTTON_LABEL;
  if (state.phase === 'recording') recordButtonLabel = RECORD_BUTTON_LISTENING;
  else if (state.phase === 'paused') recordButtonLabel = RECORD_BUTTON_PAUSED;
  else if (state.phase === 'limit') recordButtonLabel = RECORD_BUTTON_SAVING;
  else if (state.phase === 'stopping' || state.phase === 'uploading') {
    recordButtonLabel =
      state.uploadKind === 'file' ? RECORD_BUTTON_UPLOADING : RECORD_BUTTON_SAVING;
  }

  const recordButtonAriaLabel =
    viewState === 'empty'
      ? 'Start recording'
      : state.phase === 'recording'
        ? 'Recording in progress'
        : state.phase === 'paused'
          ? 'Recording paused'
          : RECORD_BUTTON_LABEL;

  const recordButtonTone =
    viewState === 'empty' || state.phase === 'recording' || state.phase === 'paused'
      ? 'bg-primary-700 text-primary-100'
      : 'bg-surface-secondary text-text-secondary';
  const recordIconTone =
    viewState === 'empty' || state.phase === 'recording' || state.phase === 'paused'
      ? 'text-primary-100'
      : 'text-text-secondary';

  const primaryActionClass =
    'inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md bg-primary-700 p-space-4 font-body text-label text-primary-100 transition-colors hover:bg-primary-900 disabled:cursor-not-allowed disabled:bg-surface-secondary disabled:text-text-secondary';
  const bannerActionClass =
    'inline-flex min-h-touch-target items-center justify-center rounded-md border-1 border-neutral-500 bg-surface p-space-3 font-body text-label text-text-primary transition-colors hover:bg-primary-100 disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary';
  const tertiaryLinkClass =
    'inline-flex min-h-touch-target w-full items-center justify-center gap-space-2 rounded-md p-space-3 font-body text-label text-primary-700 transition-colors hover:bg-primary-100';
  const activeActionClass =
    'inline-flex min-h-control items-center justify-center gap-space-2 rounded-md border-1 border-primary-300 bg-primary-100 p-space-4 font-body text-label text-primary-900 transition-colors hover:bg-primary-300 disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary';

  const offlineFailure = state.failure?.kind === 'offline' ? state.failure : null;
  const showOfflineBanner = viewState === 'offline';
  let offlineMessage = RECORD_OFFLINE_NOTICE;
  if (offlineFailure) {
    offlineMessage =
      offlineFailure.origin === 'upload'
        ? RECORD_OFFLINE_UPLOAD_NOTICE
        : RECORD_OFFLINE_NOTICE;
  } else if (state.phase === 'recording' || state.phase === 'paused') {
    offlineMessage = RECORD_OFFLINE_RECORDING_NOTICE;
  }

  const showErrorBanner = viewState === 'error' && state.failure !== null;
  const failureNeedsConsent = (() => {
    if (!state.failure) return false;
    return (
      state.failure.kind === 'consent' ||
      state.failure.kind === 'expired' ||
      state.failure.kind === 'conflict'
    );
  })();
  const retryLabel =
    state.failure?.kind === 'offline' && hasPendingUpload
      ? RECORD_RETRY_UPLOAD_LABEL
      : state.failure?.retryable && hasPendingUpload
        ? RECORD_RETRY_UPLOAD_LABEL
        : RECORD_TRY_AGAIN_LABEL;

  return (
    <main
      id="main-content"
      data-record-state={viewState}
      data-record-phase={state.phase}
      aria-busy={ariaBusy}
      className="mx-auto flex w-full max-w-tablet flex-1 flex-col gap-space-6 px-screen-margin py-space-6"
    >
      <section aria-labelledby="record-title" className="flex flex-col gap-space-2">
        <div className="flex flex-wrap items-center justify-between gap-space-3">
          <h1
            id="record-title"
            className="text-balance font-display text-heading-lg text-primary-900"
          >
            {RECORD_TITLE}
          </h1>
          {consentVerified && (
            <span className="inline-flex shrink-0 items-center gap-space-1 rounded-full bg-primary-100 px-space-2 py-space-1 font-body text-caption text-primary-900">
              <CheckIcon className="size-icon shrink-0 text-primary-700" />
              {RECORD_CONSENT_SAVED_LABEL}
            </span>
          )}
        </div>
        <p className="text-pretty font-body text-body-md text-text-secondary">
          {RECORD_INTRO}
        </p>
      </section>

      {showOfflineBanner && (
        <div
          role="alert"
          className="flex flex-col gap-space-3 rounded-lg border-1 border-warning-500 bg-warning-100 p-space-4 text-warning-900"
        >
          <div className="flex items-start gap-space-3">
            <WifiOffIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
            <p className="font-body text-body-md">{offlineMessage}</p>
          </div>
          {offlineFailure?.origin === 'boot' && (
            <div>
              <button
                type="button"
                onClick={retryBoot}
                disabled={!isOnline}
                className={bannerActionClass}
              >
                {RECORD_TRY_AGAIN_LABEL}
              </button>
            </div>
          )}
          {offlineFailure?.origin === 'upload' && hasPendingUpload && (
            <div>
              <button
                type="button"
                onClick={retryPendingUpload}
                disabled={!isOnline}
                className={bannerActionClass}
              >
                {RECORD_RETRY_UPLOAD_LABEL}
              </button>
            </div>
          )}
        </div>
      )}

      <section
        aria-label="Recording controls"
        className="flex flex-col items-center gap-space-5 rounded-xl border-1 border-neutral-300 bg-surface p-space-6 shadow-1"
      >
        <div className="flex max-w-full flex-wrap items-center justify-center gap-space-3 rounded-full border-1 border-primary-300 bg-primary-100 px-space-4 py-space-2 text-center">
          {showSpinner ? (
            <LoaderCircleIcon className="size-icon shrink-0 text-primary-700 motion-safe:animate-spin" />
          ) : (
            <span
              aria-hidden="true"
              className={`size-space-3 shrink-0 rounded-full ${dotColorClass(viewState)}`}
            />
          )}
          <span
            role="status"
            aria-live="polite"
            className="font-body text-label text-primary-900"
          >
            {statusLabel}
          </span>
          <span
            className="font-body text-label tabular-nums text-primary-900"
            aria-label={`Recording time ${timerText}`}
          >
            {timerText}
          </span>
        </div>

        <div className="relative flex items-center justify-center py-space-2">
          {showBreathe && <div aria-hidden="true" className={styles.breatheRing} />}
          <button
            type="button"
            onClick={() => {
              if (canStart) void startLiveRecording();
            }}
            disabled={!canStart}
            aria-label={recordButtonAriaLabel}
            className={`${styles.recordButton} relative z-10 flex flex-col items-center justify-center gap-space-1 shadow-2 transition-colors focus-visible:z-20 disabled:cursor-default ${recordButtonTone}`}
          >
            {showSpinner ? (
              <LoaderCircleIcon
                className={`size-icon shrink-0 motion-safe:animate-spin ${recordIconTone}`}
              />
            ) : state.phase === 'paused' ? (
              <PauseIcon className={`size-icon shrink-0 ${recordIconTone}`} />
            ) : (
              <MicrophoneIcon className={`size-icon shrink-0 ${recordIconTone}`} />
            )}
            <span className="font-body text-caption">{recordButtonLabel}</span>
          </button>
        </div>

        {isSessionActive && (
          <div className="grid w-full grid-cols-2 gap-space-3">
            <button
              type="button"
              onClick={handlePauseToggle}
              disabled={!isOnline}
              className={activeActionClass}
            >
              {state.phase === 'paused' ? (
                <PlayIcon className="size-icon shrink-0" />
              ) : (
                <PauseIcon className="size-icon shrink-0" />
              )}
              <span>{state.phase === 'paused' ? RECORD_RESUME_LABEL : RECORD_PAUSE_LABEL}</span>
            </button>
            <button
              type="button"
              onClick={handleStop}
              className={primaryActionClass}
            >
              <StopIcon className="size-icon shrink-0" />
              <span>{RECORD_STOP_LABEL}</span>
            </button>
          </div>
        )}

        {state.phase === 'limit' && (
          <div
            role="status"
            aria-live="polite"
            className="flex w-full items-start gap-space-3 rounded-md border-1 border-warning-300 bg-warning-100 p-space-3 text-warning-900"
          >
            <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
            <p className="font-body text-body-md">{RECORD_LIMIT_NOTICE}</p>
          </div>
        )}

        {state.phase === 'too_short' && (
          <div
            role="status"
            aria-live="polite"
            className="flex w-full flex-col gap-space-3 rounded-md border-1 border-warning-300 bg-warning-100 p-space-3 text-warning-900"
          >
            <div className="flex items-start gap-space-3">
              <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
              <p className="font-body text-body-md">{RECORD_TOO_SHORT_NOTICE}</p>
            </div>
            <button
              type="button"
              onClick={handleRetake}
              disabled={!isOnline}
              className={primaryActionClass}
            >
              {RECORD_RETAKE_LABEL}
            </button>
          </div>
        )}

        {state.phase === 'no_speech' && (
          <div
            role="alert"
            className="flex w-full flex-col gap-space-3 rounded-md border-1 border-warning-300 bg-warning-100 p-space-3 text-warning-900"
          >
            <div className="flex items-start gap-space-3">
              <AlertCircleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
              <p className="font-body text-body-md">{RECORD_NO_SPEECH_NOTICE}</p>
            </div>
            <button
              type="button"
              onClick={handleRetake}
              disabled={!isOnline}
              className={primaryActionClass}
            >
              {RECORD_RETAKE_LABEL}
            </button>
          </div>
        )}

        {showErrorBanner && state.failure && (
          <div
            role="alert"
            className="flex w-full flex-col gap-space-3 rounded-md border-1 border-error-500 bg-error-100 p-space-3 text-error-900"
          >
            <div className="flex items-start gap-space-3">
              <AlertCircleIcon className="mt-space-1 size-icon shrink-0 text-error-700" />
              <p className="font-body text-body-md">{state.failure.message}</p>
            </div>
            <div>
              {failureNeedsConsent ? (
                <Link href={CONSENT_ROUTE} className={bannerActionClass}>
                  {RECORD_GO_TO_CONSENT_LABEL}
                </Link>
              ) : (
                <button
                  type="button"
                  onClick={handleRetry}
                  disabled={state.failure.kind === 'offline' && !isOnline}
                  className={bannerActionClass}
                >
                  {retryLabel}
                </button>
              )}
            </div>
          </div>
        )}
      </section>

      <section aria-label="Upload or help" className="flex flex-col gap-space-4">
        <label
          className={`${styles.uploadLabel} flex min-h-control w-full cursor-pointer items-center justify-center gap-space-2 rounded-md border-1 border-dashed border-primary-500 bg-primary-100 p-space-4 font-body text-label text-primary-900 transition-colors hover:bg-primary-300 ${
            uploadDisabled ? 'cursor-not-allowed opacity-60 hover:bg-primary-100' : ''
          }`}
          aria-disabled={uploadDisabled}
        >
          <UploadIcon className="size-icon shrink-0" />
          <span>{RECORD_UPLOAD_LABEL}</span>
          <input
            type="file"
            accept={ACCEPTED_UPLOAD_ACCEPT_ATTRIBUTE}
            disabled={uploadDisabled}
            onChange={(event) => {
              void handleFileChange(event);
            }}
            className="sr-only"
          />
        </label>

        <div className="flex flex-col gap-space-1 rounded-lg border-1 border-neutral-300 bg-surface p-space-4">
          <p className="font-body text-caption text-text-secondary">
            <strong className="font-label text-text-primary">{RECORD_HELP_LIMIT_LABEL}</strong>{' '}
            {RECORD_HELP_TEXT}
          </p>
        </div>

        <Link href={CONSENT_ROUTE} className={tertiaryLinkClass}>
          {RECORD_BACK_TO_CONSENT_LABEL}
        </Link>
      </section>
    </main>
  );
}
