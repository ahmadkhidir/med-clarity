import { describe, expect, it, vi } from 'vitest';
import { ApiError, MedClarityApiClient } from './client';
import type { ConsentRecord } from './types';

function jsonResponse(status: number, body: unknown): Response {
  return new Response(body === null ? '' : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const record: ConsentRecord = {
  id: 'consent-1',
  consultationId: 'consult-1',
  patientConsented: true,
  clinicianConsented: false,
  patientConsentedAt: '2026-12-15T10:00:00Z',
  clinicianConsentedAt: null,
  consentMethod: 'screen',
  declinedAt: null,
  revokedAt: null,
  createdAt: '2026-12-15T10:00:00Z',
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

describe('MedClarity API client consent contracts (C-004, C-008-C-011)', () => {
  it('starts a consultation with the session key and reads the signed token envelope', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(201, {
        consultation: {
          id: 'consult-1',
          status: 'consent_pending',
          createdAt: '2026-12-15T10:00:00Z',
          updatedAt: '2026-12-15T10:00:00Z',
          followUpDate: null,
          retentionExpiresAt: '2026-12-29T10:00:00Z',
        },
        accessToken: 'signed-token',
      }),
    ) as unknown as typeof fetch;

    const result = await makeClient(fetchImpl).startConsultation('session-key-1');

    expect(result.consultation.id).toBe('consult-1');
    expect(result.accessToken).toBe('signed-token');
    expect(fetchImpl).toHaveBeenCalledTimes(1);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/start');
    expect(init.method).toBe('POST');
    expect(init.body).toBeUndefined();
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('reads the consent record with bearer and session credentials (C-008)', async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(200, { consent: null })) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const result = await client.getConsent('consult/1', {
      auth: { accessToken: 'signed-token', sessionKey: 'session-key-1' },
    });

    expect(result).toEqual({ consent: null });
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult%2F1/consent');
    expect(init.method).toBe('GET');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('captures patient consent with a bodyless POST (C-009)', async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(200, record)) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const result = await client.capturePatientConsent('consult-1', {
      accessToken: 'signed-token',
    });

    expect(result).toEqual(record);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult-1/consent/patient');
    expect(init.method).toBe('POST');
    expect(init.body).toBeUndefined();
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      Authorization: 'Bearer signed-token',
    });
  });

  it('captures clinician approval or decline with the chosen method (C-010)', async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(200, record)) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);
    const auth = { accessToken: 'signed-token', sessionKey: 'session-key-1' };

    await client.captureClinicianConsent('consult-1', auth, {
      approved: true,
      method: 'spoken',
    });
    await client.captureClinicianConsent('consult-1', auth, {
      approved: false,
      method: 'screen',
    });

    const calls = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls;
    expect(calls).toHaveLength(2);
    expect(calls[0][0]).toBe('http://api.test/consultations/consult-1/consent/clinician');
    expect(calls[0][1].method).toBe('POST');
    expect(headersOf(calls[0][1])['Content-Type']).toBe('application/json');
    expect(JSON.parse(calls[0][1].body)).toEqual({ approved: true, method: 'spoken' });
    expect(JSON.parse(calls[1][1].body)).toEqual({ approved: false, method: 'screen' });
  });

  it('revokes consent through the typed client (C-011)', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { ...record, revokedAt: '2026-12-15T10:05:00Z' }),
    ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const result = await client.revokeConsent('consult-1', { accessToken: 'signed-token' });

    expect(result.revokedAt).toBe('2026-12-15T10:05:00Z');
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult-1/consent/revoke');
    expect(init.method).toBe('POST');
  });

  it('deletes a consultation through C-007 with bearer and session credentials', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, {
        id: 'consult-1',
        status: 'deleted',
        createdAt: '2026-12-15T10:00:00Z',
        updatedAt: '2026-12-15T10:05:00Z',
        followUpDate: null,
        retentionExpiresAt: '2026-12-29T10:00:00Z',
      }),
    ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const result = await client.deleteConsultation('consult/1', {
      accessToken: 'signed-token',
      sessionKey: 'session-key-1',
    });

    expect(result.status).toBe('deleted');
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult%2F1/content');
    expect(init.method).toBe('DELETE');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('maps ErrorResponse envelopes to ApiError with status, code and correlation id', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(409, {
        error: {
          code: 'consent_conflict',
          message: 'Consent was already declined.',
          correlationId: 'corr-server',
          retryable: false,
        },
      }),
    ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const failure = await client
      .capturePatientConsent('consult-1', { accessToken: 'signed-token' })
      .catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({
      kind: 'http',
      status: 409,
      code: 'consent_conflict',
      correlationId: 'corr-server',
      retryable: false,
      message: 'Consent was already declined.',
    });
  });

  it('marks server failures retryable when the envelope or status allows a retry', async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(500, null)) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const failure = await client
      .getConsent('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);

    expect(failure).toMatchObject({ kind: 'http', status: 500, retryable: true });
  });

  it('maps fetch rejection to a retryable network ApiError without leaking the credential', async () => {
    const fetchImpl = vi.fn(async () => {
      throw new TypeError('Failed to fetch');
    }) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const failure = await client
      .startConsultation('secret-session-key')
      .catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ kind: 'network', retryable: true });
    expect((failure as ApiError).message).not.toContain('secret-session-key');
  });

  it('rejects contract-violating responses as invalid-response', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { consent: { id: 'missing-fields' } }),
    ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const failure = await client
      .getConsent('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);

    expect(failure).toMatchObject({ kind: 'invalid-response', retryable: true });
  });
});
