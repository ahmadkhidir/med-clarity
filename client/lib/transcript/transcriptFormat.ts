import type { TranscriptSegment } from '@/lib/api/types';
import { CHAT_SPEAKER_LABELS } from './transcriptCopy';

/**
 * Formatting helpers for the Consultation Chat transcript view (FEAT-003, screen
 * 04-consultation-chat).
 */

/** Formats a transcript offset as `mm:ss`, clamped to the contract's 0-600 second range. */
export function formatTranscriptTimestamp(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return '00:00';
  const whole = Math.min(600, Math.floor(seconds));
  const minutes = Math.floor(whole / 60);
  const remainder = whole % 60;
  return `${String(minutes).padStart(2, '0')}:${String(remainder).padStart(2, '0')}`;
}

/** Formats a recording duration as `6 min 12 sec` for the consultation subheader. */
export function formatRecordingDuration(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return '0 sec';
  const whole = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(whole / 60);
  const remainder = whole % 60;
  if (minutes === 0) return `${remainder} sec`;
  if (remainder === 0) return `${minutes} min`;
  return `${minutes} min ${remainder} sec`;
}

/** Formats a consultation timestamp for the subheader using locale APIs (branding.md). */
export function formatConsultationDate(iso: string): string | null {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  try {
    return new Intl.DateTimeFormat('en-NG', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    }).format(date);
  } catch {
    return null;
  }
}

export function speakerLabel(segment: Pick<TranscriptSegment, 'speaker'>): string {
  return CHAT_SPEAKER_LABELS[segment.speaker];
}

/** Builds the subheader caption shown beside the consultation title. */
export function consultationCaption(
  createdAt: string | null | undefined,
  durationSeconds: number | null | undefined,
): string {
  const parts: string[] = [];
  if (createdAt) {
    const dateLabel = formatConsultationDate(createdAt);
    if (dateLabel) parts.push(dateLabel);
  }
  if (typeof durationSeconds === 'number' && Number.isFinite(durationSeconds)) {
    parts.push(formatRecordingDuration(durationSeconds));
  }
  return parts.join(' · ');
}
