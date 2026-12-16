import { describe, expect, it, vi } from 'vitest';
import { ApiError, MedClarityApiClient } from './client';
import type { GetVisitSummaryResponse, SummaryItem, SummarySource, VisitSummary } from './types';

/**
 * Contract tests for the visit summary client methods (C-017 get, C-028 retry, FEAT-004).
 */

const consultation = {
  id: 'consult-1',
  status: 'processing' as const,
  createdAt: '2026-12-16T10:00:00Z',
  updatedAt: '2026-12-16T10:05:00Z',
  followUpDate: null,
  retentionExpiresAt: '2026-12-30T10:00:00Z',
};

const summary: VisitSummary = {
  id: 'summary-1',
  consultationId: 'consult-1',
  status: 'ready',
  createdAt: '2026-12-16T10:06:00Z',
  updatedAt: '2026-12-16T10:06:00Z',
};

const source: SummarySource = {
  id: 'source-1',
  summaryItemId: 'item-1',
  segmentId: 'seg-1',
  quote: 'Take one tablet after breakfast.',
};

const item: SummaryItem = {
  id: 'item-1',
  summaryId: 'summary-1',
  section: 'medicines',
  text: 'Norvasc',
  position: 0,
  flags: ['unconfirmed_dose', 'similar_medicine_name'],
  genericName: 'Amlodipine',
  createdAt: '2026-12-16T10:06:00Z',
};

const summaryResponse: GetVisitSummaryResponse = {
  summary,
  items: [{ ...item, sources: [source] }],
};

function jsonResponse(status: number, body: unknown): Response {
  return new Response(body === null ? '' : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function makeClient(fetchImpl: typeof fetch) {
  return new MedClarityApiClient({
    baseUrl: 'http://api.test/',
    fetchImpl,
    createCorrelationId: () => 'corr-summary',
  });
}

function headersOf(init: RequestInit | undefined): Record<string, string> {
  return (init?.headers ?? {}) as Record<string, string>;
}

describe('MedClarity API client visit summary contracts (C-017, C-028, FEAT-004)', () => {
  it('reads C-017 with bearer, session, and correlation headers and parses flags and sources', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, summaryResponse),
    ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const result = await client.getVisitSummary('consult/1', {
      auth: { accessToken: 'signed-token', sessionKey: 'session-key-1' },
    });

    expect(result).toEqual(summaryResponse);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult%2F1/summary');
    expect(init.method).toBe('GET');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-summary',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('accepts an empty ready summary (no clinician instructions)', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { summary, items: [] }),
    ) as unknown as typeof fetch;

    const result = await makeClient(fetchImpl).getVisitSummary('consult-1', {
      auth: { accessToken: 'signed-token' },
    });

    expect(result.summary.status).toBe('ready');
    expect(result.items).toEqual([]);
  });

  it('rejects C-017 responses that violate the contract schema', async () => {
    const invalidBodies: unknown[] = [
      { summary, items: [{ ...item, section: 'unknown', sources: [source] }] },
      { summary, items: [{ ...item, flags: ['unconfirmed_dose', 'unconfirmed_dose'], sources: [source] }] },
      { summary, items: [{ ...item, flags: ['invented_flag'], sources: [source] }] },
      { summary, items: [{ ...item, position: -1, sources: [source] }] },
      { summary, items: [{ ...item, sources: [{ ...source, quote: 'x'.repeat(2001) }] }] },
      { summary, items: [{ ...item, sources: [{ ...source, quote: 42 }] }] },
      { summary: { ...summary, status: 'pending' }, items: 'not-an-array' },
      { summary: { ...summary, status: 'unknown' }, items: [] },
      null,
    ];

    for (const body of invalidBodies) {
      const fetchImpl = vi.fn(async () => jsonResponse(200, body)) as unknown as typeof fetch;
      const failure = await makeClient(fetchImpl)
        .getVisitSummary('consult-1', { auth: { accessToken: 'signed-token' } })
        .catch((error: unknown) => error);
      expect(failure).toBeInstanceOf(ApiError);
      expect(failure).toMatchObject({ kind: 'invalid-response', retryable: true });
    }
  });

  it('maps C-017 409 pending/failed and 410 expired responses with code and retryable', async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse(409, {
          error: {
            code: 'summary_pending',
            message: 'Visit summary is not ready.',
            correlationId: 'corr-pending',
            retryable: true,
          },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse(410, {
          error: {
            code: 'consultation_expired',
            message: 'Expired.',
            correlationId: 'corr-gone',
            retryable: false,
          },
        }),
      ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const pending = await client
      .getVisitSummary('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);
    expect(pending).toBeInstanceOf(ApiError);
    expect(pending).toMatchObject({
      status: 409,
      code: 'summary_pending',
      correlationId: 'corr-pending',
      retryable: true,
    });

    const expired = await client
      .getVisitSummary('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);
    expect(expired).toBeInstanceOf(ApiError);
    expect(expired).toMatchObject({
      status: 410,
      code: 'consultation_expired',
      correlationId: 'corr-gone',
      retryable: false,
    });
  });

  it('posts C-028 retry with auth headers and parses the returned processing consultation', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(202, consultation),
    ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const result = await client.retrySummary('consult/1', {
      accessToken: 'signed-token',
      sessionKey: 'session-key-1',
    });

    expect(result).toEqual(consultation);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult%2F1/summary/retry');
    expect(init.method).toBe('POST');
    expect(init.body).toBeUndefined();
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-summary',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('maps C-028 409 and 410 refusals and rejects an invalid consultation response', async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse(409, {
          error: {
            code: 'summary_not_retryable',
            message: 'Visit summary is not in a retryable failed state.',
            correlationId: 'corr-conflict',
            retryable: false,
          },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse(410, {
          error: {
            code: 'consultation_expired',
            message: 'Expired.',
            correlationId: 'corr-gone',
            retryable: false,
          },
        }),
      )
      .mockResolvedValueOnce(jsonResponse(202, { id: 'consult-1' })) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const conflict = await client
      .retrySummary('consult-1', { accessToken: 'signed-token' })
      .catch((error: unknown) => error);
    expect(conflict).toMatchObject({
      status: 409,
      code: 'summary_not_retryable',
      correlationId: 'corr-conflict',
      retryable: false,
    });

    const expired = await client
      .retrySummary('consult-1', { accessToken: 'signed-token' })
      .catch((error: unknown) => error);
    expect(expired).toMatchObject({ status: 410, code: 'consultation_expired' });

    const invalid = await client
      .retrySummary('consult-1', { accessToken: 'signed-token' })
      .catch((error: unknown) => error);
    expect(invalid).toBeInstanceOf(ApiError);
    expect(invalid).toMatchObject({ kind: 'invalid-response' });
  });
});
