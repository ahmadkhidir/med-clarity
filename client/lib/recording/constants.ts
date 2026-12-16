import type { AcceptedAudioMimeType, RecordingRejectionReason } from '@/lib/api/types';

/**
 * Recording capture limits and accepted formats from FEAT-002, NFR-020, and C-012.
 * The contract is the source of truth for MIME types, duration, and byte size.
 */

export const MAX_RECORDING_SECONDS = 600;
export const MIN_RECORDING_SECONDS = 3;
export const MAX_RECORDING_SIZE_BYTES = 26214400;

export const ACCEPTED_AUDIO_MIME_TYPES: readonly AcceptedAudioMimeType[] = [
  'audio/webm',
  'audio/mp4',
  'audio/mpeg',
  'audio/wav',
];

export const ACCEPTED_UPLOAD_FORMATS_LABEL = 'MP3, M4A, WAV, or WebM';

/** `accept` attribute for the upload input: contract MIME types plus familiar extensions. */
export const ACCEPTED_UPLOAD_ACCEPT_ATTRIBUTE =
  '.mp3,.m4a,.wav,.webm,audio/webm,audio/mp4,audio/mpeg,audio/wav';

/** Rejection reasons the C-012 Recording can carry. */
export const CONTRACT_REJECTION_REASONS: readonly RecordingRejectionReason[] = [
  'microphone_denied',
  'no_speech',
  'too_long',
  'unsupported_format',
  'upload_failed',
];
