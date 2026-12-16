import { describe, expect, it } from 'vitest';
import { MAX_RECORDING_SIZE_BYTES } from './constants';
import {
  chooseRecorderMimeType,
  clampDurationForUpload,
  isTooShort,
  normalizeAudioMimeType,
  recordingFilenameForMime,
  validateUploadFile,
} from './validation';
import { parseWavDuration } from './audioDuration';
import { formatRecordingClock, formatRecordingTimer } from './format';

function wavBuffer(dataBytes: number, sampleRate = 8000, channels = 1, bits = 8): ArrayBuffer {
  const byteRate = sampleRate * channels * (bits / 8);
  const buffer = new ArrayBuffer(44 + dataBytes);
  const view = new DataView(buffer);
  const write = (offset: number, text: string) => {
    for (let index = 0; index < text.length; index += 1) {
      view.setUint8(offset + index, text.charCodeAt(index));
    }
  };
  write(0, 'RIFF');
  view.setUint32(4, 36 + dataBytes, true);
  write(8, 'WAVE');
  write(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, channels, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, byteRate, true);
  view.setUint16(32, channels * (bits / 8), true);
  view.setUint16(34, bits, true);
  write(36, 'data');
  view.setUint32(40, dataBytes, true);
  return buffer;
}

describe('recording validation and formatting (FEAT-002, NFR-020, C-012)', () => {
  it('normalizes contract MIME types and rejects unsupported ones', () => {
    expect(normalizeAudioMimeType('AUDIO/WEBM')).toBe('audio/webm');
    expect(normalizeAudioMimeType('audio/webm;codecs=opus')).toBe('audio/webm');
    expect(normalizeAudioMimeType('audio/mp4')).toBe('audio/mp4');
    expect(normalizeAudioMimeType('audio/mpeg')).toBe('audio/mpeg');
    expect(normalizeAudioMimeType('audio/wav')).toBe('audio/wav');
    expect(normalizeAudioMimeType('audio/ogg')).toBeNull();
    expect(normalizeAudioMimeType('')).toBeNull();
    expect(normalizeAudioMimeType(null)).toBeNull();
  });

  it('validates upload MIME type and the 25 MB size boundary', () => {
    expect(validateUploadFile({ type: 'audio/mpeg', size: 10 })).toEqual({
      ok: true,
      mimeType: 'audio/mpeg',
    });
    expect(
      validateUploadFile({ type: 'audio/wav; codecs=1', size: MAX_RECORDING_SIZE_BYTES }),
    ).toEqual({ ok: true, mimeType: 'audio/wav' });
    expect(
      validateUploadFile({ type: 'audio/wav', size: MAX_RECORDING_SIZE_BYTES + 1 }),
    ).toEqual({ ok: false, reason: 'file_too_large' });
    expect(validateUploadFile({ type: 'audio/ogg', size: 10 })).toEqual({
      ok: false,
      reason: 'unsupported_format',
    });
  });

  it('applies the three-second minimum and ten-minute transport cap', () => {
    expect(isTooShort(2.99)).toBe(true);
    expect(isTooShort(3)).toBe(false);
    expect(clampDurationForUpload(null)).toBe(0);
    expect(clampDurationForUpload(-1)).toBe(0);
    expect(clampDurationForUpload(Number.NaN)).toBe(0);
    expect(clampDurationForUpload(4.4)).toBe(4);
    expect(clampDurationForUpload(599.6)).toBe(600);
    expect(clampDurationForUpload(900)).toBe(600);
  });

  it('chooses the first supported MediaRecorder type and maps it to a contract MIME type', () => {
    expect(chooseRecorderMimeType(() => true)).toEqual({
      recorderMimeType: 'audio/webm;codecs=opus',
      uploadMimeType: 'audio/webm',
    });
    expect(
      chooseRecorderMimeType((mimeType) => mimeType === 'audio/mp4'),
    ).toEqual({ recorderMimeType: 'audio/mp4', uploadMimeType: 'audio/mp4' });
    expect(chooseRecorderMimeType(() => false)).toBeNull();
    expect(recordingFilenameForMime('audio/webm')).toBe('consultation.webm');
    expect(recordingFilenameForMime('audio/mp4')).toBe('consultation.m4a');
    expect(recordingFilenameForMime('audio/mpeg')).toBe('consultation.mp3');
    expect(recordingFilenameForMime('audio/wav')).toBe('consultation.wav');
  });

  it('formats the timer and clamps at ten minutes', () => {
    expect(formatRecordingClock(0)).toBe('00:00');
    expect(formatRecordingClock(-4)).toBe('00:00');
    expect(formatRecordingClock(Number.NaN)).toBe('00:00');
    expect(formatRecordingClock(59)).toBe('00:59');
    expect(formatRecordingClock(60)).toBe('01:00');
    expect(formatRecordingClock(599)).toBe('09:59');
    expect(formatRecordingClock(600)).toBe('10:00');
    expect(formatRecordingClock(900)).toBe('10:00');
    expect(formatRecordingTimer(600)).toBe('10:00 / 10:00');
    expect(formatRecordingTimer(0)).toBe('00:00 / 10:00');
  });

  it('reads duration from a standard PCM WAV header', () => {
    expect(parseWavDuration(wavBuffer(32000))).toBe(4);
    expect(parseWavDuration(wavBuffer(0))).toBe(0);
    expect(parseWavDuration(new ArrayBuffer(8))).toBeNull();
    expect(parseWavDuration(wavBuffer(32000).slice(0, 20))).toBeNull();
  });
});
