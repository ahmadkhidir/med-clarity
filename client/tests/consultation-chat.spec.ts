import { expect, test, type Page, type Route } from '@playwright/test';

/**
 * Consultation Chat transcript, playback, and transcription states (screen
 * 04-consultation-chat, FEAT-003, C-006, C-013, C-014, C-015, C-016).
 *
 * Every API response is mocked deterministically; no live network request is made. The
 * Playwright projects render every state at Mobile, Phablet, Tablet, and Desktop.
 */

const API_PATTERN = /^http:\/\/(localhost|127\.0\.0\.1):8000\/consultations\//;
const ACCESS_TOKEN = 'signed-token-playwright';
const SESSION_KEY = 'session-key-playwright';
const CONSULTATION_ID = 'consult-playwright';
const CHAT_ROUTE = `/consultations/${CONSULTATION_ID}`;
const RECORD_ROUTE = '/consultations/new/record';

function consultation(overrides: Record<string, unknown> = {}) {
  return {
    id: CONSULTATION_ID,
    status: 'ready',
    createdAt: '2026-12-14T10:00:00Z',
    updatedAt: '2026-12-14T10:05:00Z',
    followUpDate: null,
    retentionExpiresAt: '2026-12-28T10:00:00Z',
    ...overrides,
  };
}

function recording(overrides: Record<string, unknown> = {}) {
  return {
    id: 'recording-playwright',
    status: 'transcribed',
    durationSeconds: 372,
    mimeType: 'audio/webm',
    sizeBytes: 2048,
    rejectionReason: null,
    uploadedAt: '2026-12-14T10:00:00Z',
    expiresAt: '2026-12-15T10:00:00Z',
    ...overrides,
  };
}

function transcripts() {
  return [
    {
      id: 'seg-2',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'patient',
      startSeconds: 68,
      endSeconds: 74,
      text: '...should I take the other one at night?',
      confidence: 0.52,
      unclear: true,
      createdAt: '2026-12-14T10:05:00Z',
    },
    {
      id: 'seg-1',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'clinician',
      startSeconds: 42,
      endSeconds: 55,
      text: 'Take one tablet after breakfast.',
      confidence: 0.91,
      unclear: false,
      createdAt: '2026-12-14T10:05:00Z',
    },
    {
      id: 'seg-3',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'unclear',
      startSeconds: 90,
      endSeconds: 95,
      text: '',
      confidence: 0.8,
      unclear: true,
      createdAt: '2026-12-14T10:05:00Z',
    },
  ];
}

type Reply =
  | { kind: 'json'; status: number; body: unknown; delayMs?: number }
  | { kind: 'audio'; bytes: number[] }
  | { kind: 'network' };

function json(status: number, body: unknown, delayMs?: number): Reply {
  return { kind: 'json', status, body, delayMs };
}

function errorEnvelope(code: string, message: string, retryable: boolean) {
  return {
    error: { code, message, correlationId: 'corr-server', retryable },
  };
}

function sequence(replies: Reply[]): () => Reply {
  let index = 0;
  return () => {
    const reply = replies[Math.min(index, replies.length - 1)];
    index += 1;
    return reply;
  };
}

interface ChatMockOptions {
  consultation?: () => Reply;
  recording?: () => Reply;
  transcript?: () => Reply;
  retry?: () => Reply;
  audio?: () => Reply;
}

interface RecordedCall {
  method: string;
  path: string;
  headers: Record<string, string>;
}

async function mockChatApi(page: Page, options: ChatMockOptions = {}) {
  const consultationReply = options.consultation ?? sequence([json(200, consultation())]);
  const recordingReply = options.recording ?? sequence([json(200, { recording: recording() })]);
  const transcriptReply = options.transcript ?? sequence([json(200, { segments: transcripts() })]);
  const retryReply =
    options.retry ??
    sequence([json(202, consultation({ status: 'processing' }))]);
  const audioReply =
    options.audio ??
    sequence([{ kind: 'audio', bytes: [1, 2, 3, 4, 5, 6, 7, 8] }]);
  const calls: RecordedCall[] = [];

  await page.route(/^https?:\/\/(?!localhost|127\.0\.0\.1)/, (route) => route.abort());
  await page.route(API_PATTERN, async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const corsHeaders = {
      'access-control-allow-origin': '*',
      'access-control-allow-methods': 'GET, POST, OPTIONS',
      'access-control-allow-headers':
        'authorization, content-type, x-correlation-id, x-session-key, range',
      'access-control-expose-headers': 'content-type, content-range, accept-ranges',
    };

    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: corsHeaders });
      return;
    }

    calls.push({
      method: request.method(),
      path: url.pathname,
      headers: request.headers(),
    });

    const fulfill = async (reply: Reply) => {
      if (reply.kind === 'network') {
        await route.abort('failed');
        return;
      }
      if (reply.kind === 'json' && reply.delayMs) {
        await new Promise((resolve) => setTimeout(resolve, reply.delayMs));
      }
      if (reply.kind === 'audio') {
        await route.fulfill({
          status: 200,
          headers: {
            ...corsHeaders,
            'content-type': 'audio/wav',
            'accept-ranges': 'bytes',
          },
          body: Buffer.from(reply.bytes),
        });
        return;
      }
      await route.fulfill({
        status: reply.status,
        headers: { ...corsHeaders, 'content-type': 'application/json' },
        body: JSON.stringify(reply.body),
      });
    };

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}` &&
      request.method() === 'GET'
    ) {
      await fulfill(consultationReply());
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/recording/status` &&
      request.method() === 'GET'
    ) {
      await fulfill(recordingReply());
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/transcript` &&
      request.method() === 'GET'
    ) {
      await fulfill(transcriptReply());
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/transcription/retry` &&
      request.method() === 'POST'
    ) {
      await fulfill(retryReply());
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/recording/audio` &&
      request.method() === 'GET'
    ) {
      await fulfill(audioReply());
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/consent` &&
      request.method() === 'GET'
    ) {
      await fulfill(
        json(200, {
          consent: {
            id: 'consent-playwright',
            consultationId: CONSULTATION_ID,
            patientConsented: true,
            clinicianConsented: true,
            patientConsentedAt: '2026-12-14T09:58:00Z',
            clinicianConsentedAt: '2026-12-14T09:59:00Z',
            consentMethod: 'screen',
            declinedAt: null,
            revokedAt: null,
            createdAt: '2026-12-14T09:58:00Z',
          },
        }),
      );
      return;
    }
    await route.abort('failed');
  });

  return { calls };
}

async function seedFlow(page: Page): Promise<void> {
  await page.addInitScript(
    ({ flow, sessionKey }) => {
      sessionStorage.setItem('medclarity.consultationFlow', JSON.stringify(flow));
      localStorage.setItem('medclarity.sessionKey', sessionKey);
    },
    {
      flow: { consultationId: CONSULTATION_ID, accessToken: ACCESS_TOKEN },
      sessionKey: SESSION_KEY,
    },
  );
}

async function installFakeAudio(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const target = window as unknown as {
      __chatAudios?: Array<Record<string, unknown>>;
      __revokedUrls?: string[];
    };
    target.__chatAudios = [];
    target.__revokedUrls = [];
    const originalRevoke = URL.revokeObjectURL.bind(URL);
    URL.revokeObjectURL = (url: string) => {
      target.__revokedUrls?.push(url);
      originalRevoke(url);
    };

    class FakeAudio {
      src: string;
      currentTime = 0;
      paused = true;
      playCalls = 0;
      pauseCalls = 0;
      private listeners = new Map<string, Set<() => void>>();

      constructor(src: string) {
        this.src = src;
        target.__chatAudios?.push(this as unknown as Record<string, unknown>);
      }
      addEventListener(type: string, listener: () => void) {
        const set = this.listeners.get(type) ?? new Set<() => void>();
        set.add(listener);
        this.listeners.set(type, set);
      }
      removeEventListener(type: string, listener: () => void) {
        this.listeners.get(type)?.delete(listener);
      }
      emit(type: string) {
        for (const listener of this.listeners.get(type) ?? []) listener();
      }
      play() {
        this.playCalls += 1;
        this.paused = false;
        return Promise.resolve();
      }
      pause() {
        this.pauseCalls += 1;
        this.paused = true;
      }
      removeAttribute() {}
      load() {}
    }

    Object.defineProperty(window, 'Audio', {
      configurable: true,
      value: FakeAudio,
    });
  });
}

async function expectState(page: Page, state: string) {
  await expect(page.locator('main')).toHaveAttribute('data-chat-state', state);
}

async function expectNoHorizontalOverflow(page: Page) {
  const hasOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(hasOverflow).toBe(false);
}

async function setBrowserOnline(page: Page, online: boolean): Promise<void> {
  await page.evaluate((nextOnline) => {
    Object.defineProperty(navigator, 'onLine', {
      configurable: true,
      get: () => nextOnline,
    });
    window.dispatchEvent(new Event(nextOnline ? 'online' : 'offline'));
  }, online);
}

test.describe('Consultation Chat transcript view and transcription states (FEAT-003)', () => {
  test('shows Processing with the motion asset, then the ordered transcript view', async ({
    page,
  }) => {
    await seedFlow(page);
    const consultationReplies = sequence([
      json(200, consultation({ status: 'processing' })),
      json(200, consultation()),
    ]);
    const transcriptReplies = sequence([json(200, { segments: transcripts() })]);
    const api = await mockChatApi(page, {
      consultation: consultationReplies,
      transcript: transcriptReplies,
      recording: sequence([json(200, { recording: recording({ status: 'accepted' }) })]),
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'processing');
    await expect(
      page.getByRole('heading', { name: 'Transcribing your recording' }),
    ).toBeVisible();
    await expect(page.getByText('Building the visit summary')).toBeVisible();
    await expect(page.getByText('Writing the explanation')).toBeVisible();
    await expect(
      page.getByText('Your explanation will appear here once the transcript is ready.'),
    ).toBeVisible();
    await expectNoHorizontalOverflow(page);

    await expectState(page, 'transcript');
    await expect(page.getByRole('tab', { name: 'Transcript' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    const lines = page.getByRole('listitem');
    await expect(lines).toHaveCount(3);
    await expect(lines.nth(0)).toContainText('Clinician');
    await expect(lines.nth(0)).toContainText('00:42');
    await expect(lines.nth(0)).toContainText('Take one tablet after breakfast.');
    await expect(lines.nth(1)).toContainText('Patient');
    await expect(lines.nth(1)).toContainText('Unclear');
    await expect(lines.nth(1)).toContainText('...should I take the other one at night?');
    await expect(lines.nth(1)).toContainText('These words were not heard clearly.');
    await expect(lines.nth(2)).toContainText('Speaker unclear');
    await expect(lines.nth(2)).toContainText('No words were recognized in this part.');
    await expect(page.getByText(/6 min 12 sec/)).toBeVisible();
    await expectNoHorizontalOverflow(page);

    const firstTranscriptCall = api.calls.find((call) => call.path.endsWith('/transcript'));
    expect(firstTranscriptCall?.headers.authorization).toBe(`Bearer ${ACCESS_TOKEN}`);
    expect(firstTranscriptCall?.headers['x-session-key']).toBe(SESSION_KEY);
    expect(firstTranscriptCall?.headers['x-correlation-id']).toBeTruthy();
  });

  test('uses the reduced-motion static frame on the Processing state', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await seedFlow(page);
    await mockChatApi(page, {
      consultation: sequence([json(200, consultation({ status: 'processing' }))]),
      recording: sequence([json(200, { recording: recording({ status: 'accepted' }) })]),
      transcript: sequence([
        json(409, errorEnvelope('transcription_pending', 'Transcription is pending.', false)),
      ]),
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'processing');
    await expect(page.locator('[data-processing-motion="static"]')).toBeVisible();
    await expect(page.locator('[data-processing-motion="rive"]')).toHaveCount(0);
    await expect(page.getByRole('img', { name: /explanation card/ })).toBeVisible();
    await expectNoHorizontalOverflow(page);
  });

  test('taps a transcript line to play C-014 audio from startSeconds with pause and replay', async ({
    page,
  }) => {
    await seedFlow(page);
    await installFakeAudio(page);
    const api = await mockChatApi(page);
    await page.goto(CHAT_ROUTE);
    await expectState(page, 'transcript');

    const clinicianLine = page.getByRole('button', { name: /Take one tablet after breakfast/ });
    await clinicianLine.click();
    await expect(page.getByText('Playing from 00:42')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Pause audio' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Replay from 00:42' })).toBeVisible();
    await expect(clinicianLine).toHaveAttribute('aria-pressed', 'true');

    const audioCall = api.calls.find((call) => call.path.endsWith('/recording/audio'));
    expect(audioCall?.headers.authorization).toBe(`Bearer ${ACCESS_TOKEN}`);
    expect(audioCall?.headers['x-session-key']).toBe(SESSION_KEY);
    const audioState = await page.evaluate(() => {
      const target = window as unknown as {
        __chatAudios?: Array<{ src: string; currentTime: number; playCalls: number; pauseCalls: number }>;
      };
      return target.__chatAudios?.[0];
    });
    expect(audioState?.src).toContain('blob:');
    expect(audioState?.currentTime).toBe(42);
    expect(audioState?.playCalls).toBe(1);

    await page.getByRole('button', { name: 'Pause audio' }).click();
    await expect(page.getByText('Paused at 00:42')).toBeVisible();
    await page.getByRole('button', { name: 'Play audio' }).click();
    await expect(page.getByText('Playing from 00:42')).toBeVisible();
    await page.getByRole('button', { name: 'Replay from 00:42' }).click();
    await expect(page.getByText('Playing from 00:42')).toBeVisible();

    const unclearLine = page.getByRole('button', {
      name: /should I take the other one at night/,
    });
    await unclearLine.click();
    await expect(page.getByText('Playing from 01:08')).toBeVisible();
    await expect(unclearLine).toContainText('Unclear');
    await expect(unclearLine).toContainText('These words were not heard clearly.');
    await expectNoHorizontalOverflow(page);
  });

  test('shows the exact expired-audio notice on C-014 410 and keeps the transcript text', async ({
    page,
  }) => {
    await seedFlow(page);
    await installFakeAudio(page);
    await mockChatApi(page, {
      audio: sequence([
        json(410, errorEnvelope('recording_expired', 'Recording audio expired.', false)),
      ]),
    });
    await page.goto(CHAT_ROUTE);
    await expectState(page, 'transcript');

    await page.getByRole('button', { name: /Take one tablet after breakfast/ }).click();
    await expect(
      page.getByText('Audio expired. The transcript is kept for 14 days.'),
    ).toBeVisible();
    await expect(page.getByText('Take one tablet after breakfast.')).toBeVisible();
    await expect(page.getByText('...should I take the other one at night?')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Pause audio' })).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
  });

  test('shows No usable speech with Retake recording and Upload another file on the same consultation', async ({
    page,
  }) => {
    await seedFlow(page);
    const api = await mockChatApi(page, {
      consultation: sequence([json(200, consultation({ status: 'recording' }))]),
      recording: sequence([
        json(200, {
          recording: recording({ status: 'rejected', rejectionReason: 'no_speech' }),
        }),
      ]),
      transcript: sequence([
        json(409, errorEnvelope('no_usable_speech', 'No transcript exists.', false)),
      ]),
    });
    await page.goto(CHAT_ROUTE);
    await expectState(page, 'no_usable_speech');
    await expect(page.getByRole('heading', { name: 'No usable speech' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Retake recording' })).toHaveAttribute(
      'href',
      RECORD_ROUTE,
    );
    await expect(page.getByRole('link', { name: 'Upload another file' })).toHaveAttribute(
      'href',
      RECORD_ROUTE,
    );
    await expect(page.getByRole('listitem')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Ask' })).toHaveCount(0);

    await page.getByRole('link', { name: 'Retake recording' }).click();
    await expect(page).toHaveURL(RECORD_ROUTE);
    const stored = await page.evaluate(() => ({
      flow: sessionStorage.getItem('medclarity.consultationFlow'),
      sessionKey: localStorage.getItem('medclarity.sessionKey'),
    }));
    expect(JSON.parse(stored.flow ?? '{}')).toEqual({
      consultationId: CONSULTATION_ID,
      accessToken: ACCESS_TOKEN,
    });
    expect(stored.sessionKey).toBe(SESSION_KEY);
    expect(api.calls.some((call) => call.path.endsWith('/consent'))).toBe(true);
  });

  test('retries transcription through C-016, shows pending processing, then the transcript', async ({
    page,
  }) => {
    await seedFlow(page);
    let consultationCalls = 0;
    const api = await mockChatApi(page, {
      consultation: () => {
        consultationCalls += 1;
        if (consultationCalls === 1) {
          return json(200, consultation({ status: 'failed' }));
        }
        return json(200, consultation());
      },
      recording: () => json(200, { recording: recording({ status: 'accepted' }) }),
      transcript: () => {
        if (consultationCalls === 1) {
          return json(
            409,
            errorEnvelope('transcription_failed', 'Provider unavailable.', true),
          );
        }
        return json(200, { segments: transcripts() });
      },
      retry: () => json(202, consultation({ status: 'processing' })),
    });
    await page.goto(CHAT_ROUTE);
    await expectState(page, 'transcript_unavailable');
    await expect(page.getByRole('heading', { name: 'Transcript unavailable' })).toBeVisible();
    await expect(
      page.getByText(/No explanation is made until the transcript is ready/),
    ).toBeVisible();

    await page.getByRole('button', { name: 'Retry transcription' }).click();
    await expectState(page, 'processing');
    await expect(
      page.getByRole('heading', { name: 'Transcribing your recording' }),
    ).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Transcript unavailable' })).toHaveCount(0);

    await expectState(page, 'transcript');
    await expect(page.getByText('Take one tablet after breakfast.')).toBeVisible();
    const retryCall = api.calls.find((call) => call.path.endsWith('/transcription/retry'));
    expect(retryCall?.method).toBe('POST');
    expect(retryCall?.headers.authorization).toBe(`Bearer ${ACCESS_TOKEN}`);
  });

  test('shows Offline with transcript hidden, then reloads the transcript when online returns', async ({
    page,
  }) => {
    await seedFlow(page);
    const api = await mockChatApi(page);
    await page.goto(CHAT_ROUTE);
    await expectState(page, 'transcript');
    await expect(page.getByText('Take one tablet after breakfast.')).toBeVisible();

    await setBrowserOnline(page, false);
    await expectState(page, 'offline');
    await expect(page.getByText("You're offline")).toBeVisible();
    await expect(page.getByText('Take one tablet after breakfast.')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Try again' })).toBeDisabled();
    await expectNoHorizontalOverflow(page);

    await setBrowserOnline(page, true);
    await expectState(page, 'transcript');
    await expect(page.getByText('Take one tablet after breakfast.')).toBeVisible();
    expect(api.calls.filter((call) => call.path === CHAT_ROUTE)).toHaveLength(2);
  });

  test('shows Expired for a 410 link and Error with retry and Settings link for a failure', async ({
    page,
  }) => {
    await seedFlow(page);
    await mockChatApi(page, {
      consultation: sequence([
        json(410, errorEnvelope('consultation_expired', 'This link expired.', false)),
      ]),
    });
    await page.goto(CHAT_ROUTE);
    await expectState(page, 'expired');
    await expect(page.getByRole('heading', { name: 'This link has expired' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Start a consultation' })).toHaveAttribute(
      'href',
      '/',
    );
    await expect(page.getByText('Take one tablet after breakfast.')).toHaveCount(0);
    await expectNoHorizontalOverflow(page);

    let calls = 0;
    await page.unroute(API_PATTERN);
    await mockChatApi(page, {
      consultation: () => {
        calls += 1;
        if (calls === 1) {
          return json(500, errorEnvelope('server_error', 'Server error.', true));
        }
        return json(200, consultation());
      },
    });
    await page.goto(CHAT_ROUTE);
    await expectState(page, 'error');
    await expect(page.getByRole('heading', { name: "We couldn't open this consultation" })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Open Settings' })).toHaveAttribute(
      'href',
      '/settings',
    );
    await page.getByRole('button', { name: 'Try again' }).click();
    await expectState(page, 'transcript');
    await expect(page.getByText('Take one tablet after breakfast.')).toBeVisible();
  });
});
