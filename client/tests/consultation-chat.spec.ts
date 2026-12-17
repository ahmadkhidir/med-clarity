import { expect, test, type Page, type Route } from '@playwright/test';

/**
 * Consultation Chat transcript, playback, transcription, visit summary, and extraction states
 * (screen 04-consultation-chat, FEAT-003, FEAT-004, C-006, C-013, C-014, C-015, C-016, C-017,
 * C-028, C-007 deletion).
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

function visitSummary(overrides: Record<string, unknown> = {}) {
  return {
    id: 'summary-playwright',
    consultationId: CONSULTATION_ID,
    status: 'ready',
    createdAt: '2026-12-14T10:06:00Z',
    updatedAt: '2026-12-14T10:06:00Z',
    ...overrides,
  };
}

function summaryItem(
  id: string,
  section: string,
  position: number,
  overrides: Record<string, unknown> = {},
) {
  return {
    id,
    summaryId: 'summary-playwright',
    section,
    text: `${section} item ${id}`,
    position,
    flags: [],
    genericName: null,
    createdAt: '2026-12-14T10:06:00Z',
    sources: [
      {
        id: `source-${id}`,
        summaryItemId: id,
        segmentId: 'seg-1',
        quote: `Quoted line for ${id}`,
      },
    ],
    ...overrides,
  };
}

function richSummaryItems() {
  return [
    summaryItem('condition-1', 'condition', 1, { text: 'Higher blood pressure today' }),
    summaryItem('condition-0', 'condition', 0, { text: 'Blood pressure check' }),
    summaryItem('tests-1', 'tests', 0, {
      text: 'Fasting blood sugar test',
      flags: ['result_not_in_visit'],
      sources: [
        {
          id: 'source-tests-1',
          summaryItemId: 'tests-1',
          segmentId: 'seg-1',
          quote:
            'Please do a fasting blood sugar test before you come back in two weeks.',
        },
      ],
    }),
    summaryItem('medicine-brand', 'medicines', 0, {
      text: 'Norvasc',
      genericName: 'Amlodipine',
      flags: ['unconfirmed_dose', 'similar_medicine_name'],
    }),
    summaryItem('medicine-generic', 'medicines', 1, {
      text: 'Amlodipine 5 mg',
      genericName: 'Amlodipine',
    }),
    summaryItem('medicine-unverified', 'medicines', 2, {
      text: 'Herbal mix',
      flags: ['unverified_medicine'],
    }),
    summaryItem('follow-up-0', 'follow_up', 0, {
      text: 'Return in two weeks',
      flags: ['corrected_instruction'],
    }),
    summaryItem('follow-up-1', 'follow_up', 1, { text: 'Return in four weeks' }),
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
  summary?: () => Reply;
  retrySummary?: () => Reply;
  explanation?: () => Reply;
  retryExplanation?: () => Reply;
  conversation?: () => Reply;
  askFollowUp?: () => Reply;
  deleteConsultation?: () => Reply;
  audio?: () => Reply;
}

interface RecordedCall {
  method: string;
  path: string;
  search: string;
  headers: Record<string, string>;
}

async function mockChatApi(page: Page, options: ChatMockOptions = {}) {
  const consultationReply = options.consultation ?? sequence([json(200, consultation())]);
  const recordingReply = options.recording ?? sequence([json(200, { recording: recording() })]);
  const transcriptReply = options.transcript ?? sequence([json(200, { segments: transcripts() })]);
  const retryReply =
    options.retry ??
    sequence([json(202, consultation({ status: 'processing' }))]);
  const summaryReply =
    options.summary ??
    sequence([json(200, { summary: visitSummary(), items: [] })]);
  const retrySummaryReply =
    options.retrySummary ??
    sequence([json(202, consultation({ status: 'processing' }))]);
  const explanationReply =
    options.explanation ??
    sequence([
      json(
        409,
        errorEnvelope('explanation_pending', 'Explanation is still generating.', false),
      ),
    ]);
  const retryExplanationReply =
    options.retryExplanation ??
    sequence([json(202, consultation({ status: 'processing' }))]);
  const conversationReply =
    options.conversation ?? sequence([json(200, { messages: [] })]);
  const askFollowUpReply =
    options.askFollowUp ??
    sequence([json(502, errorEnvelope('provider_unavailable', 'Provider failed.', true))]);
  const deleteReply =
    options.deleteConsultation ?? sequence([json(200, consultation({ status: 'deleted' }))]);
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
        'authorization, content-type, x-correlation-id, x-session-key, x-request-token, range',
      'access-control-expose-headers': 'content-type, content-range, accept-ranges',
    };

    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: corsHeaders });
      return;
    }

    calls.push({
      method: request.method(),
      path: url.pathname,
      search: url.search,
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
      url.pathname === `/consultations/${CONSULTATION_ID}/content` &&
      request.method() === 'DELETE'
    ) {
      await fulfill(deleteReply());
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
      url.pathname === `/consultations/${CONSULTATION_ID}/summary` &&
      request.method() === 'GET'
    ) {
      await fulfill(summaryReply());
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/summary/retry` &&
      request.method() === 'POST'
    ) {
      await fulfill(retrySummaryReply());
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/explanation` &&
      request.method() === 'GET'
    ) {
      await fulfill(explanationReply());
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/explanation/retry` &&
      request.method() === 'POST'
    ) {
      await fulfill(retryExplanationReply());
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/conversation` &&
      request.method() === 'GET'
    ) {
      await fulfill(conversationReply());
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/messages` &&
      request.method() === 'POST'
    ) {
      await fulfill(askFollowUpReply());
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

async function expectState(page: Page, state: string, timeout?: number) {
  await expect(page.locator('main')).toHaveAttribute('data-chat-state', state, { timeout });
}

async function openTranscriptTab(page: Page) {
  await page.getByRole('tab', { name: 'Transcript' }).click();
  await expectState(page, 'transcript');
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
    const transcriptReplies = sequence([
      json(409, errorEnvelope('transcription_pending', 'Transcription is pending.', false)),
      json(200, { segments: transcripts() }),
    ]);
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

    await expectState(page, 'no_instructions');
    await openTranscriptTab(page);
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
    await expectState(page, 'no_instructions');
    await openTranscriptTab(page);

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
    await expectState(page, 'no_instructions');
    await openTranscriptTab(page);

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

    await expectState(page, 'no_instructions');
    await openTranscriptTab(page);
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
    await expectState(page, 'no_instructions');
    await openTranscriptTab(page);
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
    await expect(
      page.getByRole('heading', { name: "We couldn't open this consultation" }),
    ).toBeVisible();
    await expect(page.getByRole('link', { name: 'Open Settings' })).toHaveAttribute(
      'href',
      '/settings',
    );
    await page.getByRole('button', { name: 'Try again' }).click();
    await expectState(page, 'no_instructions');
    await expect(page.getByRole('tab', { name: 'Transcript' })).toBeVisible();
  });
});

test.describe('Consultation Chat visit summary and extraction states (FEAT-004)', () => {
  test('shows the five summary sections, flags, sources, and opens evidence playback', async ({
    page,
  }) => {
    await seedFlow(page);
    await installFakeAudio(page);
    const api = await mockChatApi(page, {
      summary: sequence([
        json(200, { summary: visitSummary(), items: richSummaryItems() }),
      ]),
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'visit_summary');
    await expect(page.getByRole('tab', { name: 'Explanation' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    await expect(page.getByRole('tab', { name: 'Transcript' })).toBeVisible();
    await expect(page.getByRole('textbox')).toHaveCount(0);

    const headings = page.locator('[data-summary="ready"] h3');
    await expect(headings).toHaveText([
      'Condition',
      'Tests',
      'Medicines',
      'Follow-up',
      'Warning signs',
    ]);

    const conditionItems = page.locator(
      '[data-summary-section="condition"] [data-summary-item]',
    );
    await expect(conditionItems).toHaveCount(2);
    await expect(conditionItems.nth(0)).toHaveAttribute('data-summary-item', 'condition-0');
    await expect(conditionItems.nth(1)).toHaveAttribute('data-summary-item', 'condition-1');

    const followUpItems = page.locator(
      '[data-summary-section="follow_up"] [data-summary-item]',
    );
    await expect(followUpItems.nth(0)).toContainText('Return in two weeks');
    await expect(followUpItems.nth(1)).toContainText('Return in four weeks');

    await expect(page.getByText('The visit did not cover warning signs.')).toBeVisible();
    await expect(page.getByText('Norvasc (generic: Amlodipine)')).toBeVisible();
    await expect(page.getByText('Amlodipine 5 mg', { exact: true })).toBeVisible();
    await expect(page.getByText(/Amlodipine 5 mg \(generic:/)).toHaveCount(0);

    await expect(page.getByText('Dose unconfirmed')).toBeVisible();
    await expect(page.getByText('Check the medicine pack or ask the clinician.')).toBeVisible();
    await expect(page.getByText('Similar medicine name')).toBeVisible();
    await expect(
      page.getByText('Check the medicine pack or ask the clinician which one to take.'),
    ).toBeVisible();
    await expect(page.getByText('Result not in this visit.')).toBeVisible();
    await expect(page.getByText('Corrected', { exact: true })).toBeVisible();
    await expect(
      page.getByText('The clinician corrected this instruction later.'),
    ).toBeVisible();
    await expect(page.getByText('Unverified medicine')).toBeVisible();
    await expect(
      page.getByText(
        'This medicine is not in the medicine reference. Check the pack or ask the clinician.',
      ),
    ).toBeVisible();

    const sourceButton = page.getByRole('button', {
      name: /Please do a fasting blood sugar test before you come back in two weeks/,
    });
    await expect(sourceButton).toContainText('Clinician · 00:42');
    await sourceButton.click();

    const dialog = page.getByRole('dialog', { name: 'Source in transcript' });
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText(
      'Please do a fasting blood sugar test before you come back in two weeks.',
    );
    await expect(dialog).toContainText('00:42');
    const playButton = dialog.getByRole('button', { name: 'Play segment (00:42)' });
    await expect(playButton).toBeVisible();
    await playButton.click();
    await expect(dialog.getByText('Playing from 00:42')).toBeVisible();
    await expectNoHorizontalOverflow(page);

    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);

    // Keyboard tab navigation switches the Explanation/Transcript tabs.
    await page.getByRole('tab', { name: 'Explanation' }).focus();
    await page.keyboard.press('ArrowRight');
    await expect(page.getByRole('tab', { name: 'Transcript' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    await expectState(page, 'transcript');
    await expect(page.getByText('Take one tablet after breakfast.')).toBeVisible();
    await page.keyboard.press('ArrowLeft');
    await expect(page.getByRole('tab', { name: 'Explanation' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    await expectState(page, 'visit_summary');

    const summaryCall = api.calls.find((call) => call.path.endsWith('/summary'));
    expect(summaryCall?.headers.authorization).toBe(`Bearer ${ACCESS_TOKEN}`);
    expect(summaryCall?.headers['x-session-key']).toBe(SESSION_KEY);
    expect(summaryCall?.headers['x-correlation-id']).toBeTruthy();
  });

  test('shows the audio-expired copy in summary evidence while keeping quote and timestamp', async ({
    page,
  }) => {
    await seedFlow(page);
    await installFakeAudio(page);
    await mockChatApi(page, {
      summary: sequence([
        json(200, { summary: visitSummary(), items: richSummaryItems() }),
      ]),
      audio: sequence([
        json(410, errorEnvelope('recording_expired', 'Recording audio expired.', false)),
      ]),
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'visit_summary');
    await page
      .getByRole('button', { name: /Quoted line for medicine-brand/ })
      .click();

    const dialog = page.getByRole('dialog', { name: 'Source in transcript' });
    await expect(dialog).toBeVisible();
    await expect(
      dialog.getByText('Audio expired. The transcript is kept for 14 days.'),
    ).toBeVisible();
    await expect(dialog.getByText('Quoted line for medicine-brand')).toBeVisible();
    await expect(dialog).toContainText('00:42');
    await expect(dialog.getByRole('button', { name: /Play segment/ })).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
  });

  test('shows fixed empty-section copy for sections with no item', async ({ page }) => {
    await seedFlow(page);
    await mockChatApi(page, {
      summary: sequence([
        json(200, {
          summary: visitSummary(),
          items: [summaryItem('condition-only', 'condition', 0, { text: 'High blood pressure' })],
        }),
      ]),
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'visit_summary');
    await expect(page.getByText('High blood pressure')).toBeVisible();
    await expect(page.getByText('The visit did not cover tests.')).toBeVisible();
    await expect(page.getByText('No medicine was mentioned.')).toBeVisible();
    await expect(page.getByText('The visit did not cover follow-up.')).toBeVisible();
    await expect(page.getByText('The visit did not cover warning signs.')).toBeVisible();
  });

  test('shows the no-clinician-instructions notice with zero items and keeps the Transcript tab', async ({
    page,
  }) => {
    await seedFlow(page);
    await mockChatApi(page);
    await page.goto(CHAT_ROUTE);
    await expectState(page, 'no_instructions');
    await expect(
      page.getByText('No clinician instructions were found in this recording.'),
    ).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Condition' })).toHaveCount(0);
    await expect(page.getByText('No medicine was mentioned.')).toHaveCount(0);
    await expect(page.getByRole('textbox')).toHaveCount(0);
    await expect(page.getByRole('tab', { name: 'Transcript' })).toBeVisible();
    await openTranscriptTab(page);
    await expect(page.getByText('Take one tablet after breakfast.')).toBeVisible();
  });

  test('shows Extraction pending with the Building the visit summary step and readable transcript', async ({
    page,
  }) => {
    await seedFlow(page);
    await installFakeAudio(page);
    let summaryCalls = 0;
    const api = await mockChatApi(page, {
      consultation: () => json(200, consultation({ status: 'processing' })),
      transcript: () => json(200, { segments: transcripts() }),
      summary: () => {
        summaryCalls += 1;
        if (summaryCalls === 1) {
          return json(
            409,
            errorEnvelope('summary_pending', 'Visit summary is pending.', true),
          );
        }
        return json(200, {
          summary: visitSummary(),
          items: [summaryItem('condition-1', 'condition', 0, { text: 'Higher blood pressure' })],
        });
      },
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'extraction_pending');
    await expect(
      page.getByRole('heading', { name: 'Building your visit summary' }),
    ).toBeVisible();
    const steps = page.locator('ol[aria-label="Processing steps"] > li');
    await expect(steps).toHaveCount(3);
    await expect(steps.nth(0)).toContainText('Transcribing');
    await expect(steps.nth(0)).toContainText('Done');
    await expect(steps.nth(1)).toContainText('Building the visit summary');
    await expect(steps.nth(1)).toContainText('In progress');
    await expect(steps.nth(1)).toHaveAttribute('aria-current', 'step');
    await expect(steps.nth(2)).toContainText('Writing the explanation');
    await expect(steps.nth(2)).toContainText('Waiting');
    await expect(page.getByRole('heading', { name: 'Condition' })).toHaveCount(0);
    await expect(page.getByRole('textbox')).toHaveCount(0);
    await expect(page.getByRole('tab', { name: 'Transcript' })).toBeVisible();

    await openTranscriptTab(page);
    await page.getByRole('button', { name: /Take one tablet after breakfast/ }).click();
    await expect(page.getByText('Playing from 00:42')).toBeVisible();

    await page.getByRole('tab', { name: 'Explanation' }).click();
    await expectState(page, 'visit_summary', 6000);
    await expect(page.getByText('Higher blood pressure')).toBeVisible();
    const summaryCall = api.calls.find((call) => call.path.endsWith('/summary'));
    expect(summaryCall?.headers.authorization).toBe(`Bearer ${ACCESS_TOKEN}`);
  });

  test('shows Extraction failed, retries through C-028, and returns to failed on repeated failure', async ({
    page,
  }) => {
    await seedFlow(page);
    await installFakeAudio(page);
    let consultationStatus: 'failed' | 'processing' = 'failed';
    const api = await mockChatApi(page, {
      consultation: () => json(200, consultation({ status: consultationStatus })),
      transcript: () => json(200, { segments: transcripts() }),
      summary: () =>
        json(409, errorEnvelope('summary_failed', 'Visit summary extraction failed.', true)),
      retrySummary: () => {
        consultationStatus = 'processing';
        return json(202, consultation({ status: 'processing' }));
      },
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'extraction_failed');
    await expect(
      page.getByRole('heading', { name: 'Visit summary unavailable' }),
    ).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retry summary' })).toBeEnabled();
    await expect(page.getByRole('heading', { name: 'Condition' })).toHaveCount(0);
    await expect(page.getByRole('textbox')).toHaveCount(0);

    await openTranscriptTab(page);
    await expect(page.getByText('Take one tablet after breakfast.')).toBeVisible();
    await page.getByRole('tab', { name: 'Explanation' }).click();
    await expectState(page, 'extraction_failed');

    await page.getByRole('button', { name: 'Retry summary' }).click();
    await expectState(page, 'extraction_pending');
    await expect(
      page.getByRole('heading', { name: 'Building your visit summary' }),
    ).toBeVisible();

    const retryCall = api.calls.find((call) => call.path.endsWith('/summary/retry'));
    expect(retryCall?.method).toBe('POST');
    expect(retryCall?.headers.authorization).toBe(`Bearer ${ACCESS_TOKEN}`);
    expect(retryCall?.headers['x-session-key']).toBe(SESSION_KEY);

    consultationStatus = 'failed';
    await expectState(page, 'extraction_failed', 6000);
    await expect(
      page.getByRole('heading', { name: 'Visit summary unavailable' }),
    ).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retry summary' })).toBeEnabled();
    await expect(page.getByRole('heading', { name: 'Condition' })).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
  });
});

test.describe('Consultation Chat offline and deletion follow-ups (C-007)', () => {
  test('hides tabs and summary scaffolding while offline, then restores the ready summary', async ({
    page,
  }) => {
    await seedFlow(page);
    await mockChatApi(page, {
      summary: () => json(200, { summary: visitSummary(), items: richSummaryItems() }),
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'visit_summary');
    await expect(page.getByRole('tab', { name: 'Explanation' })).toBeVisible();
    await expect(page.getByText('Norvasc (generic: Amlodipine)')).toBeVisible();

    await setBrowserOnline(page, false);
    await expectState(page, 'offline');
    await expect(page.getByText("You're offline")).toBeVisible();
    await expect(page.getByRole('tab')).toHaveCount(0);
    await expect(page.getByText('Visit summary')).toHaveCount(0);
    await expect(page.getByText('Norvasc (generic: Amlodipine)')).toHaveCount(0);
    await expect(page.getByRole('heading', { name: 'Condition' })).toHaveCount(0);
    await expect(page.getByText('The visit did not cover warning signs.')).toHaveCount(0);
    await expectNoHorizontalOverflow(page);

    await setBrowserOnline(page, true);
    await expectState(page, 'visit_summary');
    await expect(page.getByRole('tab', { name: 'Explanation' })).toBeVisible();
    await expect(page.getByText('Norvasc (generic: Amlodipine)')).toBeVisible();
    await expectNoHorizontalOverflow(page);
  });

  test('deletes the consultation through C-007 with confirmation, error retry, and Deleted state', async ({
    page,
  }) => {
    await seedFlow(page);
    let deleteAttempts = 0;
    const api = await mockChatApi(page, {
      summary: () => json(200, { summary: visitSummary(), items: richSummaryItems() }),
      deleteConsultation: () => {
        deleteAttempts += 1;
        if (deleteAttempts === 1) {
          return json(500, errorEnvelope('internal_error', 'The server failed.', true));
        }
        return json(200, consultation({ status: 'deleted' }));
      },
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'visit_summary');

    await page.getByRole('button', { name: 'Delete consultation' }).click();
    const dialog = page.getByRole('dialog', { name: 'Delete this consultation?' });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused();
    await dialog.getByRole('button', { name: 'Cancel' }).click();
    await expect(dialog).toHaveCount(0);
    expect(api.calls.filter((call) => call.method === 'DELETE')).toHaveLength(0);

    await page.getByRole('button', { name: 'Delete consultation' }).click();
    await page.getByRole('dialog', { name: 'Delete this consultation?' }).getByRole('button', { name: 'Delete' }).click();
    await expect(
      page.getByRole('dialog', { name: 'Delete this consultation?' }).getByRole('alert'),
    ).toContainText(
      "We couldn't delete this consultation. Check your connection and try again.",
    );
    expect(api.calls.filter((call) => call.method === 'DELETE')).toHaveLength(1);

    await page.getByRole('dialog', { name: 'Delete this consultation?' }).getByRole('button', { name: 'Delete' }).click();
    await expectState(page, 'deleted');
    await expect(
      page.getByRole('heading', { name: 'This consultation was deleted' }),
    ).toBeVisible();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Delete consultation' })).toHaveCount(0);
    await expect(page.getByRole('tab')).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Go to History' })).toHaveAttribute(
      'href',
      '/consultations',
    );
    const deleteCall = api.calls.find((call) => call.method === 'DELETE' && call.path.endsWith('/content'));
    expect(deleteCall?.headers.authorization).toBe(`Bearer ${ACCESS_TOKEN}`);
    expect(deleteCall?.headers['x-session-key']).toBe(SESSION_KEY);
    await expectNoHorizontalOverflow(page);
  });
});

function explanationRecord(overrides: Record<string, unknown> = {}) {
  return {
    id: 'explanation-playwright',
    consultationId: CONSULTATION_ID,
    language: 'en-NG',
    status: 'ready',
    createdAt: '2026-12-14T10:07:00Z',
    updatedAt: '2026-12-14T10:07:30Z',
    ...overrides,
  };
}

function explanationCitation(
  id: string,
  statementId: string,
  overrides: Record<string, unknown> = {},
) {
  return {
    id,
    statementId,
    segmentId: 'seg-1',
    medicineReferenceId: null,
    referenceField: null,
    quote: 'Take one tablet after breakfast.',
    quoteTranslation: null,
    quoteLanguage: 'en-NG',
    createdAt: '2026-12-14T10:07:30Z',
    quoteStartSeconds: 42,
    ...overrides,
  };
}

function referenceCitation(
  id: string,
  statementId: string,
  overrides: Record<string, unknown> = {},
) {
  return explanationCitation(id, statementId, {
    segmentId: null,
    medicineReferenceId: 'ref-1',
    referenceField: 'warnings',
    quote: 'Take with food.',
    quoteLanguage: null,
    quoteStartSeconds: null,
    ...overrides,
  });
}

function explanationStatement(
  id: string,
  section: string,
  position: number,
  text: string,
  citations: Array<Record<string, unknown>>,
  overrides: Record<string, unknown> = {},
) {
  return {
    id,
    explanationId: 'explanation-playwright',
    section,
    text,
    position,
    createdAt: '2026-12-14T10:07:30Z',
    citations,
    ...overrides,
  };
}

function standardExplanationStatements() {
  return [
    explanationStatement(
      'statement-condition',
      'condition',
      0,
      'Your blood pressure is higher than normal today.',
      [explanationCitation('citation-condition', 'statement-condition')],
    ),
    explanationStatement(
      'statement-medicine',
      'medicines',
      0,
      'Norvasc (generic: Amlodipine) - take one tablet after breakfast.',
      [
        explanationCitation('citation-medicine-transcript', 'statement-medicine'),
        referenceCitation('citation-medicine-reference', 'statement-medicine'),
      ],
    ),
    explanationStatement(
      'statement-warning',
      'warning_signs',
      0,
      'Return right away if you feel dizzy or have chest pain.',
      [explanationCitation('citation-warning', 'statement-warning')],
    ),
  ];
}

function explanationResponse(statements = standardExplanationStatements()) {
  return { explanation: explanationRecord(), statements };
}

async function expectExplanationState(page: Page, state: string, timeout?: number) {
  await expect(page.locator('main')).toHaveAttribute('data-explanation-state', state, {
    timeout,
  });
}

test.describe('Consultation Chat grounded explanation states (FEAT-005, C-018, C-020)', () => {
  test('keeps the pending notice above the summary, then replaces it with ordered sections, citations, and empty-section copy', async ({
    page,
  }) => {
    await seedFlow(page);
    const api = await mockChatApi(page, {
      summary: () => json(200, { summary: visitSummary(), items: richSummaryItems() }),
      explanation: sequence([
        json(
          409,
          errorEnvelope('explanation_pending', 'Explanation is still generating.', false),
        ),
        json(200, explanationResponse()),
      ]),
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'visit_summary');
    await expectExplanationState(page, 'pending');
    await expect(page.getByRole('heading', { name: 'Writing your explanation' })).toBeVisible();
    await expect(
      page.getByText('The visit summary stays below until it is ready.'),
    ).toBeVisible();
    await expect(page.getByText('Norvasc (generic: Amlodipine)')).toBeVisible();
    await expect(page.locator('[data-explanation="ready"]')).toHaveCount(0);

    await expectState(page, 'explanation', 6000);
    await expect(page.getByRole('heading', { name: 'Writing your explanation' })).toHaveCount(0);
    await expect(page.getByRole('heading', { name: 'Visit summary' })).toHaveCount(0);
    await expect(page.getByText('Dose unconfirmed')).toHaveCount(0);

    const headings = page.locator('[data-explanation="ready"] h3');
    await expect(headings).toHaveText([
      'Condition',
      'Tests',
      'Medicines',
      'Follow-up',
      'Warning signs',
    ]);
    await expect(
      page.getByText('Your blood pressure is higher than normal today.'),
    ).toBeVisible();
    await expect(
      page.getByText('Norvasc (generic: Amlodipine) - take one tablet after breakfast.'),
    ).toBeVisible();
    await expect(page.getByText('The visit did not cover tests.')).toBeVisible();
    await expect(page.getByText('The visit did not cover follow-up.')).toBeVisible();
    await expect(page.getByText('General medicine information')).toBeVisible();
    await expect(page.getByText('Take with food.')).toBeVisible();
    await expect(
      page.getByRole('textbox', { name: 'Ask a question about your visit' }),
    ).toBeVisible();
    await expect(page.getByRole('tab', { name: 'Transcript' })).toBeVisible();
    await expectNoHorizontalOverflow(page);

    const explanationCalls = api.calls.filter(
      (call) => call.path === '/consultations/' + CONSULTATION_ID + '/explanation',
    );
    expect(explanationCalls.length).toBeGreaterThanOrEqual(2);
    expect(explanationCalls[0].method).toBe('GET');
    expect(explanationCalls[0].search).toBe('?language=en-NG');
    expect(explanationCalls[0].headers.authorization).toBe('Bearer ' + ACCESS_TOKEN);
    expect(explanationCalls[0].headers['x-session-key']).toBe(SESSION_KEY);
    expect(explanationCalls[0].headers['x-correlation-id']).toBeTruthy();

    const stored = await page.evaluate(() => ({
      flow: sessionStorage.getItem('medclarity.consultationFlow'),
      key: localStorage.getItem('medclarity.sessionKey'),
    }));
    expect(stored.flow).not.toContain('blood pressure');
    expect(stored.key).toBe(SESSION_KEY);

    await page.getByRole('tab', { name: 'Transcript' }).click();
    await expectState(page, 'transcript');
    await expect(
      page.getByRole('button', { name: /Hear this line from 00:42/ }),
    ).toBeVisible();
    await page.getByRole('tab', { name: 'Explanation' }).click();
    await expectState(page, 'explanation');
  });

  test('renders every settled explanation statement convention and leaves unsupported sections empty', async ({
    page,
  }) => {
    await seedFlow(page);
    const statements = [
      explanationStatement(
        'statement-test',
        'tests',
        0,
        'The blood sugar test was done. The result is not in this visit.',
        [explanationCitation('citation-test', 'statement-test')],
      ),
      explanationStatement(
        'statement-unconfirmed',
        'medicines',
        0,
        'Norvasc (generic: Amlodipine). The dose was not clear in this recording. Check the medicine pack or ask the clinician.',
        [explanationCitation('citation-unconfirmed', 'statement-unconfirmed')],
      ),
      explanationStatement(
        'statement-similar',
        'medicines',
        1,
        'Amlodipine 5 mg. This name is similar to another medicine mentioned in this recording. Check the medicine pack or ask the clinician which one to take.',
        [explanationCitation('citation-similar', 'statement-similar')],
      ),
      explanationStatement(
        'statement-unverified',
        'medicines',
        2,
        'Herbal mix. This medicine is not in the medicine reference. Check the pack or ask the clinician.',
        [explanationCitation('citation-unverified', 'statement-unverified')],
      ),
      explanationStatement(
        'statement-ambiguous',
        'medicines',
        3,
        "The clinician's meaning here is unclear. Ask the clinician to explain it.",
        [
          explanationCitation('citation-ambiguous', 'statement-ambiguous', {
            segmentId: 'seg-2',
            quote: '...should I take the other one at night?',
            quoteStartSeconds: 68,
          }),
        ],
      ),
      explanationStatement(
        'statement-reference-dose',
        'medicines',
        4,
        'Amlodipine can be taken at any time of day.',
        [
          referenceCitation('citation-reference-dose', 'statement-reference-dose', {
            referenceField: 'dose',
            quote: 'Once daily.',
          }),
        ],
      ),
      explanationStatement(
        'statement-corrected',
        'follow_up',
        0,
        'The clinician first said return in two weeks, then corrected it later to return in four weeks.',
        [
          explanationCitation('citation-corrected-1', 'statement-corrected'),
          explanationCitation('citation-corrected-2', 'statement-corrected', {
            segmentId: 'seg-1',
            quote: 'Take one tablet after breakfast.',
            quoteStartSeconds: 42,
          }),
        ],
      ),
      explanationStatement(
        'statement-incomplete',
        'warning_signs',
        0,
        'The recording ended before this instruction was finished. Check with the clinician before acting on it.',
        [explanationCitation('citation-incomplete', 'statement-incomplete')],
      ),
    ];
    await mockChatApi(page, {
      summary: () => json(200, { summary: visitSummary(), items: richSummaryItems() }),
      explanation: () => json(200, explanationResponse(statements)),
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'explanation');
    await expect(page.getByText('The visit did not cover the condition.')).toBeVisible();
    await expect(page.getByText('No clinician instructions were found in this recording.')).toHaveCount(0);
    await expect(page.getByText(/The result is not in this visit\./)).toBeVisible();
    await expect(
      page.getByText(
        'The dose was not clear in this recording. Check the medicine pack or ask the clinician.',
        { exact: false },
      ),
    ).toBeVisible();
    await expect(
      page.getByText(
        'This name is similar to another medicine mentioned in this recording. Check the medicine pack or ask the clinician which one to take.',
      ),
    ).toBeVisible();
    await expect(
      page.getByText(
        'This medicine is not in the medicine reference. Check the pack or ask the clinician.',
      ),
    ).toBeVisible();
    await expect(
      page.getByText("The clinician's meaning here is unclear. Ask the clinician to explain it."),
    ).toBeVisible();
    await expect(page.getByText('Once daily.')).toBeVisible();
    await expect(
      page.getByText(
        'The clinician first said return in two weeks, then corrected it later to return in four weeks.',
      ),
    ).toBeVisible();
    await expect(
      page.getByText(
        'The recording ended before this instruction was finished. Check with the clinician before acting on it.',
      ),
    ).toBeVisible();
    await expect(page.getByRole('tab', { name: 'Transcript' })).toBeVisible();
    await expect(
      page.getByRole('textbox', { name: 'Ask a question about your visit' }),
    ).toBeVisible();
    await expectNoHorizontalOverflow(page);
  });

  test('opens transcript and reference citation evidence with playback or general medicine labelling', async ({
    page,
  }) => {
    await seedFlow(page);
    await installFakeAudio(page);
    const api = await mockChatApi(page, {
      summary: () => json(200, { summary: visitSummary(), items: richSummaryItems() }),
      explanation: () => json(200, explanationResponse()),
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'explanation');

    const transcriptCitation = page.locator(
      '[data-explanation-citation="citation-medicine-transcript"]',
    );
    await expect(transcriptCitation).toContainText('Take one tablet after breakfast.');
    await expect(transcriptCitation).toContainText('00:42');
    await transcriptCitation.click();

    const transcriptDialog = page.getByRole('dialog', { name: 'Source in transcript' });
    await expect(transcriptDialog).toBeVisible();
    await expect(transcriptDialog).toContainText('Take one tablet after breakfast.');
    await expect(transcriptDialog).toContainText('00:42');
    await transcriptDialog.getByRole('button', { name: 'Play segment (00:42)' }).click();
    await expect(transcriptDialog.getByText('Playing from 00:42')).toBeVisible();
    const audioState = await page.evaluate(() => {
      const target = window as unknown as {
        __chatAudios?: Array<{ currentTime: number; playCalls: number }>;
      };
      return target.__chatAudios?.[0];
    });
    expect(audioState?.currentTime).toBe(42);
    expect(audioState?.playCalls).toBe(1);
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);

    const audioCallsAfterTranscript = api.calls.filter((call) =>
      call.path.endsWith('/recording/audio'),
    ).length;
    const referenceCitation = page.locator(
      '[data-explanation-citation="citation-medicine-reference"]',
    );
    await expect(referenceCitation).toContainText('General medicine information');
    await referenceCitation.click();
    const referenceDialog = page.getByRole('dialog', {
      name: 'General medicine information',
    });
    await expect(referenceDialog).toBeVisible();
    await expect(referenceDialog).toContainText('Take with food.');
    await expect(referenceDialog).not.toContainText('00:42');
    await expect(referenceDialog.getByRole('button', { name: /Play segment/ })).toHaveCount(0);
    await expect(referenceDialog.getByText(/Audio expired/)).toHaveCount(0);
    const audioCallsAfterReference = api.calls.filter((call) =>
      call.path.endsWith('/recording/audio'),
    ).length;
    expect(audioCallsAfterReference).toBe(audioCallsAfterTranscript);
    await expectNoHorizontalOverflow(page);
  });

  test('shows the audio-expired copy for a transcript citation while keeping quote and timestamp', async ({
    page,
  }) => {
    await seedFlow(page);
    await installFakeAudio(page);
    await mockChatApi(page, {
      summary: () => json(200, { summary: visitSummary(), items: richSummaryItems() }),
      explanation: () => json(200, explanationResponse()),
      audio: sequence([
        json(410, errorEnvelope('recording_expired', 'Recording audio expired.', false)),
      ]),
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'explanation');
    await page.locator('[data-explanation-citation="citation-condition"]').click();

    const dialog = page.getByRole('dialog', { name: 'Source in transcript' });
    await expect(dialog).toBeVisible();
    await expect(
      dialog.getByText('Audio expired. The transcript is kept for 14 days.'),
    ).toBeVisible();
    await expect(dialog).toContainText('Take one tablet after breakfast.');
    await expect(dialog).toContainText('00:42');
    await expect(dialog.getByRole('button', { name: /Play segment/ })).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
  });

  test('shows Explanation unavailable above the summary and retries through C-020 with repeated failure', async ({
    page,
  }) => {
    await seedFlow(page);
    let explanationCalls = 0;
    const api = await mockChatApi(page, {
      summary: () => json(200, { summary: visitSummary(), items: richSummaryItems() }),
      explanation: () => {
        explanationCalls += 1;
        if (explanationCalls === 1) {
          return json(
            409,
            errorEnvelope('explanation_failed', 'Explanation generation failed.', true),
          );
        }
        if (explanationCalls === 2) {
          return json(
            409,
            errorEnvelope('explanation_pending', 'Explanation is still generating.', false),
          );
        }
        return json(
          409,
          errorEnvelope('explanation_failed', 'Explanation generation failed.', true),
        );
      },
    });

    await page.goto(CHAT_ROUTE);
    await expectState(page, 'visit_summary');
    await expectExplanationState(page, 'failed');
    await expect(
      page.getByRole('heading', { name: 'Explanation unavailable' }),
    ).toBeVisible();
    await expect(
      page.getByText('The visit summary stays below. Try again to see the explanation.'),
    ).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retry explanation' })).toBeEnabled();
    await expect(page.getByText('Norvasc (generic: Amlodipine)')).toBeVisible();
    await expect(page.getByText('Your blood pressure is higher than normal today.')).toHaveCount(0);
    await expect(page.getByRole('textbox')).toHaveCount(0);

    await page.getByRole('button', { name: 'Retry explanation' }).click();
    const retryCall = api.calls.find((call) => call.path.endsWith('/explanation/retry'));
    expect(retryCall?.method).toBe('POST');
    expect(retryCall?.headers.authorization).toBe('Bearer ' + ACCESS_TOKEN);
    expect(retryCall?.headers['x-session-key']).toBe(SESSION_KEY);
    await expectExplanationState(page, 'pending');
    await expect(page.getByRole('heading', { name: 'Writing your explanation' })).toBeVisible();
    await expect(page.getByText('Norvasc (generic: Amlodipine)')).toBeVisible();

    await expectExplanationState(page, 'failed', 6000);
    await expect(
      page.getByRole('heading', { name: 'Explanation unavailable' }),
    ).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retry explanation' })).toBeEnabled();
    await expect(page.getByText('Norvasc (generic: Amlodipine)')).toBeVisible();
    await expect(page.getByText('Your blood pressure is higher than normal today.')).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
  });

  test('keeps the no-clinician-instructions notice without requesting C-018 and clears explanation while offline', async ({
    page,
  }) => {
    await seedFlow(page);
    const api = await mockChatApi(page);
    await page.goto(CHAT_ROUTE);
    await expectState(page, 'no_instructions');
    await expect(
      page.getByText('No clinician instructions were found in this recording.'),
    ).toBeVisible();
    expect(
      api.calls.filter((call) => call.path.endsWith('/explanation')),
    ).toHaveLength(0);

    await page.unroute(API_PATTERN);
    await mockChatApi(page, {
      summary: () => json(200, { summary: visitSummary(), items: richSummaryItems() }),
      explanation: () => json(200, explanationResponse()),
    });
    await page.goto(CHAT_ROUTE);
    await expectState(page, 'explanation');
    await expect(
      page.getByText('Your blood pressure is higher than normal today.'),
    ).toBeVisible();

    await setBrowserOnline(page, false);
    await expectState(page, 'offline');
    await expect(
      page.getByText('Your blood pressure is higher than normal today.'),
    ).toHaveCount(0);
    await expect(page.getByRole('tab')).toHaveCount(0);

    await setBrowserOnline(page, true);
    await expectState(page, 'explanation', 6000);
    await expect(
      page.getByText('Your blood pressure is higher than normal today.'),
    ).toBeVisible();
    await expectNoHorizontalOverflow(page);
  });
});

