/**
 * Browser-generated opaque session key for session-scoped contracts (NFR-015, C-002-C-005).
 *
 * The key is generated once with Web Crypto, stored in localStorage so the same browser
 * session owns its preferences and consultations, and sent as `X-Session-Key`. It never
 * leaves the client except in that transport header. Anchors: NFR-015, NFR-021, C-004.
 */

export const SESSION_KEY_STORAGE_KEY = 'medclarity.sessionKey';
const SESSION_KEY_BYTES = 32;
const BASE64_URL = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';

let memoryFallbackKey: string | null = null;

export type SessionKeyStorage = Pick<Storage, 'getItem' | 'setItem'>;

function encodeBase64Url(bytes: Uint8Array): string {
  let output = '';
  for (let index = 0; index < bytes.length; index += 3) {
    const first = bytes[index] ?? 0;
    const second = bytes[index + 1] ?? 0;
    const third = bytes[index + 2] ?? 0;
    const triplet = (first << 16) | (second << 8) | third;
    output += BASE64_URL[(triplet >> 18) & 63];
    output += BASE64_URL[(triplet >> 12) & 63];
    if (index + 1 < bytes.length) output += BASE64_URL[(triplet >> 6) & 63];
    if (index + 2 < bytes.length) output += BASE64_URL[triplet & 63];
  }
  return output;
}

export function isValidSessionKey(value: string | null | undefined): value is string {
  if (typeof value !== 'string') return false;
  if (value.length < 1 || value.length > 128) return false;
  return !/\s/.test(value);
}

/** Generates an opaque base64url session key (43 characters, 256 bits of entropy). */
export function generateSessionKey(): string {
  const cryptoApi = globalThis.crypto;
  if (!cryptoApi || typeof cryptoApi.getRandomValues !== 'function') {
    throw new Error('Web Crypto is required to generate a session key.');
  }
  const bytes = new Uint8Array(SESSION_KEY_BYTES);
  cryptoApi.getRandomValues(bytes);
  return encodeBase64Url(bytes);
}

function defaultStorage(): SessionKeyStorage | null {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

/**
 * Returns the stored session key or creates and stores one on first visit.
 * Storage failures never fall back to a predictable value; an in-memory opaque key is used
 * for the lifetime of the page instead.
 */
export function getOrCreateSessionKey(storage?: SessionKeyStorage | null): string {
  const store = storage === undefined ? defaultStorage() : storage;
  let storageReadable = false;
  if (store) {
    try {
      const existing = store.getItem(SESSION_KEY_STORAGE_KEY);
      storageReadable = true;
      if (isValidSessionKey(existing)) return existing;
    } catch {
      // Storage may be blocked by privacy settings; fall through to the memory fallback.
    }
  }
  if (!store || !storageReadable) {
    if (memoryFallbackKey && isValidSessionKey(memoryFallbackKey)) {
      return memoryFallbackKey;
    }
    const generated = generateSessionKey();
    memoryFallbackKey = generated;
    return generated;
  }
  const generated = generateSessionKey();
  memoryFallbackKey = generated;
  try {
    store.setItem(SESSION_KEY_STORAGE_KEY, generated);
  } catch {
    // Keep the in-memory key when persistence is unavailable.
  }
  return generated;
}
