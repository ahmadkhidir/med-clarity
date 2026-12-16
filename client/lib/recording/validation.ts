import type { AcceptedAudioMimeType } from '@/lib/api/types';
import {
  ACCEPTED_AUDIO_MIME_TYPES,
  MAX_RECORDING_SECONDS,
  MAX_RECORDING_SIZE_BYTES,
  MIN_RECORDING_SECONDS,
} from './constants';

/**
 * Pure recording validation and normalization helpers (FEAT-002, NFR-020, C-012).
 * Unsupported MIME, oversized files, and clips under three seconds are caught before upload;
 * content checks (no speech, over ten minutes, unsupported content) stay with the server.
 */

export interface UploadFileCandidate {
  type: string;
  size: number;
}

export type UploadFileValidation =
  | { ok: true; mimeType: AcceptedAudioMimeType }
  | { ok: false; reason: 'unsupported_format' | 'file_too_large' };

export function normalizeAudioMimeType(
  mimeType: string | null | undefined,
): AcceptedAudioMimeType | null {
  if (!mimeType) return null;
  const base = mimeType.split(';')[0]?.trim().toLowerCase() ?? '';
  return (ACCEPTED_AUDIO_MIME_TYPES as readonly string[]).includes(base)
    ? (base as AcceptedAudioMimeType)
    : null;
}

export function validateUploadFile(file: UploadFileCandidate): UploadFileValidation {
  const mimeType = normalizeAudioMimeType(file.type);
  if (!mimeType) return { ok: false, reason: 'unsupported_format' };
  if (file.size > MAX_RECORDING_SIZE_BYTES) return { ok: false, reason: 'file_too_large' };
  return { ok: true, mimeType };
}

export function isTooShort(durationSeconds: number): boolean {
  return durationSeconds < MIN_RECORDING_SECONDS;
}

/**
 * The C-012 request field references Recording.durationSeconds (maximum 600). A longer upload
 * is still sent so the server can store a rejected Recording with reason `too_long`; the
 * transport value is capped to stay within the contract schema.
 */
export function clampDurationForUpload(durationSeconds: number | null | undefined): number {
  if (
    typeof durationSeconds !== 'number' ||
    !Number.isFinite(durationSeconds) ||
    durationSeconds <= 0
  ) {
    return 0;
  }
  return Math.min(MAX_RECORDING_SECONDS, Math.round(durationSeconds));
}

export interface RecorderMimeChoice {
  recorderMimeType: string;
  uploadMimeType: AcceptedAudioMimeType;
}

/**
 * Picks the first MediaRecorder MIME type the browser supports and maps it to one of the four
 * contract MIME types. Codec parameters never leak into the multipart `mimeType` field.
 */
export function chooseRecorderMimeType(
  isTypeSupported: (mimeType: string) => boolean,
): RecorderMimeChoice | null {
  const candidates: readonly RecorderMimeChoice[] = [
    { recorderMimeType: 'audio/webm;codecs=opus', uploadMimeType: 'audio/webm' },
    { recorderMimeType: 'audio/webm', uploadMimeType: 'audio/webm' },
    { recorderMimeType: 'audio/mp4;codecs=mp4a.40.2', uploadMimeType: 'audio/mp4' },
    { recorderMimeType: 'audio/mp4', uploadMimeType: 'audio/mp4' },
  ];
  return candidates.find((candidate) => isTypeSupported(candidate.recorderMimeType)) ?? null;
}

export function recordingFilenameForMime(mimeType: AcceptedAudioMimeType): string {
  switch (mimeType) {
    case 'audio/webm':
      return 'consultation.webm';
    case 'audio/mp4':
      return 'consultation.m4a';
    case 'audio/mpeg':
      return 'consultation.mp3';
    case 'audio/wav':
      return 'consultation.wav';
  }
}
