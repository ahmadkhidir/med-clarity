import { expect, test, type Page, type Route } from '@playwright/test';

/**
 * Phase 7 gate browser acceptance for Consultation Chat translation (screen
 * 04-consultation-chat, FEAT-007, C-018, C-019, NFR-005). Gate journeys not duplicated by
 * the #98 Playwright spec: Hausa audio availability, Igbo failure + retry keeping en-NG,
 * evidence with original quote + translation, switch-back to English with no new
 * translation request, and per-language picker audio notes. Every Playwright project
 * (Mobile, Phablet, Tablet, Desktop) renders each state; screenshots are captured per state.
 */

const API_PATTERN = /^http:\/\/(localhost|127\.0\.0\.1):8000\/consultations\//;
const ACCESS_TOKEN = 'signed-token-playwright';
const SESSION_KEY = 'session-key-playwright';
const CONSULTATION_ID = 'consult-playwright';
const CHAT_ROUTE = `/consultations/${CONSULTATION_ID}`;

function consultation() {
  return {
    id: CONSULTATION_ID,
    status: 'ready',
    createdAt: '2026-12-14T10:00:00Z',
    updatedAt: '2026-12-14T10:05:00Z',
    followUpDate: null,
    retentionExpiresAt: '2026-12-28T10:00:00Z',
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

function explanationFor(
  language: string,
  conditionText: string,
  medicineText: string,
  quoteTranslation: string | null,
) {
  const prefix = language === 'en-NG' ? 'en' : language;
  return {
    explanation: {
      id: `explanation-${prefix}`,
      consultationId: CONSULTATION_ID,
      language,
      status: 'ready',
      createdAt: '2026-12-14T10:07:00Z',
      updatedAt: '2026-12-14T10:08:30Z',
    },
    statements: [
      {
        id: `statement-${prefix}-condition`,
        explanationId: `explanation-${prefix}`,
        section: 'condition',
        text: conditionText,
        position: 0,
        createdAt: '2026-12-14T10:07:30Z',
        citations: [
          citation(`citation-${prefix}-condition`, `statement-${prefix}-condition`, quoteTranslation),
        ],
      },
      {
        id: `statement-${prefix}-medicine`,
        explanationId: `explanation-${prefix}`,
        section: 'medicines',
        text: medicineText,
        position: 0,
        createdAt: '2026-12-14T10:07:30Z',
        citations: [
          citation(`citation-${prefix}-medicine`, `statement-${prefix}-medicine`, quoteTranslation),
        ],
      },
    ],
  };
}

const ENGLISH_CONDITION = 'Your blood pressure is higher than normal today.';
const ENGLISH_MEDICINE = 'Amlodipine 5 mg - take one tablet after breakfast.';

function englishExplanation() {
  return explanationFor('en-NG', ENGLISH_CONDITION, ENGLISH_MEDICINE, null);
}

function yorubaExplanation() {
  return explanationFor(
    'yo',
    'Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.',
    'Amlodipine 5 mg - mu oogun kan lẹhin ounjẹ owurọ.',
    'Yoruba quote translation.',
  );
}

function hausaExplanation() {
  return explanationFor(
    'ha',
    'Hawan jininka ya fi na al’ada a yau.',
    'Amlodipine 5 mg - sha allon daya bayan karin kumallo.',
    'Hausa quote translation.',
  );
}

function igboExplanation() {
  return explanationFor(
    'ig',
    'Ọbara mgbali gị dị elu karịa ka ọ kwesịrị taa.',
    'Amlodipine 5 mg - were otu ọgwụ mgbe ị risịrị nri ụtụtụ.',
    'Igbo quote translation.',
  );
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
  body: unknown;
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

    let body: unknown = null;
    try {
      body = request.postDataJSON() as unknown;
    } catch {
      body = null;
    }
    calls.push({ method: request.method(), path: url.pathname, search: url.search, body });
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
          items: [
            summaryItem('condition-1', 'condition', 0, 'Higher blood pressure today'),
            summaryItem('medicine-1', 'medicines', 0, 'Amlodipine 5 mg'),
          ],
        }),
      );
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/explanation` &&
      request.method() === 'GET'
    ) {
      const language = url.searchParams.get('language');
      const byLanguage: Record<string, ReturnType<typeof explanationFor>> = {
        yo: yorubaExplanation(),
        ha: hausaExplanation(),
        ig: igboExplanation(),
      };
      await fulfill(json(200, byLanguage[language ?? ''] ?? englishExplanation()));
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

function translationCalls(calls: RecordedCall[]): RecordedCall[] {
  return calls.filter(
    (call) => call.path === `/consultations/${CONSULTATION_ID}/explanation/translations`,
  );
}

async function openPicker(page: Page, currentLabel: string) {
  await page
    .getByRole('button', { name: `Choose explanation language, current: ${currentLabel}` })
    .click();
  return page.getByRole('dialog', { name: 'Choose explanation language' });
}

test.describe('Phase 7 gate: Consultation Chat translation (FEAT-007)', () => {
  test('picker notes audio availability per language and makes no request on close', async (
    { page },
    testInfo,
  ) => {
    await seedFlow(page);
    const { calls } = await mockApi(page, [json(200, yorubaExplanation())]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(ENGLISH_CONDITION)).toBeVisible();
    const dialog = await openPicker(page, 'English (Nigeria)');

    await dialog.getByRole('radio', { name: 'Hausa' }).click();
    await expect(
      dialog.getByText('You can listen to the explanation in Hausa.'),
    ).toBeVisible();

    await dialog.getByRole('radio', { name: 'Nigerian Pidgin' }).click();
    await expect(
      dialog.getByText('Audio is not available in Nigerian Pidgin. You can listen in English.'),
    ).toBeVisible();

    await dialog.getByRole('radio', { name: 'Igbo' }).click();
    await expect(
      dialog.getByText('Audio is not available in Igbo. You can listen in English.'),
    ).toBeVisible();
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-picker-audio-notes.png` });

    await dialog.getByRole('button', { name: 'Close' }).click();
    await expect(dialog).toHaveCount(0);
    await expect(page.getByText(ENGLISH_CONDITION)).toBeVisible();
    expect(translationCalls(calls)).toHaveLength(0);
  });

  test('Hausa translation shows no audio-unavailable notice and keeps the dose', async (
    { page },
    testInfo,
  ) => {
    await seedFlow(page);
    const { calls } = await mockApi(page, [json(200, hausaExplanation())]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(ENGLISH_CONDITION)).toBeVisible();
    const dialog = await openPicker(page, 'English (Nigeria)');
    await dialog.getByRole('radio', { name: 'Hausa' }).click();
    await expect(
      dialog.getByText('You can listen to the explanation in Hausa.'),
    ).toBeVisible();
    await dialog.getByRole('button', { name: 'Apply language' }).click();

    await expect(page.getByText('Hawan jininka ya fi na al’ada a yau.')).toBeVisible();
    await expect(page.getByText('Yanayin lafiya')).toBeVisible();
    await expect(page.getByText('Magunguna')).toBeVisible();
    await expect(
      page.getByText('Amlodipine 5 mg - sha allon daya bayan karin kumallo.'),
    ).toBeVisible();
    await expect(page.getByText('Audio is not available in Hausa.')).toHaveCount(0);
    await expect(page.getByText('You can listen in English instead.')).toHaveCount(0);
    await expect(
      page.getByRole('button', { name: 'Choose explanation language, current: Hausa' }),
    ).toBeVisible();
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-hausa.png` });

    const posts = translationCalls(calls);
    expect(posts).toHaveLength(1);
    expect(posts[0].body).toEqual({ language: 'ha' });
  });

  test('Igbo failure keeps the en-NG dose text, then retry reaches Igbo', async (
    { page },
    testInfo,
  ) => {
    await seedFlow(page);
    const { calls } = await mockApi(page, [
      json(502, errorEnvelope('provider_unavailable', 'Translation provider failed.', true)),
      json(200, igboExplanation()),
    ]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(ENGLISH_MEDICINE)).toBeVisible();
    const dialog = await openPicker(page, 'English (Nigeria)');
    await dialog.getByRole('radio', { name: 'Igbo' }).click();
    await dialog.getByRole('button', { name: 'Apply language' }).click();

    await expect(
      page.getByText(
        "We couldn't translate the explanation into Igbo. Your explanation stays in English (Nigeria).",
      ),
    ).toBeVisible();
    await expect(page.getByText(ENGLISH_MEDICINE)).toBeVisible();
    await expect(page.getByText(ENGLISH_CONDITION)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retry translation' })).toBeVisible();
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-igbo-failed.png` });

    await page.getByRole('button', { name: 'Retry translation' }).click();

    await expect(page.getByText('Ọbara mgbali gị dị elu karịa ka ọ kwesịrị taa.')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Ọgwụ' })).toBeVisible();
    await expect(
      page.getByText('Amlodipine 5 mg - were otu ọgwụ mgbe ị risịrị nri ụtụtụ.'),
    ).toBeVisible();
    await expect(page.getByText('Translation failed')).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-igbo.png` });

    const posts = translationCalls(calls);
    expect(posts).toHaveLength(2);
    expect(posts.map((call) => call.body)).toEqual([{ language: 'ig' }, { language: 'ig' }]);
  });

  test('evidence after switching to Yoruba shows the original quote with its translation', async (
    { page },
    testInfo,
  ) => {
    await seedFlow(page);
    const { calls } = await mockApi(page, [json(200, yorubaExplanation())]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(ENGLISH_CONDITION)).toBeVisible();
    const dialog = await openPicker(page, 'English (Nigeria)');
    await dialog.getByRole('radio', { name: 'Yoruba' }).click();
    await dialog.getByRole('button', { name: 'Apply language' }).click();

    await expect(page.getByText('Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.')).toBeVisible();

    await page.locator('[data-explanation-citation="citation-yo-medicine"]').click();
    const evidence = page.getByRole('dialog', { name: 'Source in transcript' });
    await expect(evidence).toBeVisible();
    await expect(evidence.getByText('Take one tablet after breakfast.')).toBeVisible();
    await expect(evidence.getByText('Ìtumọ̀')).toBeVisible();
    await expect(evidence.getByText('Yoruba quote translation.')).toBeVisible();
    await expectNoHorizontalOverflow(page);
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-yo-evidence.png` });

    expect(translationCalls(calls)).toHaveLength(1);
  });

  test('switching back to English makes no new translation request', async ({ page }, testInfo) => {
    await seedFlow(page);
    const { calls } = await mockApi(page, [json(200, yorubaExplanation())]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(ENGLISH_CONDITION)).toBeVisible();
    let dialog = await openPicker(page, 'English (Nigeria)');
    await dialog.getByRole('radio', { name: 'Yoruba' }).click();
    await dialog.getByRole('button', { name: 'Apply language' }).click();
    await expect(page.getByText('Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.')).toBeVisible();
    expect(translationCalls(calls)).toHaveLength(1);

    dialog = await openPicker(page, 'Yoruba');
    await expect(dialog.getByRole('radio', { name: 'Yoruba' })).toBeChecked();
    await expect(dialog.getByRole('radio', { name: 'Yoruba' })).toBeDisabled();
    await expect(dialog.getByRole('radio', { name: 'English (Nigeria)' })).toBeEnabled();
    await dialog.getByRole('radio', { name: 'English (Nigeria)' }).click();
    await dialog.getByRole('button', { name: 'Apply language' }).click();

    await expect(page.getByText(ENGLISH_CONDITION)).toBeVisible();
    await expect(page.getByText(ENGLISH_MEDICINE)).toBeVisible();
    await expect(page.getByText('Audio is not available in Yoruba.')).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-back-to-english.png` });

    expect(translationCalls(calls)).toHaveLength(1);
  });
});