import { normalizeAudioMimeType } from './validation';

const AUDIO_METADATA_TIMEOUT_MS = 5000;
const WAV_HEADER_PREFIX_BYTES = 1024;

/**
 * Reads the duration of a selected audio file for the three-second check and the C-012
 * duration field. Standard PCM WAV headers are parsed directly so uploads stay deterministic;
 * other formats use the browser's audio metadata loader. Returns null when unknown.
 */
export async function readAudioDuration(file: Blob): Promise<number | null> {
  if (normalizeAudioMimeType(file.type) === 'audio/wav') {
    const wavDuration = await readWavDuration(file);
    if (wavDuration !== null) return wavDuration;
  }
  return readWithAudioElement(file);
}

export function parseWavDuration(buffer: ArrayBuffer): number | null {
  if (buffer.byteLength < 12) return null;
  const view = new DataView(buffer);
  const tag = (offset: number) =>
    String.fromCharCode(view.getUint8(offset), view.getUint8(offset + 1), view.getUint8(offset + 2), view.getUint8(offset + 3));
  if (tag(0) !== 'RIFF' || tag(8) !== 'WAVE') return null;

  let byteRate: number | null = null;
  let dataSize: number | null = null;
  let offset = 12;
  while (offset + 8 <= view.byteLength) {
    const chunkId = tag(offset);
    const chunkSize = view.getUint32(offset + 4, true);
    if (chunkId === 'fmt ' && offset + 16 <= view.byteLength) {
      byteRate = view.getUint32(offset + 16, true);
    }
    if (chunkId === 'data') {
      dataSize = chunkSize;
      break;
    }
    offset += 8 + chunkSize + (chunkSize % 2);
  }
  if (!byteRate || byteRate <= 0 || dataSize === null) return null;
  return dataSize / byteRate;
}

async function readWavDuration(file: Blob): Promise<number | null> {
  try {
    const prefix = await file.slice(0, WAV_HEADER_PREFIX_BYTES).arrayBuffer();
    return parseWavDuration(prefix);
  } catch {
    return null;
  }
}

function readWithAudioElement(file: Blob): Promise<number | null> {
  if (
    typeof Audio === 'undefined' ||
    typeof URL === 'undefined' ||
    typeof URL.createObjectURL !== 'function'
  ) {
    return Promise.resolve(null);
  }

  let objectUrl: string;
  try {
    objectUrl = URL.createObjectURL(file);
  } catch {
    return Promise.resolve(null);
  }

  return new Promise((resolve) => {
    let settled = false;
    const audio = new Audio();
    const finish = (duration: number | null) => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      audio.onloadedmetadata = null;
      audio.onerror = null;
      try {
        URL.revokeObjectURL(objectUrl);
      } catch {
        // Revoking is best effort after the metadata probe settles.
      }
      resolve(duration);
    };
    const timer = window.setTimeout(() => finish(null), AUDIO_METADATA_TIMEOUT_MS);
    audio.preload = 'metadata';
    audio.onloadedmetadata = () => {
      const duration = audio.duration;
      finish(Number.isFinite(duration) && duration >= 0 ? duration : null);
    };
    audio.onerror = () => finish(null);
    audio.src = objectUrl;
  });
}
