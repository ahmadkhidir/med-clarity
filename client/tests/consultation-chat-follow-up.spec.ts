import { expect, test, type Page, type Route } from '@playwright/test';

/**
 * Consultation Chat follow-up conversation journeys (FEAT-006, FEAT-009, C-022, C-023,
 * screen 04-consultation-chat): empty hint, answer citations and evidence, failure retry
 * with request token reuse, rate-limit waiting, refusal/escalation/emergency cards,
 * dismissal persistence across reload, offline composer, and consent blocking.
 */

const API_PATTERN = /^http:\/\/(localhost|127\.0\.0\.1):8000\/consultations\//;
const ACCESS_TOKEN = 'signed-token-followup';
const SESSION_KEY = 'session-key-followup';
const CONSULTATION_ID = 'consult-followup';
const CHAT_ROUTE = `/consultations/${CONSULTATION_ID}`;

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

function recording() {
  return {
    id: 'recording-followup',
    status: 'transcribed',
    durationSeconds: 372,
    mimeType: 'audio/webm',
    sizeBytes: 2048,
    rejectionReason: null,
    uploadedAt: '2026-12-14T10:00:00Z',
    expiresAt: '2026-12-15T10:00:00Z',
  };
}

function transcripts() {
  return [
    {
      id: 'seg-1',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-followup',
      speaker: 'clinician',
      startSeconds: 42,
      endSeconds: 55,
      text: 'Take one tablet after breakfast.',
      confidence: 0.91,
      unclear: false,
      createdAt: '2026-12-14T10:05:00Z',
    },
  ];
}

function visitSummary() {
  return {
    id: 'summary-followup',
    consultationId: CONSULTATION_ID,
    status: 'ready',
    createdAt: '2026-12-14T10:06:00Z',
    updatedAt: '2026-12-14T10:06:00Z',
  };
}

function summaryItems() {
  return [
    {
      id: 'medicine-1',
      summaryId: 'summary-followup',
      section: 'medicines',
      text: 'Amlodipine 5 mg',
      position: 0,
      flags: [],
      genericName: 'Amlodipine',
      createdAt: '2026-12-14T10:06:00Z',
      sources: [
        {
          id: 'source-1',
          summaryItemId: 'medicine-1',
          segmentId: 'seg-1',
          quote: 'Take one tablet after breakfast.',
        },
      ],
    },
  ];
}

function explanationResponse() {
  return {
    explanation: {
      id: 'explanation-followup',
      consultationId: CONSULTATION_ID,
      language: 'en-NG',
      status: 'ready',
      createdAt: '2026-12-14T10:07:00Z',
      updatedAt: '2026-12-14T10:07:30Z',
    },
    statements: [
      {
        id: 'statement-1',
        explanationId: 'explanation-followup',
        section: 'medicines',
        text: 'Take one tablet after breakfast.',
        position: 0,
        createdAt: '2026-12-14T10:07:30Z',
        citations: [
          {
            id: 'explanation-citation-1',
            statementId: 'statement-1',
            segmentId: 'seg-1',
            medicineReferenceId: null,
            referenceField: null,
            quote: 'Take one tablet after breakfast.',
            quoteTranslation: null,
            quoteLanguage: 'en-NG',
            createdAt: '2026-12-14T10:07:30Z',
            quoteStartSeconds: 42,
          },
        ],
      },
    ],
  };
}

function patientMessage(text = 'When should I take it?', id = 'msg-q') {
  return {
    id,
    consultationId: CONSULTATION_ID,
    role: 'patient',
    kind: 'question',
    text,
    language: 'en-NG',
    classification: null,
    reason: null,
    nextStep: null,
    createdAt: '2026-12-17T10:00:00Z',
  };
}

function agentReply(
  id: string,
  kind: string,
  classification: string,
  text: string,
  overrides: Record<string, unknown> = {},
) {
  return {
    id,
    consultationId: CONSULTATION_ID,
    role: 'agent',
    kind,
    text,
    language: 'en-NG',
    classification,
    reason: 'Answered from this visit.',
    nextStep: kind === 'answer' ? null : 'Ask the clinician.',
    createdAt: '2026-12-17T10:00:01Z',
    ...overrides,
  };
}

function transcriptCitation(id: string, messageId: string) {
  return {
    id,
    messageId,
    segmentId: 'seg-1',
    medicineReferenceId: null,
    referenceField: null,
    quote: 'Take one tablet after breakfast.',
    quoteTranslation: null,
    quoteLanguage: 'en-NG',
    createdAt: '2026-12-17T10:00:01Z',
    quoteStartSeconds: 42,
  };
}

function referenceCitation(id: string, messageId: string) {
  return {
    id,
    messageId,
    segmentId: null,
    medicineReferenceId: 'ref-1',
    referenceField: 'uses',
    quote: 'Take with food.',
    quoteTranslation: null,
    quoteLanguage: null,
    createdAt: '2026-12-17T10:00:01Z',
    quoteStartSeconds: null,
  };
}

type Reply =
  | {
      kind: 'json';
      status: number;
      body: unknown;
      delayMs?: number;
      headers?: Record<string, string>;
    }
  | { kind: 'audio'; bytes: number[] };

function json(
  status: number,
  body: unknown,
  options: { delayMs?: number; headers?: Record<string, string> } = {},
): Reply {
  return { kind: 'json', status, body, ...options };
}

function errorEnvelope(code: string, message: string, retryable: boolean) {
  return { error: { code, message, correlationId: 'corr-server', retryable } };
}

function sequence(replies: Reply[]): () => Reply {
  let index = 0;
  return () => {
    const reply = replies[Math.min(index, replies.length - 1)];
    index += 1;
    return reply;
  };
}

interface RecordedCall {
  method: string;
  path: string;
  headers: Record<string, string>;
  body: string | null;
}

interface MockOptions {
  conversation?: () => Reply;
  askFollowUp?: () => Reply;
}

async function mockFollowUpApi(page: Page, options: MockOptions = {}) {
  const conversationReply =
    options.conversation ?? sequence([json(200, { messages: [] })]);
  const askReply =
    options.askFollowUp ??
    sequence([json(502, errorEnvelope('provider_unavailable', 'Provider failed.', true))]);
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
      'access-control-expose-headers':
        'content-type, content-range, accept-ranges, retry-after',
    };
    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: corsHeaders });
      return;
    }
    calls.push({
      method: request.method(),
      path: url.pathname,
      headers: request.headers(),
      body: request.postData(),
    });
    const fulfill = async (reply: Reply) => {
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
      if (reply.delayMs) await new Promise((resolve) => setTimeout(resolve, reply.delayMs));
      await route.fulfill({
        status: reply.status,
        headers: {
          ...corsHeaders,
          'content-type': 'application/json',
          ...reply.headers,
        },
        body: JSON.stringify(reply.body),
      });
    };

    if (url.pathname === `/consultations/${CONSULTATION_ID}` && request.method() === 'GET') {
      await fulfill(json(200, consultation()));
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/recording/status` &&
      request.method() === 'GET'
    ) {
      await fulfill(json(200, { recording: recording() }));
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/transcript` &&
      request.method() === 'GET'
    ) {
      await fulfill(json(200, { segments: transcripts() }));
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/summary` &&
      request.method() === 'GET'
    ) {
      await fulfill(json(200, { summary: visitSummary(), items: summaryItems() }));
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/explanation` &&
      request.method() === 'GET'
    ) {
      await fulfill(json(200, explanationResponse()));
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
      await fulfill(askReply());
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/recording/audio` &&
      request.method() === 'GET'
    ) {
      await fulfill({ kind: 'audio', bytes: [1, 2, 3, 4] });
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
    const target = window as unknown as { __followUpAudios?: Array<Record<string, unknown>> };
    target.__followUpAudios = [];
    class FakeAudio {
      src: string;
      currentTime = 0;
      paused = true;
      playCalls = 0;
      pauseCalls = 0;
      constructor(src: string) {
        this.src = src;
        target.__followUpAudios?.push(this as unknown as Record<string, unknown>);
      }
      addEventListener() {}
      removeEventListener() {}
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
    Object.defineProperty(window, 'Audio', { configurable: true, value: FakeAudio });
  });
}

async function waitForExplanation(page: Page) {
  await expect(page.locator('main')).toHaveAttribute('data-chat-state', 'explanation');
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

test.describe('Consultation Chat follow-up conversation (FEAT-006, C-022, C-023)', () => {
  test('shows the empty hint, sends a question, and opens transcript and reference citation evidence', async ({
    page,
  }) => {
    await seedFlow(page);
    await installFakeAudio(page);
    const reply = agentReply('msg-a', 'answer', 'answerable', 'Take one tablet after breakfast.');
    const api = await mockFollowUpApi(page, {
      conversation: sequence([json(200, { messages: [] })]),
      askFollowUp: () =>
        json(
          200,
          {
            patientMessage: patientMessage(),
            reply,
            citations: [transcriptCitation('msg-cit-t', reply.id), referenceCitation('msg-cit-r', reply.id)],
          },
          { delayMs: 150 },
        ),
    });
    await page.goto(CHAT_ROUTE);
    await waitForExplanation(page);
    await expect(page.getByText('Ask a question about what the clinician said.')).toBeVisible();
    const input = page.getByRole('textbox', { name: 'Ask a question about your visit' });
    await expect(input).toHaveAttribute('placeholder', 'Ask about this visit');
    const send = page.getByRole('button', { name: 'Send question' });
    await expect(send).toBeDisabled();
    await input.fill('When should I take it?');
    await send.click();

    const pending = page.locator('[data-pending-question="true"]');
    await expect(pending).toContainText('When should I take it?');
    await expect(pending).toContainText('Sending…');
    await expect(input).toBeDisabled();
    await expect(send).toBeDisabled();

    await expect(page.locator('[data-message-id="msg-a"]')).toBeVisible();
    const messageIds = await page.locator('[data-message-id]').evaluateAll((nodes) =>
      nodes.map((node) => (node as HTMLElement).dataset.messageId),
    );
    expect(messageIds).toEqual(['msg-q', 'msg-a']);

    const askCall = api.calls.find(
      (call) => call.path === `/consultations/${CONSULTATION_ID}/messages`,
    );
    expect(askCall?.method).toBe('POST');
    expect(askCall?.headers.authorization).toBe(`Bearer ${ACCESS_TOKEN}`);
    expect(askCall?.headers['x-session-key']).toBe(SESSION_KEY);
    expect(askCall?.headers['x-request-token']).toBeTruthy();
    expect(askCall?.headers['x-correlation-id']).toBeTruthy();
    expect(JSON.parse(askCall?.body ?? '{}')).toEqual({
      text: 'When should I take it?',
      language: 'en-NG',
    });

    await page.locator('[data-message-citation="msg-cit-t"]').click();
    const transcriptDialog = page.getByRole('dialog', { name: 'Source in transcript' });
    await expect(transcriptDialog.getByText('Take one tablet after breakfast.')).toBeVisible();
    await expect(transcriptDialog.getByText('00:42', { exact: true })).toBeVisible();
    await transcriptDialog.getByRole('button', { name: 'Play segment (00:42)' }).click();
    await expect(transcriptDialog.getByText('Playing from 00:42')).toBeVisible();
    const audioSnapshot = await page.evaluate(() => {
      const target = window as unknown as { __followUpAudios?: Array<{ currentTime: number }> };
      return target.__followUpAudios?.[0]?.currentTime ?? null;
    });
    expect(audioSnapshot).toBe(42);
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);

    await page.locator('[data-message-citation="msg-cit-r"]').click();
    const referenceDialog = page.getByRole('dialog', { name: 'General medicine information' });
    await expect(referenceDialog.getByText('Take with food.')).toBeVisible();
    await expect(referenceDialog.getByRole('button', { name: /Play segment/ })).toHaveCount(0);
    await expect(referenceDialog.getByText(/Audio expired/)).toHaveCount(0);

    const stored = await page.evaluate(() => ({
      flow: sessionStorage.getItem('medclarity.consultationFlow') ?? '',
      key: localStorage.getItem('medclarity.sessionKey'),
    }));
    expect(stored.flow).not.toContain('When should I take it?');
    expect(stored.flow).not.toContain('Take one tablet after breakfast.');
    expect(stored.key).toBe(SESSION_KEY);
    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(hasOverflow).toBe(false);
  });

  test('keeps the question on provider failure and retries with the same request token', async ({
    page,
  }) => {
    await seedFlow(page);
    const reply = agentReply('msg-a', 'answer', 'answerable', 'Take one tablet after breakfast.');
    const api = await mockFollowUpApi(page, {
      askFollowUp: sequence([
        json(502, errorEnvelope('provider_unavailable', 'Provider failed.', true)),
        json(200, {
          patientMessage: patientMessage(),
          reply,
          citations: [transcriptCitation('msg-cit-t', reply.id)],
        }),
      ]),
    });
    await page.goto(CHAT_ROUTE);
    await waitForExplanation(page);
    const input = page.getByRole('textbox', { name: 'Ask a question about your visit' });
    await input.fill('When should I take it?');
    await page.getByRole('button', { name: 'Send question' }).click();

    await expect(
      page.getByText('We could not get an answer just now. Your question was not sent. Try again.'),
    ).toBeVisible();
    await expect(page.locator('[data-message-kind="answer"]')).toHaveCount(0);
    await expect(page.locator('[data-pending-question="true"]')).toContainText(
      'When should I take it?',
    );
    await page.getByRole('button', { name: 'Try again' }).click();
    await expect(page.locator('[data-message-kind="answer"]')).toBeVisible();
    await expect(page.getByText('When should I take it?')).toHaveCount(1);

    const askCalls = api.calls.filter(
      (call) => call.path === `/consultations/${CONSULTATION_ID}/messages`,
    );
    expect(askCalls).toHaveLength(2);
    expect(askCalls[0].headers['x-request-token']).toBeTruthy();
    expect(askCalls[1].headers['x-request-token']).toBe(
      askCalls[0].headers['x-request-token'],
    );
    expect(askCalls[1].body).toBe(askCalls[0].body);
  });

  test('waits out a rate limit before retrying and reuses the pending token', async ({ page }) => {
    await seedFlow(page);
    const reply = agentReply('msg-a', 'answer', 'answerable', 'Take one tablet after breakfast.');
    const api = await mockFollowUpApi(page, {
      askFollowUp: sequence([
        json(429, errorEnvelope('rate_limited', 'Too many requests.', true), {
          headers: { 'Retry-After': '1' },
        }),
        json(200, {
          patientMessage: patientMessage(),
          reply,
          citations: [transcriptCitation('msg-cit-t', reply.id)],
        }),
      ]),
    });
    await page.goto(CHAT_ROUTE);
    await waitForExplanation(page);
    await page.getByRole('textbox', { name: 'Ask a question about your visit' }).fill(
      'When should I take it?',
    );
    await page.getByRole('button', { name: 'Send question' }).click();
    await expect(
      page.getByText('Too many questions at once. Wait a moment and try again.'),
    ).toBeVisible();
    const retry = page.getByRole('button', { name: 'Try again' });
    await expect(retry).toBeDisabled();
    await expect(retry).toBeEnabled({ timeout: 3000 });
    await retry.click();
    await expect(page.locator('[data-message-kind="answer"]')).toBeVisible();
    const askCalls = api.calls.filter(
      (call) => call.path === `/consultations/${CONSULTATION_ID}/messages`,
    );
    expect(askCalls).toHaveLength(2);
    expect(askCalls[1].headers['x-request-token']).toBe(
      askCalls[0].headers['x-request-token'],
    );
  });

  test('renders refusal, dose escalation, and pinned emergency cards across dismiss and reload', async ({
    page,
  }) => {
    await seedFlow(page);
    const refusal = agentReply(
      'msg-refusal',
      'refusal',
      'out_of_scope',
      'I cannot tell you whether to stop or change a medicine.',
      {
        reason: 'Stopping or changing a medicine can be unsafe without a clinician or pharmacist.',
        nextStep: 'Ask the clinician or pharmacist before you stop or change any medicine.',
        createdAt: '2026-12-17T10:01:01Z',
      },
    );
    const dose = agentReply(
      'msg-dose',
      'escalation',
      'unclear',
      'The visit did not state a dose for Amlodipine.',
      {
        reason: 'The dose was not clear in this recording.',
        nextStep: 'Check the medicine pack or ask the clinician.',
        createdAt: '2026-12-17T10:02:01Z',
      },
    );
    const emergency = agentReply('msg-emergency', 'emergency', 'emergency', 'This could be an emergency.', {
      reason: 'I cannot answer this from your visit.',
      nextStep: 'Call 112 now or go to the nearest emergency department.',
      createdAt: '2026-12-17T10:03:01Z',
    });
    const conversation = {
      messages: [
        { ...patientMessage('Can I stop my medicine?', 'q-1'), createdAt: '2026-12-17T10:01:00Z', citations: [] },
        { ...refusal, citations: [] },
        { ...patientMessage('How much should I take?', 'q-2'), createdAt: '2026-12-17T10:02:00Z', citations: [] },
        { ...dose, citations: [transcriptCitation('msg-cit-dose', dose.id)] },
        { ...patientMessage('I have chest pain', 'q-3'), createdAt: '2026-12-17T10:03:00Z', citations: [] },
        { ...emergency, citations: [] },
      ],
    };
    const api = await mockFollowUpApi(page, {
      conversation: () => json(200, conversation),
    });
    await page.goto(CHAT_ROUTE);
    await waitForExplanation(page);
    await expect(page.getByRole('heading', { name: 'Emergency help' })).toBeVisible();
    await expect(page.getByText('This could be an emergency.')).toBeVisible();
    const callLinks = page.getByRole('link', { name: 'Call 112' });
    await expect(callLinks).toHaveCount(1);
    await expect(callLinks).toHaveAttribute('href', 'tel:112');
    await expect(page.getByRole('heading', { name: 'Cannot answer that' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Ask the clinician or pharmacist' })).toBeVisible();
    await expect(page.getByText('Check the medicine pack or ask the clinician.')).toBeVisible();

    const doseCitation = page.locator(
      '[data-message-kind="escalation"] [data-message-citation="msg-cit-dose"]',
    );
    await doseCitation.click();
    const dialog = page.getByRole('dialog', { name: 'Source in transcript' });
    await expect(dialog.getByText('Take one tablet after breakfast.')).toBeVisible();
    await page.keyboard.press('Escape');

    await page.getByRole('button', { name: 'Dismiss' }).click();
    await expect(
      page.getByRole('button', { name: 'Emergency help — Call 112' }),
    ).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Emergency help' })).toHaveCount(0);
    const storedTrace = await page.evaluate(() =>
      sessionStorage.getItem('medclarity.emergencyDismissed'),
    );
    expect(storedTrace).toContain('msg-emergency');
    expect(storedTrace).not.toContain('chest pain');
    expect(storedTrace).not.toContain('This could be an emergency');

    await page.reload();
    await waitForExplanation(page);
    await expect(
      page.getByRole('button', { name: 'Emergency help — Call 112' }),
    ).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Emergency help' })).toHaveCount(0);
    const conversationCalls = api.calls.filter(
      (call) => call.path === `/consultations/${CONSULTATION_ID}/conversation`,
    );
    expect(conversationCalls.length).toBeGreaterThanOrEqual(2);

    await page.getByRole('button', { name: 'Emergency help — Call 112' }).click();
    await expect(page.getByRole('heading', { name: 'Emergency help' })).toBeVisible();
    const cleared = await page.evaluate(() =>
      sessionStorage.getItem('medclarity.emergencyDismissed'),
    );
    expect(cleared).toBeNull();
  });

  test('disables the composer offline while keeping the draft in memory and blocks on consent', async ({
    page,
  }) => {
    await seedFlow(page);
    const conversation = {
      messages: [
        { ...patientMessage(), citations: [] },
        {
          ...agentReply('msg-a', 'answer', 'answerable', 'Take one tablet after breakfast.'),
          citations: [transcriptCitation('msg-cit-t', 'msg-a')],
        },
      ],
    };
    const api = await mockFollowUpApi(page, {
      conversation: () => json(200, conversation),
    });
    await page.goto(CHAT_ROUTE);
    await waitForExplanation(page);
    const input = page.getByRole('textbox', { name: 'Ask a question about your visit' });
    await expect(page.getByText('When should I take it?')).toBeVisible();
    await input.fill('My draft question');

    await setBrowserOnline(page, false);
    await expect(page.locator('main')).toHaveAttribute('data-chat-state', 'offline');
    const offlineInput = page.getByRole('textbox', { name: 'Ask a question about your visit' });
    await expect(offlineInput).toBeDisabled();
    await expect(offlineInput).toHaveValue('My draft question');
    await expect(page.getByText("You're offline. Reconnect to ask a question.")).toBeVisible();
    await expect(page.getByText('When should I take it?')).toHaveCount(0);
    expect(
      api.calls.filter((call) => call.path.endsWith('/messages')),
    ).toHaveLength(0);

    await setBrowserOnline(page, true);
    await waitForExplanation(page);
    await expect(
      page.getByRole('textbox', { name: 'Ask a question about your visit' }),
    ).toHaveValue('My draft question');

    await page.unroute(API_PATTERN);
    await mockFollowUpApi(page, {
      conversation: () => json(403, errorEnvelope('consent_required', 'Consent required.', false)),
    });
    await page.reload();
    await waitForExplanation(page);
    await expect(
      page.getByText('Consent is needed before you can ask questions about this visit.'),
    ).toBeVisible();
    await expect(page.getByRole('textbox')).toHaveCount(0);
  });
});
