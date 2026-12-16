'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, type RecordingApi } from '@/lib/api/client';
import type { ConsultationAuth, TranscriptSegment } from '@/lib/api/types';

/**
 * Transcript line audio playback through C-014 (FEAT-003, screen 04-consultation-chat).
 *
 * Audio is fetched lazily on the first line tap, kept only in memory as an object URL, and
 * released on unmount, offline transitions, or consultation changes. A 410 maps to the
 * expired-audio notice and never hides the transcript text. Cleanup pauses the element,
 * removes listeners, aborts in-flight loads, and revokes the object URL (NFR-035).
 */

export type TranscriptAudioStatus =
  | 'idle'
  | 'loading'
  | 'ready'
  | 'playing'
  | 'paused'
  | 'ended'
  | 'blocked'
  | 'expired'
  | 'error';

export interface TranscriptAudioState {
  status: TranscriptAudioStatus;
  lineId: string | null;
}

export interface UseTranscriptAudioOptions {
  api: Pick<RecordingApi, 'getRecordingAudio'>;
  consultationId: string;
  auth: ConsultationAuth | null;
  enabled: boolean;
  audioFactory?: (src: string) => HTMLAudioElement;
  createObjectUrl?: (blob: Blob) => string;
  revokeObjectUrl?: (url: string) => void;
}

export interface TranscriptAudioController {
  state: TranscriptAudioState;
  playSegment: (segment: TranscriptSegment) => Promise<void>;
  prepareSegment: (segment: TranscriptSegment) => Promise<void>;
  pause: () => void;
  resume: () => Promise<void>;
  replay: () => Promise<void>;
}

function defaultAudioFactory(src: string): HTMLAudioElement {
  return new Audio(src);
}

function defaultCreateObjectUrl(blob: Blob): string {
  return URL.createObjectURL(blob);
}

function defaultRevokeObjectUrl(url: string): void {
  URL.revokeObjectURL(url);
}

type PlayResult = Promise<void> | void;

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

export function useTranscriptAudio({
  api,
  consultationId,
  auth,
  enabled,
  audioFactory = defaultAudioFactory,
  createObjectUrl = defaultCreateObjectUrl,
  revokeObjectUrl = defaultRevokeObjectUrl,
}: UseTranscriptAudioOptions): TranscriptAudioController {
  const [state, setState] = useState<TranscriptAudioState>({ status: 'idle', lineId: null });
  const stateRef = useRef<TranscriptAudioState>(state);
  stateRef.current = state;

  const apiRef = useRef(api);
  apiRef.current = api;
  const authRef = useRef(auth);
  authRef.current = auth;
  const audioFactoryRef = useRef(audioFactory);
  audioFactoryRef.current = audioFactory;
  const createObjectUrlRef = useRef(createObjectUrl);
  createObjectUrlRef.current = createObjectUrl;
  const revokeObjectUrlRef = useRef(revokeObjectUrl);
  revokeObjectUrlRef.current = revokeObjectUrl;

  const mountedRef = useRef(true);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const objectUrlRef = useRef<string | null>(null);
  const loadAbortRef = useRef<AbortController | null>(null);
  const loadTokenRef = useRef(0);
  const startSecondsRef = useRef(0);
  const endSecondsRef = useRef<number | null>(null);
  const listenersRef = useRef<{
    timeupdate: () => void;
    ended: () => void;
    error: () => void;
  } | null>(null);

  const applyState = useCallback((next: TranscriptAudioState) => {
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

  const destroyAudio = useCallback(() => {
    loadTokenRef.current += 1;
    const controller = loadAbortRef.current;
    loadAbortRef.current = null;
    if (controller) controller.abort();

    const audio = audioRef.current;
    audioRef.current = null;
    if (audio) {
      detachListeners(audio);
      try {
        audio.pause();
      } catch {
        // Pausing a detached element is best effort during cleanup.
      }
      try {
        audio.removeAttribute?.('src');
        audio.load?.();
      } catch {
        // Older media elements may not expose load; cleanup stays best effort.
      }
    }
    const url = objectUrlRef.current;
    objectUrlRef.current = null;
    if (url) {
      try {
        revokeObjectUrlRef.current(url);
      } catch {
        // Object URL revocation is best effort.
      }
    }
  }, [detachListeners]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      destroyAudio();
    };
  }, [destroyAudio]);

  useEffect(() => {
    if (enabled) return;
    destroyAudio();
    applyState({ status: 'idle', lineId: null });
  }, [enabled, destroyAudio, applyState]);

  const startPlayback = useCallback(
    async (audio: HTMLAudioElement, startSeconds: number, token: number): Promise<void> => {
      startSecondsRef.current = startSeconds;
      try {
        audio.currentTime = startSeconds;
      } catch {
        // Some media elements reject seeking before metadata is ready; play from the start.
      }
      let result: PlayResult;
      try {
        result = audio.play();
      } catch {
        if (token === loadTokenRef.current && mountedRef.current) {
          applyState({ status: 'error', lineId: stateRef.current.lineId });
        }
        return;
      }
      if (result && typeof (result as Promise<void>).then === 'function') {
        try {
          await result;
        } catch (error) {
          if (token !== loadTokenRef.current || !mountedRef.current) return;
          if (isAbortError(error)) return;
          if (isNotAllowedError(error)) {
            applyState({ status: 'blocked', lineId: stateRef.current.lineId });
            return;
          }
          applyState({ status: 'error', lineId: stateRef.current.lineId });
          return;
        }
      }
      if (token !== loadTokenRef.current || !mountedRef.current) return;
      applyState({ status: 'playing', lineId: stateRef.current.lineId });
    },
    [applyState],
  );

  const attachListeners = useCallback(
    (audio: HTMLAudioElement) => {
      const timeupdate = () => {
        const lineEnd = endSecondsRef.current;
        if (lineEnd === null) return;
        if (lineEnd > startSecondsRef.current && audio.currentTime >= lineEnd) {
          try {
            audio.pause();
          } catch {
            // Ignore pause errors while stopping at a segment boundary.
          }
          if (mountedRef.current && stateRef.current.status === 'playing') {
            applyState({ status: 'ended', lineId: stateRef.current.lineId });
          }
        }
      };
      const ended = () => {
        if (mountedRef.current && stateRef.current.status === 'playing') {
          applyState({ status: 'ended', lineId: stateRef.current.lineId });
        }
      };
      const error = () => {
        if (!mountedRef.current) return;
        destroyAudio();
        applyState({ status: 'error', lineId: stateRef.current.lineId });
      };
      listenersRef.current = { timeupdate, ended, error };
      audio.addEventListener('timeupdate', timeupdate);
      audio.addEventListener('ended', ended);
      audio.addEventListener('error', error);
    },
    [applyState, destroyAudio],
  );

  const ensureAudio = useCallback(
    async (segment: TranscriptSegment, token: number): Promise<HTMLAudioElement | null> => {
      let audio = audioRef.current;
      if (audio) return audio;
      loadAbortRef.current?.abort();
      const controller = new AbortController();
      loadAbortRef.current = controller;
      try {
        const result = await apiRef.current.getRecordingAudio(consultationId, {
          auth: authRef.current!,
          signal: controller.signal,
        });
        if (!mountedRef.current || token !== loadTokenRef.current) return null;
        const url = createObjectUrlRef.current(result.blob);
        objectUrlRef.current = url;
        audio = audioFactoryRef.current(url);
        audioRef.current = audio;
        attachListeners(audio);
        return audio;
      } catch (error) {
        if (!mountedRef.current || token !== loadTokenRef.current) return null;
        if (isAbortError(error)) return null;
        if (error instanceof ApiError && error.status === 410) {
          applyState({ status: 'expired', lineId: segment.id });
          return null;
        }
        applyState({ status: 'error', lineId: segment.id });
        return null;
      }
    },
    [applyState, attachListeners, consultationId],
  );

  const playSegment = useCallback(
    async (segment: TranscriptSegment): Promise<void> => {
      if (!enabled || !authRef.current) return;
      const current = stateRef.current;
      if (current.status === 'expired') {
        applyState({ status: 'expired', lineId: segment.id });
        return;
      }

      endSecondsRef.current = segment.endSeconds;
      applyState({ status: 'loading', lineId: segment.id });
      const token = loadTokenRef.current + 1;
      loadTokenRef.current = token;
      const audio = await ensureAudio(segment, token);
      if (!audio) return;

      endSecondsRef.current = segment.endSeconds;
      await startPlayback(audio, segment.startSeconds, token);
    },
    [applyState, ensureAudio, enabled, startPlayback],
  );

  const prepareSegment = useCallback(
    async (segment: TranscriptSegment): Promise<void> => {
      if (!enabled || !authRef.current) return;
      const current = stateRef.current;
      if (current.status === 'expired') {
        applyState({ status: 'expired', lineId: segment.id });
        return;
      }

      endSecondsRef.current = segment.endSeconds;
      startSecondsRef.current = segment.startSeconds;
      applyState({ status: 'loading', lineId: segment.id });
      const token = loadTokenRef.current + 1;
      loadTokenRef.current = token;
      const audio = await ensureAudio(segment, token);
      if (!audio) return;
      try {
        audio.pause();
      } catch {
        // Pausing before evidence playback starts is best effort.
      }
      try {
        audio.currentTime = segment.startSeconds;
      } catch {
        // Seeking before metadata is ready falls back to playback start.
      }
      if (token !== loadTokenRef.current || !mountedRef.current) return;
      applyState({ status: 'ready', lineId: segment.id });
    },
    [applyState, ensureAudio, enabled],
  );

  const pause = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) return;
    try {
      audio.pause();
    } catch {
      return;
    }
    if (stateRef.current.lineId) {
      applyState({ status: 'paused', lineId: stateRef.current.lineId });
    }
  }, [applyState]);

  const resume = useCallback(async (): Promise<void> => {
    const audio = audioRef.current;
    const lineId = stateRef.current.lineId;
    if (!audio || !lineId) return;
    const token = loadTokenRef.current;
    if (
      stateRef.current.status === 'ended' ||
      stateRef.current.status === 'blocked' ||
      stateRef.current.status === 'ready'
    ) {
      await startPlayback(audio, startSecondsRef.current, token);
      return;
    }
    applyState({ status: 'loading', lineId });
    await startPlayback(audio, audio.currentTime, token);
  }, [applyState, startPlayback]);

  const replay = useCallback(async (): Promise<void> => {
    const audio = audioRef.current;
    const lineId = stateRef.current.lineId;
    if (!audio || !lineId) return;
    const token = loadTokenRef.current;
    applyState({ status: 'loading', lineId });
    await startPlayback(audio, startSecondsRef.current, token);
  }, [applyState, startPlayback]);

  return { state, playSegment, prepareSegment, pause, resume, replay };
}
