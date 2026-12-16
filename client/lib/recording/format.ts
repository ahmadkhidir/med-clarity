import { MAX_RECORDING_SECONDS } from './constants';

/** Formats whole seconds as `mm:ss`, clamped to the 10-minute contract cap. */
export function formatRecordingClock(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return '00:00';
  const whole = Math.min(MAX_RECORDING_SECONDS, Math.floor(seconds));
  const minutes = Math.floor(whole / 60);
  const remainder = whole % 60;
  return `${String(minutes).padStart(2, '0')}:${String(remainder).padStart(2, '0')}`;
}

/** Formats the live timer as `mm:ss / 10:00` (screen 03-record). */
export function formatRecordingTimer(seconds: number): string {
  return `${formatRecordingClock(seconds)} / ${formatRecordingClock(MAX_RECORDING_SECONDS)}`;
}
