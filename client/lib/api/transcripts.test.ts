import { describe, expect, it, vi } from 'vitest';
import { ApiError, MedClarityApiClient } from './client';

const consultation = {
  id: 'consult-1',
  status: 'processing' as const,
  createdAt: '2026-12-16T10:00:00Z',
  updatedAt: '2026-12-16T10:05:00Z',
  followUpDate: null,
  retentionExpiresAt: '2026-12-30T10:00:00Z',
};

const segments = [
  {
    id: 'seg-2',
    consultationId: 'consult-1',
    recordingId: 'recording-1',
    speaker: 'patient' as const,
    startSeconds: 12.5,
    endSeconds: 18,
    text: 'Should I take it at night?',
    confidence: 0.4,
    unclear: true,
    createdAt: '2026-12-16T10:06:00Z',
  },
  {
    id: 'seg-1',
    consultationId: 'consult-1',
    recordingId: 'recording-1',
    speaker: 'clinician' as const,
    startSeconds: 4,
    endSeconds: 9,
    text: 'Take one tablet after breakfast.',
    confidence: 0.92,
    unclear: false,
    createdAt: '2026-12-16T10:06:00Z',
  },
];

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
    createCorrelationId: () => 'corr-456',
  });
}

function headersOf(init: RequestInit | undefined): Record<string, string> {
  return (init?.headers ?? {}) as Record<string, string>;
}

describe('MedClarity API client consultation and transcript contracts (C-006, C-015, C-016)', () => {
  it('reads C-006 consultation state with bearer, session, and correlation headers', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, consultation),
    ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const result = await client.getConsultation('consult/1', {
      auth: { accessToken: 'signed-token', sessionKey: 'session-key-1' },
    });

    expect(result).toEqual(consultation);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult%2F1');
    expect(init.method).toBe('GET');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-456',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('rejects C-006 responses that violate the Consultation schema and maps 410 to ApiError', async () => {
    const invalidFetch = vi.fn(async () =>
      jsonResponse(200, { ...consultation, status: 'unknown' }),
    ) as unknown as typeof fetch;
    const invalid = await makeClient(invalidFetch)
      .getConsultation('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);
    expect(invalid).toMatchObject({ kind: 'invalid-response', retryable: true });

    const goneFetch = vi.fn(async () =>
      jsonResponse(410, {
        error: {
          code: 'consultation_expired',
          message: 'Gone',
          correlationId: 'corr-server',
          retryable: false,
        },
      }),
    ) as unknown as typeof fetch;
    const gone = await makeClient(goneFetch)
      .getConsultation('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);
    expect(gone).toBeInstanceOf(ApiError);
    expect(gone).toMatchObject({ kind: 'http', status: 410, code: 'consultation_expired' });
  });

  it('reads C-015 transcript segments and orders them by startSeconds ascending', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { segments }),
    ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const result = await client.getTranscript('consult-1', {
      auth: { accessToken: 'signed-token', sessionKey: 'session-key-1' },
    });

    expect(result.segments.map((segment) => segment.id)).toEqual(['seg-1', 'seg-2']);
    expect(result.segments[1]).toMatchObject({
      speaker: 'patient',
      unclear: true,
      confidence: 0.4,
    });
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult-1/transcript');
    expect(init.method).toBe('GET');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-456',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('maps C-015 409 envelopes with retryable true/false for provider failure versus no speech', async () => {
    const replies = [
      jsonResponse(409, {
        error: {
          code: 'transcription_failed',
          message: 'Transcription failed.',
          correlationId: 'corr-server',
          retryable: true,
        },
      }),
      jsonResponse(409, {
        error: {
          code: 'no_usable_speech',
          message: 'No usable speech.',
          correlationId: 'corr-server',
          retryable: false,
        },
      }),
    ];
    const fetchImpl = vi.fn(async () => replies.shift() as Response) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);
    const auth = { accessToken: 'signed-token' };

    const retryable = await client
      .getTranscript('consult-1', { auth })
      .catch((error: unknown) => error);
    expect(retryable).toBeInstanceOf(ApiError);
    expect(retryable).toMatchObject({
      kind: 'http',
      status: 409,
      retryable: true,
      code: 'transcription_failed',
    });

    const notRetryable = await client
      .getTranscript('consult-1', { auth })
      .catch((error: unknown) => error);
    expect(notRetryable).toMatchObject({
      kind: 'http',
      status: 409,
      retryable: false,
      code: 'no_usable_speech',
    });
  });

  it.each([
    [{ ...segments[0], speaker: 'narrator' }],
    [{ ...segments[0], confidence: 1.2 }],
    [{ ...segments[0], startSeconds: -1 }],
    [{ ...segments[0], endSeconds: 601 }],
    [{ ...segments[0], text: 'x'.repeat(4001) }],
    [{ ...segments[0], unclear: 'yes' }],
    [{ ...segments[0], recordingId: undefined }],
  ])('rejects C-015 segments that violate the entity schema (%s)', async (segment) => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { segments: [segment] }),
    ) as unknown as typeof fetch;

    const failure = await makeClient(fetchImpl)
      .getTranscript('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);

    expect(failure).toMatchObject({ kind: 'invalid-response', retryable: true });
  });

  it('rejects C-015 responses without a segments array as invalid-response', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { transcript: [] }),
    ) as unknown as typeof fetch;

    const failure = await makeClient(fetchImpl)
      .getTranscript('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);

    expect(failure).toMatchObject({ kind: 'invalid-response', retryable: true });
  });

  it('posts C-016 retry transcription without a body and parses the 202 Consultation', async () => {
    const processing = { ...consultation, status: 'processing' as const };
    const fetchImpl = vi.fn(async () =>
      jsonResponse(202, processing),
    ) as unknown as typeof fetch;

    const result = await makeClient(fetchImpl).retryTranscription('consult-1', {
      accessToken: 'signed-token',
      sessionKey: 'session-key-1',
    });

    expect(result).toEqual(processing);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult-1/transcription/retry');
    expect(init.method).toBe('POST');
    expect(init.body).toBeUndefined();
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-456',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('maps C-016 409 refusal and wraps network failures without leaking credentials', async () => {
    const conflictFetch = vi.fn(async () =>
      jsonResponse(409, {
        error: {
          code: 'retry_not_allowed',
          message: 'Retry is not allowed.',
          correlationId: 'corr-server',
          retryable: false,
        },
      }),
    ) as unknown as typeof fetch;
    const conflict = await makeClient(conflictFetch)
      .retryTranscription('consult-1', { accessToken: 'signed-token' })
      .catch((error: unknown) => error);
    expect(conflict).toMatchObject({
      kind: 'http',
      status: 409,
      code: 'retry_not_allowed',
      retryable: false,
    });

    const networkFetch = vi.fn(async () => {
      throw new TypeError('Failed to fetch');
    }) as unknown as typeof fetch;
    const network = await makeClient(networkFetch)
      .retryTranscription('consult-1', { accessToken: 'secret-token' })
      .catch((error: unknown) => error);
    expect(network).toMatchObject({ kind: 'network', retryable: true });
    expect((network as ApiError).message).not.toContain('secret-token');
  });
});
