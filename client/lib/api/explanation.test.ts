import { describe, expect, it, vi } from 'vitest';
import { ApiError, MedClarityApiClient } from './client';
import type { ExplanationCitation, GetExplanationResponse } from './types';

/**
 * Contract tests for the grounded explanation client methods (C-018 get, C-019 translate,
 * C-020 retry, FEAT-005, FEAT-007).
 */

const explanation = {
  id: 'explanation-1',
  consultationId: 'consult-1',
  language: 'en-NG' as const,
  status: 'ready' as const,
  createdAt: '2026-12-16T10:07:00Z',
  updatedAt: '2026-12-16T10:07:30Z',
};

const transcriptCitation: ExplanationCitation = {
  id: 'citation-1',
  statementId: 'statement-1',
  segmentId: 'seg-1',
  medicineReferenceId: null,
  referenceField: null,
  quote: 'Take one tablet after breakfast.',
  quoteTranslation: null,
  quoteLanguage: 'en-NG',
  createdAt: '2026-12-16T10:07:30Z',
  quoteStartSeconds: 42,
};

const referenceCitation: ExplanationCitation = {
  id: 'citation-2',
  statementId: 'statement-2',
  segmentId: null,
  medicineReferenceId: 'ref-1',
  referenceField: 'warnings',
  quote: 'Take with food.',
  quoteTranslation: null,
  quoteLanguage: null,
  createdAt: '2026-12-16T10:07:30Z',
  quoteStartSeconds: null,
};

const response: GetExplanationResponse = {
  explanation,
  statements: [
    {
      id: 'statement-1',
      explanationId: 'explanation-1',
      section: 'medicines',
      text: 'Take one tablet after breakfast.',
      position: 0,
      createdAt: '2026-12-16T10:07:30Z',
      citations: [transcriptCitation],
    },
    {
      id: 'statement-2',
      explanationId: 'explanation-1',
      section: 'medicines',
      text: 'Take this medicine with food.',
      position: 1,
      createdAt: '2026-12-16T10:07:30Z',
      citations: [referenceCitation],
    },
  ],
};

const processingConsultation = {
  id: 'consult-1',
  status: 'processing' as const,
  createdAt: '2026-12-16T10:00:00Z',
  updatedAt: '2026-12-16T10:08:00Z',
  followUpDate: null,
  retentionExpiresAt: '2026-12-30T10:00:00Z',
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
    createCorrelationId: () => 'corr-explanation',
  });
}

function headersOf(init: RequestInit | undefined): Record<string, string> {
  return (init?.headers ?? {}) as Record<string, string>;
}

describe('MedClarity API client explanation contracts (C-018, C-020, FEAT-005)', () => {
  it('reads C-018 with default en-NG language, auth headers, and parses transcript and reference citations', async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(200, response)) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const result = await client.getExplanation('consult/1', {
      auth: { accessToken: 'signed-token', sessionKey: 'session-key-1' },
    });

    expect(result).toEqual(response);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult%2F1/explanation?language=en-NG');
    expect(init.method).toBe('GET');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-explanation',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('sends the requested language query and forwards the abort signal', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { ...response, explanation: { ...explanation, language: 'yo' } }),
    ) as unknown as typeof fetch;
    const controller = new AbortController();

    const result = await makeClient(fetchImpl).getExplanation('consult-1', {
      auth: { accessToken: 'signed-token' },
      language: 'yo',
      signal: controller.signal,
    });

    expect(result.explanation.language).toBe('yo');
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult-1/explanation?language=yo');
    expect(init.signal).toBe(controller.signal);
  });

  it('rejects C-018 responses that violate the contract schema', async () => {
    const invalidBodies: unknown[] = [
      { explanation: { ...explanation, status: 'pending' }, statements: [] },
      { explanation: { ...explanation, language: 'fr' }, statements: [] },
      {
        explanation,
        statements: [{ ...response.statements[0], citations: [] }],
      },
      {
        explanation,
        statements: [{ ...response.statements[0], section: 'unknown' }],
      },
      {
        explanation,
        statements: [
          {
            ...response.statements[0],
            citations: [
              { ...transcriptCitation, segmentId: null, medicineReferenceId: null },
            ],
          },
        ],
      },
      {
        explanation,
        statements: [
          {
            ...response.statements[0],
            citations: [
              { ...transcriptCitation, medicineReferenceId: 'ref-1', referenceField: 'uses' },
            ],
          },
        ],
      },
      {
        explanation,
        statements: [
          {
            ...response.statements[0],
            citations: [
              { ...referenceCitation, quoteStartSeconds: 42 },
            ],
          },
        ],
      },
      {
        explanation,
        statements: [
          {
            ...response.statements[0],
            citations: [{ ...transcriptCitation, quoteStartSeconds: 900 }],
          },
        ],
      },
      {
        explanation,
        statements: [
          {
            ...response.statements[0],
            citations: [{ ...transcriptCitation, statementId: 'someone-else' }],
          },
        ],
      },
      {
        explanation,
        statements: [{ ...response.statements[0], explanationId: 'other-explanation' }],
      },
      null,
    ];

    for (const body of invalidBodies) {
      const fetchImpl = vi.fn(async () => jsonResponse(200, body)) as unknown as typeof fetch;
      const failure = await makeClient(fetchImpl)
        .getExplanation('consult-1', { auth: { accessToken: 'signed-token' } })
        .catch((error: unknown) => error);
      expect(failure).toBeInstanceOf(ApiError);
      expect(failure).toMatchObject({ kind: 'invalid-response', retryable: true });
    }
  });

  it('maps C-018 409 pending/failed, 404 not found, and 410 expired responses', async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse(409, {
          error: {
            code: 'explanation_pending',
            message: 'Explanation is still generating.',
            correlationId: 'corr-pending',
            retryable: false,
          },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse(409, {
          error: {
            code: 'explanation_failed',
            message: 'Explanation generation failed.',
            correlationId: 'corr-failed',
            retryable: true,
          },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse(404, {
          error: {
            code: 'explanation_not_found',
            message: 'No explanation exists.',
            correlationId: 'corr-404',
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
      ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const pending = await client
      .getExplanation('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);
    expect(pending).toBeInstanceOf(ApiError);
    expect(pending).toMatchObject({
      status: 409,
      code: 'explanation_pending',
      retryable: false,
    });

    const failed = await client
      .getExplanation('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);
    expect(failed).toMatchObject({
      status: 409,
      code: 'explanation_failed',
      retryable: true,
    });

    const missing = await client
      .getExplanation('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);
    expect(missing).toMatchObject({ status: 404, code: 'explanation_not_found' });

    const expired = await client
      .getExplanation('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);
    expect(expired).toMatchObject({ status: 410, code: 'consultation_expired' });
  });

  it('posts C-020 retry with auth headers and parses the returned processing consultation', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(202, processingConsultation),
    ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const result = await client.retryExplanation('consult/1', {
      accessToken: 'signed-token',
      sessionKey: 'session-key-1',
    });

    expect(result).toEqual(processingConsultation);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult%2F1/explanation/retry');
    expect(init.method).toBe('POST');
    expect(init.body).toBeUndefined();
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-explanation',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('maps C-020 409 and 410 refusals and rejects an invalid consultation response', async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse(409, {
          error: {
            code: 'explanation_not_retryable',
            message: 'Explanation is not in a retryable failed state.',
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
    const auth = { accessToken: 'signed-token' };

    const conflict = await client
      .retryExplanation('consult-1', auth)
      .catch((error: unknown) => error);
    expect(conflict).toBeInstanceOf(ApiError);
    expect(conflict).toMatchObject({ status: 409, code: 'explanation_not_retryable' });

    const gone = await client
      .retryExplanation('consult-1', auth)
      .catch((error: unknown) => error);
    expect(gone).toMatchObject({ status: 410 });

    const invalid = await client
      .retryExplanation('consult-1', auth)
      .catch((error: unknown) => error);
    expect(invalid).toBeInstanceOf(ApiError);
    expect(invalid).toMatchObject({ kind: 'invalid-response', retryable: true });
  });
});

const yorubaExplanation = {
  ...explanation,
  id: 'explanation-yo',
  language: 'yo' as const,
};

const yorubaResponse: GetExplanationResponse = {
  explanation: yorubaExplanation,
  statements: response.statements.map((statement) => ({
    ...statement,
    explanationId: 'explanation-yo',
    text: 'Yo statement text.',
    citations: statement.citations.map((citation) => ({
      ...citation,
      quoteTranslation: 'Yo quote translation.',
    })),
  })),
};

describe('MedClarity API client translation contract (C-019, FEAT-007)', () => {
  it('posts the target language to C-019 and parses the translated version', async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(200, yorubaResponse)) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const result = await client.translateExplanation(
      'consult/1',
      { accessToken: 'signed-token', sessionKey: 'session-key-1' },
      { language: 'yo' },
    );

    expect(result).toEqual(yorubaResponse);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult%2F1/explanation/translations');
    expect(init.method).toBe('POST');
    expect(init.body).toBe(JSON.stringify({ language: 'yo' }));
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-explanation',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
      'Content-Type': 'application/json',
    });
  });

  it('never sends the initial en-NG version as a translation target', async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(200, response)) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const error = await client
      .translateExplanation('consult-1', { accessToken: 'signed-token' }, { language: 'en-NG' })
      .catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ kind: 'http', status: 422, code: 'unsupported_language' });
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it('propagates a retryable 502 without inventing a translated version', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(502, {
        error: {
          code: 'provider_unavailable',
          message: 'Translation provider failed.',
          correlationId: 'corr-translation',
          retryable: true,
        },
      }),
    ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const error = await client
      .translateExplanation('consult-1', { accessToken: 'signed-token' }, { language: 'yo' })
      .catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 502, code: 'provider_unavailable', retryable: true });
  });

  it('rejects a C-019 response in a different language than requested', async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(200, response)) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const error = await client
      .translateExplanation('consult-1', { accessToken: 'signed-token' }, { language: 'yo' })
      .catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ kind: 'invalid-response', retryable: true });
  });
});

describe('MedClarity API client explanation audio (C-021, FEAT-008)', () => {
  function audioResponse(
    headers: Record<string, string>,
    status = 200,
    body: unknown = null,
  ): Response {
    return new Response(body === null ? new Blob(['mp3'], { type: 'audio/mpeg' }) : JSON.stringify(body), {
      status,
      headers: {
        'Content-Type': status === 200 ? 'audio/mpeg' : 'application/json',
        ...headers,
      },
    });
  }

  const partHeaders = {
    'X-Audio-Duration-Seconds': '12.5',
    'X-Audio-Part-Index': '0',
    'X-Audio-Part-Count': '2',
  };

  it('posts language and part, then parses the required part headers', async () => {
    const fetchImpl = vi.fn(async () => audioResponse(partHeaders)) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);
    const controller = new AbortController();

    const result = await client.getExplanationAudio(
      'consult/1',
      { accessToken: 'signed-token', sessionKey: 'session-key-1' },
      { language: 'ha', part: 0 },
      { signal: controller.signal },
    );

    expect(result.durationSeconds).toBe(12.5);
    expect(result.partIndex).toBe(0);
    expect(result.partCount).toBe(2);
    expect(result.mimeType).toBe('audio/mpeg');
    expect(result.blob).toBeInstanceOf(Blob);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult%2F1/explanation/audio');
    expect(init.method).toBe('POST');
    expect(init.body).toBe(JSON.stringify({ language: 'ha', part: 0 }));
    expect(init.signal).toBe(controller.signal);
    expect(headersOf(init)).toMatchObject({
      Authorization: 'Bearer signed-token',
      'Content-Type': 'application/json',
    });
  });

  it('defaults to part 0 when no part is requested', async () => {
    const fetchImpl = vi.fn(async () => audioResponse(partHeaders)) as unknown as typeof fetch;
    await makeClient(fetchImpl).getExplanationAudio(
      'consult-1',
      { accessToken: 'signed-token' },
      { language: 'en-NG' },
    );
    const [, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(init.body).toBe(JSON.stringify({ language: 'en-NG', part: 0 }));
  });

  it('propagates audio_unavailable 422 for a language without a voice', async () => {
    const fetchImpl = vi.fn(async () =>
      audioResponse({}, 422, {
        error: {
          code: 'audio_unavailable',
          message: 'Audio is not available in Yoruba.',
          correlationId: 'corr-audio',
          retryable: false,
        },
      }),
    ) as unknown as typeof fetch;

    const error = await makeClient(fetchImpl)
      .getExplanationAudio('consult-1', { accessToken: 'signed-token' }, { language: 'yo' })
      .catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 422, code: 'audio_unavailable', retryable: false });
  });

  it('propagates a retryable 502 provider failure', async () => {
    const fetchImpl = vi.fn(async () =>
      audioResponse({}, 502, {
        error: {
          code: 'provider_unavailable',
          message: 'Speech synthesis failed.',
          correlationId: 'corr-audio',
          retryable: true,
        },
      }),
    ) as unknown as typeof fetch;

    const error = await makeClient(fetchImpl)
      .getExplanationAudio('consult-1', { accessToken: 'signed-token' }, { language: 'en-NG' })
      .catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 502, retryable: true });
  });

  it('rejects responses with missing or mismatched part headers', async () => {
    const missing = vi.fn(async () => audioResponse({ 'X-Audio-Part-Count': '1' })) as unknown as typeof fetch;
    const missingError = await makeClient(missing)
      .getExplanationAudio('consult-1', { accessToken: 'signed-token' }, { language: 'en-NG' })
      .catch((caught: unknown) => caught);
    expect(missingError).toMatchObject({ kind: 'invalid-response' });

    const mismatched = vi.fn(async () =>
      audioResponse({ ...partHeaders, 'X-Audio-Part-Index': '1' }),
    ) as unknown as typeof fetch;
    const mismatchError = await makeClient(mismatched)
      .getExplanationAudio(
        'consult-1',
        { accessToken: 'signed-token' },
        { language: 'en-NG', part: 0 },
      )
      .catch((caught: unknown) => caught);
    expect(mismatchError).toMatchObject({ kind: 'invalid-response' });
  });
});
