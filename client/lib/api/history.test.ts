import { describe, expect, it, vi } from 'vitest';
import { ApiError, MedClarityApiClient } from './client';
import type { ConsultationListItem } from './types';

/**
 * History contracts C-005 and C-007 (FEAT-011): listing travels in `X-Session-Key` only,
 * deletion with session authorization omits the bearer so the server resolves owning-session
 * access, and malformed list payloads are rejected instead of trusted.
 */

function jsonResponse(status: number, body: unknown): Response {
  return new Response(body === null ? '' : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const listItem: ConsultationListItem = {
  id: 'consult-1',
  status: 'ready',
  createdAt: '2026-12-14T10:00:00Z',
  followUpDate: '2026-12-28',
  retentionExpiresAt: '2026-12-28T10:00:00Z',
  medicines: ['Amlodipine 5 mg'],
};

const deletedConsultation = {
  id: 'consult-1',
  status: 'deleted',
  createdAt: '2026-12-14T10:00:00Z',
  updatedAt: '2026-12-15T10:00:00Z',
  followUpDate: '2026-12-28',
  retentionExpiresAt: '2026-12-28T10:00:00Z',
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

describe('MedClarity API client history contracts (C-005, C-007)', () => {
  it('lists saved consultations for the session key only (C-005)', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { consultations: [listItem] }),
    ) as unknown as typeof fetch;
    const result = await makeClient(fetchImpl).listConsultations('session-key-1');

    expect(result).toEqual({ consultations: [listItem] });
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations');
    expect(init.method).toBe('GET');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('rejects a list row without a medicines array as an invalid response', async () => {
    const withoutMedicines = { ...listItem, medicines: undefined };
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { consultations: [withoutMedicines] }),
    ) as unknown as typeof fetch;

    await expect(makeClient(fetchImpl).listConsultations('session-key-1')).rejects.toMatchObject({
      kind: 'invalid-response',
    });
  });

  it('rejects a list row with an unknown status as an invalid response', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { consultations: [{ ...listItem, status: 'archived' }] }),
    ) as unknown as typeof fetch;

    await expect(makeClient(fetchImpl).listConsultations('session-key-1')).rejects.toMatchObject({
      kind: 'invalid-response',
    });
  });

  it('surfaces a 401 list failure as an HTTP error', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(401, {
        error: { code: 'unauthorized', message: 'Unauthorized.', correlationId: 'corr-123' },
      }),
    ) as unknown as typeof fetch;

    await expect(makeClient(fetchImpl).listConsultations('bad-key')).rejects.toBeInstanceOf(
      ApiError,
    );
    await expect(makeClient(fetchImpl).listConsultations('bad-key')).rejects.toMatchObject({
      kind: 'http',
      status: 401,
    });
  });

  it('deletes with session authorization and no bearer token (C-007)', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, deletedConsultation),
    ) as unknown as typeof fetch;
    const result = await makeClient(fetchImpl).deleteConsultation('consult-1', {
      sessionKey: 'session-key-1',
    });

    expect(result.status).toBe('deleted');
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult-1/content');
    expect(init.method).toBe('DELETE');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('keeps the bearer token when one is presented for deletion (C-007)', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, deletedConsultation),
    ) as unknown as typeof fetch;
    await makeClient(fetchImpl).deleteConsultation('consult-1', {
      accessToken: 'signed-token-1',
      sessionKey: 'session-key-1',
    });

    const [, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      Authorization: 'Bearer signed-token-1',
      'X-Session-Key': 'session-key-1',
    });
  });
});