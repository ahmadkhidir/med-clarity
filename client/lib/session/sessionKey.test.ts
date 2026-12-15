import { describe, expect, it } from 'vitest';
import {
  SESSION_KEY_STORAGE_KEY,
  generateSessionKey,
  getOrCreateSessionKey,
  isValidSessionKey,
  type SessionKeyStorage,
} from './sessionKey';

function memoryStorage(initial: Record<string, string> = {}): SessionKeyStorage {
  const values = new Map(Object.entries(initial));
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => {
      values.set(key, value);
    },
  };
}

describe('browser session key (NFR-015)', () => {
  it('generates opaque URL-safe keys with sufficient entropy and no whitespace', () => {
    const first = generateSessionKey();
    const second = generateSessionKey();
    expect(first).not.toBe(second);
    expect(first.length).toBeGreaterThanOrEqual(40);
    expect(isValidSessionKey(first)).toBe(true);
    expect(/^[A-Za-z0-9_-]+$/.test(first)).toBe(true);
  });

  it('creates the key once on first visit and reuses the stored value', () => {
    const storage = memoryStorage();
    const first = getOrCreateSessionKey(storage);
    const second = getOrCreateSessionKey(storage);
    expect(second).toBe(first);
    expect(storage.getItem(SESSION_KEY_STORAGE_KEY)).toBe(first);
  });

  it('reuses an existing valid stored key', () => {
    const storage = memoryStorage({ [SESSION_KEY_STORAGE_KEY]: 'existing-session-key' });
    expect(getOrCreateSessionKey(storage)).toBe('existing-session-key');
  });

  it('replaces a malformed stored key and keeps working when storage throws', () => {
    const malformed = memoryStorage({ [SESSION_KEY_STORAGE_KEY]: 'contains whitespace' });
    const generated = getOrCreateSessionKey(malformed);
    expect(isValidSessionKey(generated)).toBe(true);
    expect(malformed.getItem(SESSION_KEY_STORAGE_KEY)).toBe(generated);

    const blocked: SessionKeyStorage = {
      getItem: () => {
        throw new Error('blocked');
      },
      setItem: () => {
        throw new Error('blocked');
      },
    };
    const fallback = getOrCreateSessionKey(blocked);
    expect(isValidSessionKey(fallback)).toBe(true);
    expect(getOrCreateSessionKey(null)).toBe(fallback);
  });
});
