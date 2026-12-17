'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, type ExplanationApi } from '@/lib/api/client';
import type { ConsultationAuth, ExplanationLanguage } from '@/lib/api/types';
import {
  explanationPlaybackProgress,
  highlightedSentenceIndex,
} from '@/lib/explanation/explanationAudio';

/**
 * Explanation audio playback through C-021 (FEAT-008, screen 04-consultation-chat).
 *
 * Parts are fetched in order only after a play tap (never autoplays), the next
 * part is prefetched while the current one plays, and fetched parts stay in
 * memory as object URLs for pause/resume and replay. Generation failures
 * (502 or network) keep the explanation text and surface an error state to
 * retry; a voice-less language (422 audio_unavailable) surfaces the
 * unavailable state. A device that blocks playback (NotAllowedError or a
 * muted element) leaves the play control visible in the blocked state
 * instead of claiming audio played. Cleanup pauses the element, aborts
 * in-flight fetches, and revokes every object URL (NFR-034, NFR-035).
 */

export type ExplanationAudioStatus =
  | 'idle'
  | 'loading'
  | 'playing'
  | 'paused'
  | 'ended'
  | 'blocked'
  | 'error'
  | 'unavailable';

export interface ExplanationAudioState {
  status: ExplanationAudioStatus;
  partIndex: number;
  partCount: number;
  partDurationSeconds: number;
  currentTimeSeconds: number;
  elapsedSeconds: number;
  totalSeconds: number;
  fraction: number;
  highlightedSentenceIndex: number | null;
  failedPartIndex: number | null;
}

export interface UseExplanationAudioOptions {
  api: Pick<ExplanationApi, 'getExplanationAudio'>;
  consultationId: string;
  auth: ConsultationAuth | null;
  /** Effective audio language, or null when no ready explanation is shown. */
  language: ExplanationLanguage | null;
  /** Character weight per explanation sentence, in display order. */
  sentenceWeights: readonly number[];
  enabled: boolean;
  audioFactory?: (src: string) => HTMLAudioElement;
  createObjectUrl?: (blob: Blob) => string;
  revokeObjectUrl?: (url: string) => void;
}

export interface ExplanationAudioController {
  state: ExplanationAudioState;
  play: () => Promise<void>;
  pause: () => void;
  replay: () => Promise<void>;
  retry: () => Promise<void>;
  stop: () => void;
}

interface CachedPart {
  url: string;
  durationSeconds: number;
  partCount: number;
}

const INITIAL_STATE: ExplanationAudioState = {
  status: 'idle',
  partIndex: 0,
  partCount: 1,
  partDurationSeconds: 0,
  currentTimeSeconds: 0,
  elapsedSeconds: 0,
  totalSeconds: 0,
  fraction: 0,
  highlightedSentenceIndex: null,
  failedPartIndex: null,
};

function defaultAudioFactory(src: string): HTMLAudioElement {
  return new Audio(src);
}

function defaultCreateObjectUrl(blob: Blob): string {
  return URL.createObjectURL(blob);
}

function defaultRevokeObjectUrl(url: string): void {
  URL.revokeObjectURL(url);
}

function isNotAllowedError(error: unknown): boolean {
  return (
    (error instanceof DOMException && error.name === 'NotAllowedError') ||
    (error instanceof Error && error.name === 'NotAllowedError')
  );
}

function isAbortError(error: unknown): boolean {
  return (
    (error instanceof DOMException && error.name === 'AbortError') ||
    (error instanceof Error && error.name === 'AbortError')
  );
}

function isAudioUnavailable(error: unknown): boolean {
  return error instanceof ApiError && error.status === 422 && error.code === 'audio_unavailable';
}

export function useExplanationAudio({
  api,
  consultationId,
  auth,
  language,
  sentenceWeights,
  enabled,
  audioFactory = defaultAudioFactory,
  createObjectUrl = defaultCreateObjectUrl,
  revokeObjectUrl = defaultRevokeObjectUrl,
}: UseExplanationAudioOptions): ExplanationAudioController {
  const [state, setState] = useState<ExplanationAudioState>(INITIAL_STATE);
  const stateRef = useRef(state);
  stateRef.current = state;

  const apiRef = useRef(api);
  apiRef.current = api;
  const authRef = useRef(auth);
  authRef.current = auth;
  const languageRef = useRef(language);
  languageRef.current = language;
  const weightsRef = useRef(sentenceWeights);
  weightsRef.current = sentenceWeights;
  const audioFactoryRef = useRef(audioFactory);
  audioFactoryRef.current = audioFactory;
  const createObjectUrlRef = useRef(createObjectUrl);
  createObjectUrlRef.current = createObjectUrl;
  const revokeObjectUrlRef = useRef(revokeObjectUrl);
  revokeObjectUrlRef.current = revokeObjectUrl;

  const mountedRef = useRef(true);
  const tokenRef = useRef(0);
  const cacheRef = useRef(new Map<number, CachedPart>());
  const inflightRef = useRef(new Map<number, Promise<CachedPart | null>>());
  const partErrorsRef = useRef(new Map<number, unknown>());
  const controllersRef = useRef(new Set<AbortController>());
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const audioPartRef = useRef(-1);
  const listenersRef = useRef<{
    timeupdate: () => void;
    ended: () => void;
    error: () => void;
  } | null>(null);
  const sessionKeyRef = useRef<string | null>(null);

  const applyState = useCallback((patch: Partial<ExplanationAudioState>) => {
    const next: ExplanationAudioState = { ...stateRef.current, ...patch };
    const durations: (number | null)[] = [];
    for (let index = 0; index < next.partCount; index += 1) {
      durations[index] = cacheRef.current.get(index)?.durationSeconds ?? null;
    }
    if (cacheRef.current.has(next.partIndex)) {
      next.partDurationSeconds =
        cacheRef.current.get(next.partIndex)?.durationSeconds ?? next.partDurationSeconds;
    }
    const progress = explanationPlaybackProgress({
      partDurations: durations,
      partCount: next.partCount,
      partIndex: next.partIndex,
      currentTimeSeconds: next.currentTimeSeconds,
    });
    next.elapsedSeconds = progress.elapsedSeconds;
    next.totalSeconds = progress.totalSeconds;
    next.fraction = progress.fraction;
    next.highlightedSentenceIndex =
      next.status === 'playing' || next.status === 'paused' || next.status === 'loading'
        ? highlightedSentenceIndex({
            weights: weightsRef.current,
            partIndex: next.partIndex,
            partCount: next.partCount,
            partDurationSeconds: next.partDurationSeconds,
            currentTimeSeconds: next.currentTimeSeconds,
          })
        : null;
    stateRef.current = next;
    setState(next);
  }, []);

  const detachListeners = useCallback((audio: HTMLAudioElement) => {
    const listeners = listenersRef.current;
    if (!listeners) return;
    audio.removeEventListener('timeupdate', listeners.timeupdate);
    audio.removeEventListener('ended', listeners.ended);
    audio.removeEventListener('error', listeners.error);
    listenersRef.current = null;
  }, []);

  const pauseElement = useCallback((audio: HTMLAudioElement | null) => {
    if (!audio) return;
    try {
      audio.pause();
    } catch {
      // Pausing a detached element is best effort during cleanup.
    }
  }, []);

  const destroyCurrentElement = useCallback(() => {
    const audio = audioRef.current;
    audioRef.current = null;
    audioPartRef.current = -1;
    if (!audio) return;
    detachListeners(audio);
    pauseElement(audio);
    try {
      audio.removeAttribute?.('src');
      audio.load?.();
    } catch {
      // Older media elements may not expose load; cleanup stays best effort.
    }
  }, [detachListeners, pauseElement]);

  const resetPlayback = useCallback(() => {
    tokenRef.current += 1;
    for (const controller of controllersRef.current) controller.abort();
    controllersRef.current.clear();
    inflightRef.current.clear();
    partErrorsRef.current.clear();
    destroyCurrentElement();
    for (const cached of cacheRef.current.values()) {
      try {
        revokeObjectUrlRef.current(cached.url);
      } catch {
        // Object URL revocation is best effort.
      }
    }
    cacheRef.current.clear();
    stateRef.current = INITIAL_STATE;
    setState(INITIAL_STATE);
  }, [destroyCurrentElement]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      resetPlayback();
    };
  }, [resetPlayback]);

  const sessionKey = enabled && language ? `${consultationId}:${language}` : null;
  useEffect(() => {
    if (sessionKey === sessionKeyRef.current) return;
    sessionKeyRef.current = sessionKey;
    resetPlayback();
  }, [resetPlayback, sessionKey]);

  const ensurePart = useCallback(
    async (part: number, token: number): Promise<CachedPart | null> => {
      const cached = cacheRef.current.get(part);
      if (cached) return cached;
      const inflight = inflightRef.current.get(part);
      if (inflight) return inflight;

      const activeAuth = authRef.current;
      const activeLanguage = languageRef.current;
      if (!activeAuth || !activeLanguage) return null;

      const controller = new AbortController();
      controllersRef.current.add(controller);
      let promise!: Promise<CachedPart | null>;
      promise = (async (): Promise<CachedPart | null> => {
        try {
          const result = await apiRef.current.getExplanationAudio(
            consultationId,
            activeAuth,
            { language: activeLanguage, part },
            { signal: controller.signal },
          );
          if (!mountedRef.current || token !== tokenRef.current) return null;
          const url = createObjectUrlRef.current(result.blob);
          const entry: CachedPart = {
            url,
            durationSeconds: result.durationSeconds,
            partCount: result.partCount,
          };
          cacheRef.current.set(part, entry);
          partErrorsRef.current.delete(part);
          // A prefetched part can settle later part counts and total duration.
          applyState({ partCount: result.partCount });
          return entry;
        } catch (error) {
          if (!mountedRef.current || token !== tokenRef.current) return null;
          if (isAbortError(error)) return null;
          partErrorsRef.current.set(part, error);
          return null;
        } finally {
          controllersRef.current.delete(controller);
          if (inflightRef.current.get(part) === promise) {
            inflightRef.current.delete(part);
          }
        }
      })();
      inflightRef.current.set(part, promise);
      return promise;
    },
    [applyState, consultationId],
  );

  const evictPart = useCallback((part: number) => {
    const cached = cacheRef.current.get(part);
    if (!cached) return;
    cacheRef.current.delete(part);
    try {
      revokeObjectUrlRef.current(cached.url);
    } catch {
      // Object URL revocation is best effort.
    }
  }, []);

  const attemptPlay = useCallback(
    async (audio: HTMLAudioElement, part: number, token: number): Promise<boolean> => {
      let result: Promise<void> | void;
      try {
        result = audio.play();
      } catch (error) {
        if (token !== tokenRef.current || !mountedRef.current) return false;
        if (isNotAllowedError(error)) {
          applyState({ status: 'blocked', partIndex: part, failedPartIndex: null });
          return false;
        }
        applyState({ status: 'error', partIndex: part, failedPartIndex: part });
        return false;
      }
      if (result && typeof (result as Promise<void>).then === 'function') {
        try {
          await result;
        } catch (error) {
          if (token !== tokenRef.current || !mountedRef.current) return false;
          if (isAbortError(error)) return false;
          if (isNotAllowedError(error)) {
            applyState({ status: 'blocked', partIndex: part, failedPartIndex: null });
            return false;
          }
          applyState({ status: 'error', partIndex: part, failedPartIndex: part });
          return false;
        }
      }
      if (token !== tokenRef.current || !mountedRef.current) return false;
      if (audio.muted) {
        // A muted device must not be reported as playing (FEAT-008).
        pauseElement(audio);
        applyState({ status: 'blocked', partIndex: part, failedPartIndex: null });
        return false;
      }
      return true;
    },
    [applyState, pauseElement],
  );

  const playPartRef = useRef<(part: number, offsetSeconds: number, token: number) => Promise<void>>(
    async () => {},
  );

  const playPart = useCallback(
    async (part: number, offsetSeconds: number, token: number): Promise<void> => {
      applyState({
        status: 'loading',
        partIndex: part,
        currentTimeSeconds: offsetSeconds,
        failedPartIndex: null,
      });
      const cached = await ensurePart(part, token);
      if (!mountedRef.current || token !== tokenRef.current) return;
      if (!cached) {
        const error = partErrorsRef.current.get(part);
        if (isAudioUnavailable(error)) {
          applyState({ status: 'unavailable', partIndex: part, failedPartIndex: null });
        } else {
          applyState({
            status: 'error',
            partIndex: part,
            currentTimeSeconds: offsetSeconds,
            failedPartIndex: part,
          });
        }
        return;
      }

      applyState({
        partCount: cached.partCount,
        partDurationSeconds: cached.durationSeconds,
        partIndex: part,
        currentTimeSeconds: offsetSeconds,
      });

      let audio = audioRef.current;
      if (!audio || audioPartRef.current !== part) {
        destroyCurrentElement();
        audio = audioFactoryRef.current(cached.url);
        audioRef.current = audio;
        audioPartRef.current = part;

        const timeupdate = () => {
          if (!mountedRef.current || token !== tokenRef.current || audioRef.current !== audio) {
            return;
          }
          const currentTime = audio?.currentTime;
          if (typeof currentTime !== 'number' || !Number.isFinite(currentTime)) return;
          applyState({ currentTimeSeconds: currentTime });
        };
        const ended = () => {
          if (!mountedRef.current || token !== tokenRef.current || audioRef.current !== audio) {
            return;
          }
          const current = stateRef.current;
          if (current.partIndex + 1 < current.partCount) {
            void playPartRef.current(current.partIndex + 1, 0, token);
          } else {
            applyState({
              status: 'ended',
              currentTimeSeconds: current.partDurationSeconds,
            });
          }
        };
        const error = () => {
          if (!mountedRef.current || token !== tokenRef.current || audioRef.current !== audio) {
            return;
          }
          const current = stateRef.current;
          if (current.status === 'playing' || current.status === 'loading') {
            applyState({ status: 'error', failedPartIndex: current.partIndex });
          }
        };
        listenersRef.current = { timeupdate, ended, error };
        audio.addEventListener('timeupdate', timeupdate);
        audio.addEventListener('ended', ended);
        audio.addEventListener('error', error);
      }

      try {
        audio.currentTime = offsetSeconds;
      } catch {
        // Some media elements reject seeking before metadata is ready; play from the start.
      }
      const started = await attemptPlay(audio, part, token);
      if (!started || token !== tokenRef.current || !mountedRef.current) return;
      applyState({ status: 'playing', partIndex: part, failedPartIndex: null });
      // Queue the next part before this one ends (FEAT-008 long explanation).
      const count = stateRef.current.partCount;
      if (part + 1 < count) {
        void ensurePart(part + 1, token);
      }
    },
    [applyState, attemptPlay, destroyCurrentElement, ensurePart],
  );

  playPartRef.current = playPart;

  const resumeCurrent = useCallback(async (): Promise<void> => {
    const audio = audioRef.current;
    const part = stateRef.current.partIndex;
    if (!audio || audioPartRef.current !== part) {
      await playPart(part, stateRef.current.currentTimeSeconds, tokenRef.current);
      return;
    }
    const token = tokenRef.current;
    const started = await attemptPlay(audio, part, token);
    if (!started || token !== tokenRef.current || !mountedRef.current) return;
    applyState({ status: 'playing', failedPartIndex: null });
    if (part + 1 < stateRef.current.partCount) {
      void ensurePart(part + 1, token);
    }
  }, [applyState, attemptPlay, ensurePart, playPart]);

  const play = useCallback(async (): Promise<void> => {
    if (!enabled || !authRef.current || !languageRef.current) return;
    const current = stateRef.current;
    const token = tokenRef.current;
    switch (current.status) {
      case 'playing':
      case 'loading':
      case 'unavailable':
        return;
      case 'paused':
        await resumeCurrent();
        return;
      case 'blocked':
        await resumeCurrent();
        return;
      case 'ended':
        await playPart(0, 0, token);
        return;
      case 'error': {
        const failed = current.failedPartIndex ?? current.partIndex;
        evictPart(failed);
        await playPart(failed, failed === current.partIndex ? current.currentTimeSeconds : 0, token);
        return;
      }
      default:
        await playPart(current.partIndex, current.currentTimeSeconds, token);
    }
  }, [enabled, evictPart, playPart, resumeCurrent]);

  const pause = useCallback(() => {
    const audio = audioRef.current;
    const current = stateRef.current;
    if (!audio || current.status !== 'playing') return;
    const currentTime =
      typeof audio.currentTime === 'number' && Number.isFinite(audio.currentTime)
        ? audio.currentTime
        : current.currentTimeSeconds;
    pauseElement(audio);
    applyState({ status: 'paused', currentTimeSeconds: currentTime });
  }, [applyState, pauseElement]);

  const replay = useCallback(async (): Promise<void> => {
    if (!enabled || !authRef.current || !languageRef.current) return;
    await playPart(0, 0, tokenRef.current);
  }, [enabled, playPart]);

  const retry = useCallback(async (): Promise<void> => {
    if (!enabled || !authRef.current || !languageRef.current) return;
    const current = stateRef.current;
    const failed = current.failedPartIndex ?? current.partIndex;
    if (current.status === 'error') {
      evictPart(failed);
      await playPart(failed, failed === current.partIndex ? current.currentTimeSeconds : 0, tokenRef.current);
      return;
    }
    await play();
  }, [enabled, evictPart, play, playPart]);

  const stop = useCallback(() => {
    sessionKeyRef.current = null;
    resetPlayback();
  }, [resetPlayback]);

  return { state, play, pause, replay, retry, stop };
}
