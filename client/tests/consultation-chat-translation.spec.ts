import { expect, test, type Page, type Route } from '@playwright/test';

/**
 * Consultation Chat language switching journey (screen 04-consultation-chat, FEAT-007,
 * C-018, C-019). Every API response is mocked deterministically; the Playwright projects
 * render the picker, translated explanation, audio-unavailable notice, and retry state at
 * Mobile, Phablet, Tablet, and Desktop.
 */

const API_PATTERN = /^http:\/\/(localhost|127\.0\.0\.1):8000\/consultations\//;
const ACCESS_TOKEN = 'signed-token-playwright';
const SESSION_KEY = 'session-key-playwright';
const CONSULTATION_ID = 'consult-playwright';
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
    id: 'recording-playwright',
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
      recordingId: 'recording-playwright',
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

function summaryItem(id: string, section: string, position: number, text: string) {
  return {
    id,
    summaryId: 'summary-playwright',
    section,
    text,
    position,
    flags: [],
    genericName: null,
    createdAt: '2026-12-14T10:06:00Z',
    sources: [
      {
        id: `source-${id}`,
        summaryItemId: id,
        segmentId: 'seg-1',
        quote: 'Take one tablet after breakfast.',
      },
    ],
  };
}

function richSummaryItems() {
  return [
    summaryItem('condition-1', 'condition', 0, 'Higher blood pressure today'),
    summaryItem('medicine-1', 'medicines', 0, 'Amlodipine 5 mg'),
  ];
}

function citation(id: string, statementId: string, quoteTranslation: string | null) {
  return {
    id,
    statementId,
    segmentId: 'seg-1',
    medicineReferenceId: null,
    referenceField: null,
    quote: 'Take one tablet after breakfast.',
    quoteTranslation,
    quoteLanguage: 'en-NG',
    createdAt: '2026-12-14T10:07:30Z',
    quoteStartSeconds: 42,
  };
}

function englishExplanation() {
  return {
    explanation: {
      id: 'explanation-en',
      consultationId: CONSULTATION_ID,
      language: 'en-NG',
      status: 'ready',
      createdAt: '2026-12-14T10:07:00Z',
      updatedAt: '2026-12-14T10:07:30Z',
    },
    statements: [
      {
        id: 'statement-en-condition',
        explanationId: 'explanation-en',
        section: 'condition',
        text: 'Your blood pressure is higher than normal today.',
        position: 0,
        createdAt: '2026-12-14T10:07:30Z',
        citations: [citation('citation-en-condition', 'statement-en-condition', null)],
      },
      {
        id: 'statement-en-medicine',
        explanationId: 'explanation-en',
        section: 'medicines',
        text: 'Amlodipine 5 mg - take one tablet after breakfast.',
        position: 0,
        createdAt: '2026-12-14T10:07:30Z',
        citations: [citation('citation-en-medicine', 'statement-en-medicine', null)],
      },
    ],
  };
}

function yorubaExplanation() {
  return {
    explanation: {
      id: 'explanation-yo',
      consultationId: CONSULTATION_ID,
      language: 'yo',
      status: 'ready',
      createdAt: '2026-12-14T10:08:00Z',
      updatedAt: '2026-12-14T10:08:30Z',
    },
    statements: [
      {
        id: 'statement-yo-condition',
        explanationId: 'explanation-yo',
        section: 'condition',
        text: 'Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.',
        position: 0,
        createdAt: '2026-12-14T10:08:30Z',
        citations: [
          citation('citation-yo-condition', 'statement-yo-condition', 'Yoruba quote translation.'),
        ],
      },
      {
        id: 'statement-yo-medicine',
        explanationId: 'explanation-yo',
        section: 'medicines',
        text: 'Amlodipine 5 mg - mu oogun kan lẹhin ounjẹ owurọ.',
        position: 0,
        createdAt: '2026-12-14T10:08:30Z',
        citations: [
          citation('citation-yo-medicine', 'statement-yo-medicine', 'Yoruba quote translation.'),
        ],
      },
    ],
  };
}

type Reply = { status: number; body: unknown };

function json(status: number, body: unknown): Reply {
  return { status, body };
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
  search: string;
}

async function mockApi(page: Page, translationReplies: Reply[]) {
  const nextTranslation = sequence(translationReplies);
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

    calls.push({ method: request.method(), path: url.pathname, search: url.search });
    const fulfill = async (reply: Reply) => {
      await route.fulfill({
        status: reply.status,
        headers: { ...corsHeaders, 'content-type': 'application/json' },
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
      await fulfill(
        json(200, {
          summary: {
            id: 'summary-playwright',
            consultationId: CONSULTATION_ID,
            status: 'ready',
            createdAt: '2026-12-14T10:06:00Z',
            updatedAt: '2026-12-14T10:06:00Z',
          },
          items: richSummaryItems(),
        }),
      );
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/explanation` &&
      request.method() === 'GET'
    ) {
      const language = url.searchParams.get('language');
      await fulfill(json(200, language === 'yo' ? yorubaExplanation() : englishExplanation()));
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/explanation/translations` &&
      request.method() === 'POST'
    ) {
      await fulfill(nextTranslation());
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/conversation` &&
      request.method() === 'GET'
    ) {
      await fulfill(json(200, { messages: [] }));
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

async function expectNoHorizontalOverflow(page: Page) {
  const hasOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(hasOverflow).toBe(false);
}

test.describe('Consultation Chat language switching (FEAT-007)', () => {
  test('switches to Yoruba with translated headings and quotes, and the audio-unavailable notice', async (
    { page },
    testInfo,
  ) => {
    await seedFlow(page);
    const { calls } = await mockApi(page, [json(200, yorubaExplanation())]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText('Your blood pressure is higher than normal today.')).toBeVisible();
    await expect(page.getByText('Condition')).toBeVisible();

    await page
      .getByRole('button', { name: 'Choose explanation language, current: English (Nigeria)' })
      .click();
    const dialog = page.getByRole('dialog', { name: 'Choose explanation language' });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole('radio', { name: 'English (Nigeria)' })).toBeDisabled();
    await expect(dialog.getByRole('radio', { name: 'English (Nigeria)' })).toBeChecked();
    await expect(dialog.getByRole('button', { name: 'Apply language' })).toBeDisabled();
    await dialog.getByRole('radio', { name: 'Yoruba' }).click();
    await expect(
      dialog.getByText('Audio is not available in Yoruba. You can listen in English.'),
    ).toBeVisible();
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${testInfo.outputDir}/translation-picker.png` });

    await dialog.getByRole('button', { name: 'Apply language' }).click();

    await expect(page.getByText('Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.')).toBeVisible();
    await expect(page.getByText('Ipò ìlera')).toBeVisible();
    await expect(page.getByText('Oògùn')).toBeVisible();
    await expect(page.getByText('Amlodipine 5 mg - mu oogun kan lẹhin ounjẹ owurọ.')).toBeVisible();
    await expect(page.getByText('Yoruba quote translation.').first()).toBeVisible();
    await expect(page.getByText('Your blood pressure is higher than normal today.')).toHaveCount(0);

    await expect(page.getByText('Audio is not available in Yoruba.')).toBeVisible();
    await expect(page.getByText('You can listen in English instead.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Listen in Yoruba' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Play explanation audio' })).toBeEnabled();
    await expect(
      page.getByRole('button', { name: 'Choose explanation language, current: Yoruba' }),
    ).toBeVisible();
    await expectNoHorizontalOverflow(page);
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${testInfo.outputDir}/translation-yoruba.png` });

    const translationCalls = calls.filter(
      (call) => call.path === `/consultations/${CONSULTATION_ID}/explanation/translations`,
    );
    expect(translationCalls).toHaveLength(1);
    expect(translationCalls[0].method).toBe('POST');
  });

  test('keeps the English explanation on translation failure and retries from the notice', async (
    { page },
    testInfo,
  ) => {
    await seedFlow(page);
    const { calls } = await mockApi(page, [
      json(502, errorEnvelope('provider_unavailable', 'Translation provider failed.', true)),
      json(200, yorubaExplanation()),
    ]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText('Your blood pressure is higher than normal today.')).toBeVisible();
    await page
      .getByRole('button', { name: 'Choose explanation language, current: English (Nigeria)' })
      .click();
    const dialog = page.getByRole('dialog', { name: 'Choose explanation language' });
    await dialog.getByRole('radio', { name: 'Yoruba' }).click();
    await dialog.getByRole('button', { name: 'Apply language' }).click();

    const notice = page.getByText(
      "We couldn't translate the explanation into Yoruba. Your explanation stays in English (Nigeria).",
    );
    await expect(notice).toBeVisible();
    await expect(page.getByText('Your blood pressure is higher than normal today.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retry translation' })).toBeVisible();
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${testInfo.outputDir}/translation-failed.png` });

    await page.getByRole('button', { name: 'Retry translation' }).click();

    await expect(page.getByText('Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.')).toBeVisible();
    await expect(page.getByText('Translation failed')).toHaveCount(0);
    await expectNoHorizontalOverflow(page);

    const translationCalls = calls.filter(
      (call) => call.path === `/consultations/${CONSULTATION_ID}/explanation/translations`,
    );
    expect(translationCalls).toHaveLength(2);
  });
});