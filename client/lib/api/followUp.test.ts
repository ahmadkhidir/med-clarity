import { describe, expect, it, vi } from 'vitest';
import { ApiError, MedClarityApiClient } from './client';
import type {
  AskFollowUpResponse,
  Message,
  MessageCitation,
  MessageWithCitations,
} from './types';

const auth = { accessToken: 'signed-token', sessionKey: 'session-key-1' };

function jsonResponse(
  status: number,
  body: unknown,
  headers: Record<string, string> = {},
): Response {
  return new Response(body === null ? '' : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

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

const patientMessage: Message = {
  id: 'msg-question',
  consultationId: 'consult-1',
  role: 'patient',
  kind: 'question',
  text: 'When should I take it?',
  language: 'en-NG',
  classification: null,
  reason: null,
  nextStep: null,
  createdAt: '2026-12-17T10:00:00Z',
};

const answerReply: Message = {
  id: 'msg-answer',
  consultationId: 'consult-1',
  role: 'agent',
  kind: 'answer',
  text: 'Take one tablet after breakfast.',
  language: 'en-NG',
  classification: 'answerable',
  reason: 'Answered from this visit.',
  nextStep: null,
  createdAt: '2026-12-17T10:00:01Z',
};

const transcriptCitation: MessageCitation = {
  id: 'cit-1',
  messageId: 'msg-answer',
  segmentId: 'seg-1',
  medicineReferenceId: null,
  referenceField: null,
  quote: 'Take one tablet after breakfast.',
  quoteTranslation: null,
  quoteLanguage: 'en-NG',
  createdAt: '2026-12-17T10:00:01Z',
  quoteStartSeconds: 42,
};

describe('MedClarity API client follow-up conversation contracts (C-022, C-023)', () => {
  it('reads C-022 with auth and correlation headers and orders patient before reply', async () => {
    const answerWithCitation: MessageWithCitations = {
      ...answerReply,
      citations: [transcriptCitation],
    };
    const questionWithCitations: MessageWithCitations = {
      ...patientMessage,
      citations: [],
    };
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, {
        messages: [answerWithCitation, questionWithCitations],
      }),
    ) as unknown as typeof fetch;

    const result = await makeClient(fetchImpl).getConversation('consult/1', { auth });

    expect(result.messages.map((message) => message.id)).toEqual([
      'msg-question',
      'msg-answer',
    ]);
    expect(result.messages[1].citations).toHaveLength(1);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult%2F1/conversation');
    expect(init.method).toBe('GET');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('sends C-023 with language, request token, and bearer headers and parses the exchange', async () => {
    const response: AskFollowUpResponse = {
      patientMessage,
      reply: answerReply,
      citations: [transcriptCitation],
    };
    const fetchImpl = vi.fn(async () => jsonResponse(200, response)) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const result = await client.askFollowUp('consult-1', auth, {
      text: patientMessage.text,
      language: patientMessage.language,
      requestToken: 'fu-token-1',
    });

    expect(result).toEqual(response);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult-1/messages');
    expect(init.method).toBe('POST');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
      'Content-Type': 'application/json',
      'X-Request-Token': 'fu-token-1',
    });
    expect(JSON.parse(init.body as string)).toEqual({
      text: 'When should I take it?',
      language: 'en-NG',
    });
  });

  it('maps 429 Retry-After and 422 envelopes to ApiError metadata', async () => {
    const rateLimited = vi.fn(async () =>
      jsonResponse(
        429,
        {
          error: {
            code: 'rate_limited',
            message: 'Too many questions.',
            correlationId: 'corr-server',
            retryable: true,
          },
        },
        { 'Retry-After': '7' },
      ),
    ) as unknown as typeof fetch;
    const failure = await makeClient(rateLimited)
      .askFollowUp('consult-1', auth, {
        text: 'Hi',
        language: 'en-NG',
        requestToken: 'fu-token-2',
      })
      .catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({
      kind: 'http',
      status: 429,
      code: 'rate_limited',
      correlationId: 'corr-server',
      retryAfterSeconds: 7,
    });

    const invalid = vi.fn(async () =>
      jsonResponse(422, {
        error: {
          code: 'invalid_question',
          message: 'Question is invalid.',
          correlationId: 'corr-server',
          retryable: false,
        },
      }),
    ) as unknown as typeof fetch;
    const invalidFailure = await makeClient(invalid)
      .askFollowUp('consult-1', auth, {
        text: '',
        language: 'en-NG',
        requestToken: 'fu-token-3',
      })
      .catch((error: unknown) => error);
    expect(invalidFailure).toMatchObject({
      kind: 'http',
      status: 422,
      code: 'invalid_question',
      retryAfterSeconds: null,
    });
  });

  it('rejects contract-violating citations, tokens, and language mismatches as invalid', async () => {
    const badReference = {
      ...transcriptCitation,
      segmentId: null,
      medicineReferenceId: 'ref-1',
      referenceField: 'uses',
      quoteStartSeconds: 12,
    };
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, {
        patientMessage,
        reply: answerReply,
        citations: [badReference],
      }),
    ) as unknown as typeof fetch;
    await expect(
      makeClient(fetchImpl).askFollowUp('consult-1', auth, {
        text: patientMessage.text,
        language: 'en-NG',
        requestToken: 'fu-token-4',
      }),
    ).rejects.toMatchObject({ kind: 'invalid-response' });

    const mismatch = vi.fn(async () =>
      jsonResponse(200, {
        patientMessage: { ...patientMessage, language: 'ha' },
        reply: answerReply,
        citations: [transcriptCitation],
      }),
    ) as unknown as typeof fetch;
    await expect(
      makeClient(mismatch).askFollowUp('consult-1', auth, {
        text: patientMessage.text,
        language: 'en-NG',
        requestToken: 'fu-token-5',
      }),
    ).rejects.toMatchObject({ kind: 'invalid-response' });

    const invalidTokenFetch = vi.fn(async () => jsonResponse(200, {})) as unknown as typeof fetch;
    await expect(
      makeClient(invalidTokenFetch).askFollowUp('consult-1', auth, {
        text: patientMessage.text,
        language: 'en-NG',
        requestToken: '',
      }),
    ).rejects.toMatchObject({ kind: 'http', status: 422 });
    expect(invalidTokenFetch).not.toHaveBeenCalled();
  });

  it('propagates abort errors and maps fetch failures to retryable network errors', async () => {
    const aborting = vi.fn(async () => {
      throw new DOMException('aborted', 'AbortError');
    }) as unknown as typeof fetch;
    await expect(
      makeClient(aborting).getConversation('consult-1', { auth }),
    ).rejects.toMatchObject({ name: 'AbortError' });

    const offline = vi.fn(async () => {
      throw new TypeError('Failed to fetch');
    }) as unknown as typeof fetch;
    const failure = await makeClient(offline)
      .getConversation('consult-1', { auth })
      .catch((error: unknown) => error);
    expect(failure).toMatchObject({ kind: 'network', retryable: true });
  });
});
