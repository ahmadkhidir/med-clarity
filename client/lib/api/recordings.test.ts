import { describe, expect, it, vi } from 'vitest';
import {
  ApiError,
  MedClarityApiClient,
  RECORDING_AUDIO_EXPIRED_MESSAGE,
} from './client';

const recording = {
  id: 'recording-1',
  status: 'accepted' as const,
  durationSeconds: 42,
  mimeType: 'audio/webm' as const,
  sizeBytes: 2048,
  rejectionReason: null,
  uploadedAt: '2026-12-16T10:00:00Z',
  expiresAt: '2026-12-17T10:00:00Z',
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
    createCorrelationId: () => 'corr-123',
  });
}

function headersOf(init: RequestInit | undefined): Record<string, string> {
  return (init?.headers ?? {}) as Record<string, string>;
}

describe('MedClarity API client recording contracts (C-012, C-013, C-014)', () => {
  it('uploads C-012 multipart audio with credentials and contract fields', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(201, { recording }),
    ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);
    const file = new Blob([new Uint8Array([1, 2, 3])], { type: 'audio/webm' });

    const result = await client.uploadRecording(
      'consult/1',
      { accessToken: 'signed-token', sessionKey: 'session-key-1' },
      { file, filename: 'visit.webm', durationSeconds: 42, mimeType: 'audio/webm' },
    );

    expect(result).toEqual({ recording });
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult%2F1/recording');
    expect(init.method).toBe('POST');
    expect(init.body).toBeInstanceOf(FormData);
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
    expect(headersOf(init)['Content-Type']).toBeUndefined();
    const form = init.body as FormData;
    expect(form.get('durationSeconds')).toBe('42');
    expect(form.get('mimeType')).toBe('audio/webm');
    const uploaded = form.get('file');
    expect(uploaded).toBeInstanceOf(File);
    expect((uploaded as File).name).toBe('visit.webm');
    expect((uploaded as File).type).toBe('audio/webm');
    expect((uploaded as File).size).toBe(3);
  });

  it('uses a contract-derived default filename and returns rejected 201 Recordings', async () => {
    const rejected = {
      ...recording,
      status: 'rejected' as const,
      rejectionReason: 'no_speech' as const,
      mimeType: 'audio/mpeg' as const,
    };
    const fetchImpl = vi.fn(async () =>
      jsonResponse(201, { recording: rejected }),
    ) as unknown as typeof fetch;

    const result = await makeClient(fetchImpl).uploadRecording(
      'consult-1',
      { accessToken: 'signed-token' },
      {
        file: new Blob(['audio'], { type: 'audio/mpeg' }),
        durationSeconds: 12,
        mimeType: 'audio/mpeg',
      },
    );

    expect(result.recording.status).toBe('rejected');
    expect(result.recording.rejectionReason).toBe('no_speech');
    const form = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0][1]
      .body as FormData;
    expect((form.get('file') as File).name).toBe('recording.mp3');
  });

  it.each([
    [413, 'The audio file is larger than the 25 MB limit.'],
    [415, 'That audio format is not accepted.'],
    [422, 'The recording request was missing or invalid.'],
  ])('maps C-012 transport rejection %i to ApiError', async (status, message) => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(status, {
        error: {
          code: `status_${status}`,
          message,
          correlationId: 'corr-server',
          retryable: false,
        },
      }),
    ) as unknown as typeof fetch;

    const failure = await makeClient(fetchImpl)
      .uploadRecording(
        'consult-1',
        { accessToken: 'signed-token' },
        {
          file: new Blob(['x'], { type: 'audio/wav' }),
          durationSeconds: 4,
          mimeType: 'audio/wav',
        },
      )
      .catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({
      kind: 'http',
      status,
      message,
      code: `status_${status}`,
      correlationId: 'corr-server',
      retryable: false,
    });
  });

  it('rejects contract-violating C-012 responses and wraps network failures', async () => {
    const invalidFetch = vi.fn(async () =>
      jsonResponse(201, { recording: { id: 'missing-fields' } }),
    ) as unknown as typeof fetch;
    const invalid = await makeClient(invalidFetch)
      .uploadRecording(
        'consult-1',
        { accessToken: 'signed-token' },
        {
          file: new Blob(['x'], { type: 'audio/wav' }),
          durationSeconds: 4,
          mimeType: 'audio/wav',
        },
      )
      .catch((error: unknown) => error);
    expect(invalid).toMatchObject({ kind: 'invalid-response', retryable: true });

    const networkFetch = vi.fn(async () => {
      throw new TypeError('Failed to fetch');
    }) as unknown as typeof fetch;
    const network = await makeClient(networkFetch)
      .uploadRecording(
        'consult-1',
        { accessToken: 'signed-token' },
        {
          file: new Blob(['x'], { type: 'audio/wav' }),
          durationSeconds: 4,
          mimeType: 'audio/wav',
        },
      )
      .catch((error: unknown) => error);
    expect(network).toMatchObject({ kind: 'network', retryable: true });
  });

  it('reads C-013 status as null or a client-visible Recording without objectKey', async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(200, { recording: null }))
      .mockResolvedValueOnce(jsonResponse(200, { recording })) as unknown as typeof fetch;

    const client = makeClient(fetchImpl);
    const empty = await client.getRecordingStatus('consult-1', {
      auth: { accessToken: 'signed-token', sessionKey: 'session-key-1' },
    });
    const loaded = await client.getRecordingStatus('consult-1', {
      auth: { accessToken: 'signed-token', sessionKey: 'session-key-1' },
    });

    expect(empty).toEqual({ recording: null });
    expect(loaded).toEqual({ recording });
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult-1/recording/status');
    expect(init.method).toBe('GET');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('rejects malformed C-013 responses as invalid-response', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { recording: { id: 'recording-1' } }),
    ) as unknown as typeof fetch;

    const failure = await makeClient(fetchImpl)
      .getRecordingStatus('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);

    expect(failure).toMatchObject({ kind: 'invalid-response', retryable: true });
  });

  it('fetches C-014 full audio with range headers and reads playable bytes', async () => {
    const audioBytes = new Uint8Array([9, 8, 7, 6]);
    const fetchImpl = vi.fn(async () =>
      new Response(audioBytes, {
        status: 200,
        headers: {
          'Content-Type': 'audio/webm; codecs=opus',
          'Accept-Ranges': 'bytes',
        },
      }),
    ) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);

    const result = await client.getRecordingAudio('consult-1', {
      auth: { accessToken: 'signed-token', sessionKey: 'session-key-1' },
    });

    expect(result.status).toBe(200);
    expect(result.mimeType).toBe('audio/webm');
    expect(result.acceptRanges).toBe('bytes');
    expect(result.contentRange).toBeNull();
    expect(new Uint8Array(await result.blob.arrayBuffer())).toEqual(audioBytes);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult-1/recording/audio');
    expect(init.method).toBe('GET');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('sends C-014 Range and returns the partial stream metadata', async () => {
    const fetchImpl = vi.fn(async () =>
      new Response(new Uint8Array([4, 5]), {
        status: 206,
        headers: {
          'Content-Type': 'audio/mp4',
          'Content-Range': 'bytes 10-11/20',
        },
      }),
    ) as unknown as typeof fetch;

    const result = await makeClient(fetchImpl).getRecordingAudio('consult-1', {
      auth: { accessToken: 'signed-token' },
      range: 'bytes=10-11',
    });

    expect(result.status).toBe(206);
    expect(result.mimeType).toBe('audio/mp4');
    expect(result.contentRange).toBe('bytes 10-11/20');
    const init = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0][1];
    expect(headersOf(init).Range).toBe('bytes=10-11');
  });

  it('returns the exact expired-audio message on C-014 410 and rejects bad content types', async () => {
    const expiredFetch = vi.fn(async () =>
      jsonResponse(410, {
        error: {
          code: 'recording_expired',
          message: 'Gone',
          correlationId: 'corr-server',
          retryable: false,
        },
      }),
    ) as unknown as typeof fetch;
    const expired = await makeClient(expiredFetch)
      .getRecordingAudio('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);
    expect(expired).toBeInstanceOf(ApiError);
    expect(expired).toMatchObject({
      kind: 'http',
      status: 410,
      code: 'recording_expired',
      correlationId: 'corr-server',
      message: RECORDING_AUDIO_EXPIRED_MESSAGE,
    });
    expect((expired as ApiError).message).toBe(
      'Audio expired. The transcript is kept for 14 days.',
    );

    const htmlFetch = vi.fn(async () =>
      new Response('<html></html>', {
        status: 200,
        headers: { 'Content-Type': 'text/html' },
      }),
    ) as unknown as typeof fetch;
    const invalid = await makeClient(htmlFetch)
      .getRecordingAudio('consult-1', { auth: { accessToken: 'signed-token' } })
      .catch((error: unknown) => error);
    expect(invalid).toMatchObject({ kind: 'invalid-response', retryable: true });
  });
});
