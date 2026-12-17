import { describe, expect, it, vi } from 'vitest';
import { ApiError, MedClarityApiClient } from './client';
import type { Preference, SavePreferencesInput } from './types';

/**
 * Preferences contracts C-002 and C-003 (FEAT-001, FEAT-012): the session key travels in
 * `X-Session-Key`, the C-003 body carries every editable field, and malformed preference
 * payloads are rejected as invalid responses instead of being trusted.
 */

function jsonResponse(status: number, body: unknown): Response {
  return new Response(body === null ? '' : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const preference: Preference = {
  id: 'pref-1',
  sessionKey: 'session-key-1',
  language: 'yo',
  textSize: 'large',
  highContrast: true,
  autoplay: false,
  reduceMotion: true,
  updatedAt: '2026-12-15T10:00:00Z',
};

const saveInput: SavePreferencesInput = {
  language: 'ha',
  textSize: 'default',
  highContrast: false,
  autoplay: false,
  reduceMotion: false,
};

function makeClient(fetchImpl: typeof fetch) {
  return new MedClarityApiClient({
    baseUrl: 'http://api.test/',
    fetchImpl,
    createCorrelationId: () => 'corr-123',
  });
}

function headersOf(init: RequestInit | undefined): Record<string, string> {
  return (init?.headers ?? {}) as Record<string, string>;
}

describe('MedClarity API client preference contracts (C-002, C-003)', () => {
  it('reads no saved preference on a first visit with the session key (C-002)', async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(200, { preference: null })) as unknown as typeof fetch;
    const result = await makeClient(fetchImpl).getPreferences('session-key-1');

    expect(result).toEqual({ preference: null });
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/preferences');
    expect(init.method).toBe('GET');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('reads the saved preference for the session (C-002)', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { preference }),
    ) as unknown as typeof fetch;

    const result = await makeClient(fetchImpl).getPreferences('session-key-1');

    expect(result.preference).toEqual(preference);
  });

  it('rejects a preference with an unsupported language as an invalid response (C-002)', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { preference: { ...preference, language: 'fr' } }),
    ) as unknown as typeof fetch;

    await expect(makeClient(fetchImpl).getPreferences('session-key-1')).rejects.toMatchObject({
      kind: 'invalid-response',
      retryable: true,
    } satisfies Partial<ApiError>);
  });

  it('surfaces a server error envelope when preferences cannot load (C-002)', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(500, {
        error: { code: 'server_error', message: 'Preferences failed.', correlationId: 'corr-9' },
      }),
    ) as unknown as typeof fetch;

    await expect(makeClient(fetchImpl).getPreferences('session-key-1')).rejects.toMatchObject({
      kind: 'http',
      status: 500,
      code: 'server_error',
      message: 'Preferences failed.',
    });
  });

  it('saves every editable preference field with the session key (C-003)', async () => {
    const saved: Preference = { ...preference, ...saveInput };
    const fetchImpl = vi.fn(async () => jsonResponse(200, saved)) as unknown as typeof fetch;

    const result = await makeClient(fetchImpl).savePreferences('session-key-1', saveInput);

    expect(result).toEqual(saved);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/preferences/current');
    expect(init.method).toBe('PUT');
    expect(JSON.parse(init.body as string)).toEqual(saveInput);
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      'X-Session-Key': 'session-key-1',
      'Content-Type': 'application/json',
    });
  });

  it('rejects an out-of-contract save locally without calling the server (C-003)', async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(200, preference)) as unknown as typeof fetch;

    await expect(
      makeClient(fetchImpl).savePreferences('session-key-1', {
        ...saveInput,
        language: 'fr' as SavePreferencesInput['language'],
      }),
    ).rejects.toMatchObject({ status: 422, code: 'invalid_preference', retryable: false });
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it('maps a network failure on save to a retryable network error (C-003)', async () => {
    const fetchImpl = vi.fn(async () => {
      throw new TypeError('Failed to fetch');
    }) as unknown as typeof fetch;

    await expect(
      makeClient(fetchImpl).savePreferences('session-key-1', saveInput),
    ).rejects.toMatchObject({ kind: 'network', retryable: true });
  });
});