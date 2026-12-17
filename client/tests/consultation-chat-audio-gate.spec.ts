import { expect, test, type Page, type Route } from '@playwright/test';

/**
 * Phase 8 gate browser acceptance for Consultation Chat explanation audio (screen
 * 04-consultation-chat, FEAT-008, C-021, NFR-006, NFR-034). Gate journeys rendered in a real
 * browser at every device class (Mobile, Phablet, Tablet, Desktop): no playback before a tap,
 * play with sentence highlight moving, pause/resume and replay without refetching, generation
 * failure with retry keeping the text, long-explanation part queueing, blocked and muted
 * playback staying in the play state, the voice-less (Yoruba) English-audio offer, and language
 * change stopping playback. A fake HTMLAudioElement (injected before page load) makes playback
 * deterministic in the browser without a real codec; the C-021 fetch and request sequence are
 * the real client code over the mocked API. Screenshots capture each audio state per project.
 */

const API_PATTERN = /^http:\/\/(localhost|127\.0\.0\.1):8000\/consultations\//;
const ACCESS_TOKEN = 'signed-token-playwright';
const SESSION_KEY = 'session-key-playwright';
const CONSULTATION_ID = 'consult-playwright';
const CHAT_ROUTE = `/consultations/${CONSULTATION_ID}`;

const CONDITION_TEXT = 'Your blood pressure is higher than normal today. Rest and drink water this week.';
const CONDITION_SENTENCE_1 = 'Your blood pressure is higher than normal today.';
const MEDICINE_TEXT = 'Amlodipine 5 mg - take one tablet after breakfast. Take it at the same time each morning.';
const MEDICINE_SENTENCE_1 = 'Amlodipine 5 mg - take one tablet after breakfast.';
const YORUBA_CONDITION = 'Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.';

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
    sources: [{ id: `source-${id}`, summaryItemId: id, segmentId: 'seg-1', quote: 'Take one tablet after breakfast.' }],
  };
}

function statement(id: string, explanationId: string, section: string, text: string, position: number, quoteTranslation: string | null) {
  return {
    id,
    explanationId,
    section,
    text,
    position,
    createdAt: '2026-12-14T10:07:30Z',
    citations: [
      {
        id: `citation-${id}`,
        statementId: id,
        segmentId: 'seg-1',
        medicineReferenceId: null,
        referenceField: null,
        quote: 'Take one tablet after breakfast.',
        quoteTranslation,
        quoteLanguage: 'en-NG',
        createdAt: '2026-12-14T10:07:30Z',
        quoteStartSeconds: 42,
      },
    ],
  };
}

function explanationFor(language: string, conditionText: string, medicineText: string, quoteTranslation: string | null) {
  const prefix = language === 'en-NG' ? 'en' : language;
  const explanationId = `explanation-${prefix}`;
  return {
    explanation: {
      id: explanationId,
      consultationId: CONSULTATION_ID,
      language,
      status: 'ready',
      createdAt: '2026-12-14T10:07:00Z',
      updatedAt: '2026-12-14T10:08:30Z',
    },
    statements: [
      statement(`statement-${prefix}-condition`, explanationId, 'condition', conditionText, 0, quoteTranslation),
      statement(`statement-${prefix}-medicine`, explanationId, 'medicines', medicineText, 0, quoteTranslation),
    ],
  };
}

function englishExplanation() {
  return explanationFor('en-NG', CONDITION_TEXT, MEDICINE_TEXT, null);
}

function yorubaExplanation() {
  return explanationFor(
    'yo',
    YORUBA_CONDITION,
    'Amlodipine 5 mg - mu oogun kan lẹhin ounjẹ owurọ. Mu ni akoko kanna ni owurọ kọọkan.',
    'Yoruba quote translation.',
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
  return () => replies[Math.min(index++, replies.length - 1)];
}

interface RecordedCall {
  method: string;
  path: string;
  body: unknown;
}

interface AudioPlan {
  /** Per-call audio replies; success entries ignore body and use the part headers below. */
  replies: Array<'ok' | 'fail502'>;
  partCount: number;
  durationSeconds: number;
}

interface GateAudioInfo {
  playCalls: number;
  pauseCalls: number;
  currentTime: number;
  paused: boolean;
}

interface GateAudioWindow {
  __gateAudios: Array<GateAudioInfo & { emit: (type: string) => void }>;
  __gateAudioMode: string;
}

const FAKE_AUDIO_SCRIPT = [
  'window.__gateAudios = [];',
  "window.__gateAudioMode = 'ok';",
  'class GateAudio {',
  '  constructor(src) {',
  '    this._src = src || "";',
  '    this.currentTime = 0;',
  '    this.muted = false;',
  '    this.paused = true;',
  '    this.playCalls = 0;',
  '    this.pauseCalls = 0;',
  '    this._listeners = new Map();',
  '    window.__gateAudios.push(this);',
  '  }',
  '  get src() { return this._src; }',
  '  set src(value) { this._src = value; }',
  '  addEventListener(type, listener) {',
  '    if (!this._listeners.has(type)) this._listeners.set(type, new Set());',
  '    this._listeners.get(type).add(listener);',
  '  }',
  '  removeEventListener(type, listener) { this._listeners.get(type)?.delete(listener); }',
  '  emit(type) { this._listeners.get(type)?.forEach((fn) => fn(new Event(type))); }',
  '  async play() {',
  '    this.playCalls += 1;',
  '    const mode = window.__gateAudioMode;',
  "    if (mode === 'block-first' && this.playCalls === 1) {",
  "      const err = new Error('blocked'); err.name = 'NotAllowedError'; throw err;",
  '    }',
  "    if (mode === 'muted') this.muted = true;",
  '    this.paused = false;',
  '  }',
  '  pause() { this.pauseCalls += 1; this.paused = true; }',
  '  removeAttribute(name) { if (name === "src") this._src = ""; }',
  '  load() {}',
  '}',
  'window.Audio = GateAudio;',
].join('\n');

async function installFakeAudio(page: Page): Promise<void> {
  await page.addInitScript(FAKE_AUDIO_SCRIPT);
}

async function gateAudios(page: Page): Promise<GateAudioInfo[]> {
  return page.evaluate(() => {
    const w = window as unknown as GateAudioWindow;
    return w.__gateAudios.map((a) => ({
      playCalls: a.playCalls,
      pauseCalls: a.pauseCalls,
      currentTime: a.currentTime,
      paused: a.paused,
    }));
  });
}

async function seekGateAudio(page: Page, index: number, seconds: number): Promise<void> {
  await page.evaluate(
    ([i, t]) => {
      const w = window as unknown as GateAudioWindow;
      const audio = w.__gateAudios[i];
      if (audio) {
        audio.currentTime = t;
        audio.emit('timeupdate');
      }
    },
    [index, seconds] as const,
  );
}

async function endGateAudio(page: Page, index: number): Promise<void> {
  await page.evaluate((i) => {
    const w = window as unknown as GateAudioWindow;
    w.__gateAudios[i]?.emit('ended');
  }, index);
}

async function setGateAudioMode(page: Page, mode: string): Promise<void> {
  await page.evaluate((m) => {
    (window as unknown as GateAudioWindow).__gateAudioMode = m;
  }, mode);
}

async function mockApi(page: Page, audioPlan: AudioPlan, translationReplies: Reply[]) {
  const nextTranslation = sequence(translationReplies);
  const nextAudio = sequence(
    audioPlan.replies.map((r) =>
      r === 'ok' ? json(200, null) : json(502, errorEnvelope('bad_gateway', 'The audio is unavailable.', true)),
    ),
  );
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
        'content-type, content-range, accept-ranges, x-audio-duration-seconds, x-audio-part-index, x-audio-part-count',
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
    calls.push({ method: request.method(), path: url.pathname, body });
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
    if (url.pathname === `/consultations/${CONSULTATION_ID}/recording/status` && request.method() === 'GET') {
      await fulfill(json(200, { recording: recording() }));
      return;
    }
    if (url.pathname === `/consultations/${CONSULTATION_ID}/transcript` && request.method() === 'GET') {
      await fulfill(json(200, { segments: transcripts() }));
      return;
    }
    if (url.pathname === `/consultations/${CONSULTATION_ID}/summary` && request.method() === 'GET') {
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
    if (url.pathname === `/consultations/${CONSULTATION_ID}/explanation` && request.method() === 'GET') {
      const language = url.searchParams.get('language');
      await fulfill(json(200, language === 'yo' ? yorubaExplanation() : englishExplanation()));
      return;
    }
    if (url.pathname === `/consultations/${CONSULTATION_ID}/explanation/translations` && request.method() === 'POST') {
      await fulfill(nextTranslation());
      return;
    }
    if (url.pathname === `/consultations/${CONSULTATION_ID}/explanation/audio` && request.method() === 'POST') {
      const reply = nextAudio();
      if (reply.status !== 200) {
        await fulfill(reply);
        return;
      }
      const part = typeof body === 'object' && body !== null && 'part' in body ? Number((body as { part: unknown }).part) : 0;
      await route.fulfill({
        status: 200,
        headers: {
          ...corsHeaders,
          'content-type': 'audio/mpeg',
          'x-audio-duration-seconds': String(audioPlan.durationSeconds),
          'x-audio-part-index': String(Number.isFinite(part) ? part : 0),
          'x-audio-part-count': String(audioPlan.partCount),
        },
        body: Buffer.from('FAKE-MP3-GATE'),
      });
      return;
    }
    if (url.pathname === `/consultations/${CONSULTATION_ID}/conversation` && request.method() === 'GET') {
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
    { flow: { consultationId: CONSULTATION_ID, accessToken: ACCESS_TOKEN }, sessionKey: SESSION_KEY },
  );
}

async function expectNoHorizontalOverflow(page: Page) {
  const hasOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(hasOverflow).toBe(false);
}

function audioCalls(calls: RecordedCall[]): RecordedCall[] {
  return calls.filter((call) => call.path === `/consultations/${CONSULTATION_ID}/explanation/audio`);
}

function player(page: Page) {
  return page.getByRole('region', { name: 'Explanation audio player' });
}

const OK_PLAN: AudioPlan = { replies: ['ok'], partCount: 1, durationSeconds: 30 };

test.describe('Phase 8 gate: Consultation Chat explanation audio (FEAT-008)', () => {
  test('nothing plays before a tap; play highlights, pause/resume and replay reuse the fetched part', async ({ page }, testInfo) => {
    await installFakeAudio(page);
    await seedFlow(page);
    const { calls } = await mockApi(page, OK_PLAN, [json(200, yorubaExplanation())]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(CONDITION_SENTENCE_1)).toBeVisible();
    const region = player(page);
    await expect(region).toBeVisible();
    await expect(region).toHaveAttribute('data-audio-player-status', 'idle');
    await expect(region.getByText('Tap play to hear the explanation.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Play explanation audio', exact: true })).toBeVisible();
    await expect(page.locator('mark')).toHaveCount(0);
    expect(audioCalls(calls)).toHaveLength(0);
    expect(await gateAudios(page)).toHaveLength(0);
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-audio-idle.png` });

    await page.getByRole('button', { name: 'Play explanation audio', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Pause explanation audio', exact: true })).toBeVisible();
    await expect(region).toHaveAttribute('data-audio-player-status', 'playing');
    await expect(region.getByText('Playing audio')).toBeVisible();
    await expect(page.locator('mark')).toContainText(CONDITION_SENTENCE_1);
    expect(audioCalls(calls).map((c) => c.body)).toEqual([{ language: 'en-NG', part: 0 }]);

    await seekGateAudio(page, 0, 20);
    await expect(page.locator('mark')).toContainText(MEDICINE_SENTENCE_1);
    await expect(region.getByText('0:20 / 0:30')).toBeVisible();
    await page.screenshot({ path: `${testInfo.outputDir}/gate-audio-playing.png` });

    await page.getByRole('button', { name: 'Pause explanation audio', exact: true }).click();
    await expect(region).toHaveAttribute('data-audio-player-status', 'paused');
    await expect(region.getByText('Paused')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Play explanation audio', exact: true })).toBeVisible();
    expect((await gateAudios(page))[0].pauseCalls).toBeGreaterThanOrEqual(1);

    await page.getByRole('button', { name: 'Play explanation audio', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Pause explanation audio', exact: true })).toBeVisible();
    // Resume reuses the fetched part: still exactly one C-021 request.
    expect(audioCalls(calls)).toHaveLength(1);
    expect((await gateAudios(page))[0].playCalls).toBe(2);

    await page.getByRole('button', { name: 'Replay explanation audio' }).click();
    await expect(page.getByRole('button', { name: 'Pause explanation audio', exact: true })).toBeVisible();
    await expect(page.locator('mark')).toContainText(CONDITION_SENTENCE_1);
    const audios = await gateAudios(page);
    expect(audios).toHaveLength(1);
    expect(audios[0].currentTime).toBe(0);
    expect(audioCalls(calls)).toHaveLength(1);
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-audio-replayed.png` });
  });

  test('generation failure keeps the text with a retry that then plays', async ({ page }, testInfo) => {
    await installFakeAudio(page);
    await seedFlow(page);
    const { calls } = await mockApi(page, { replies: ['fail502', 'ok'], partCount: 1, durationSeconds: 30 }, [json(200, yorubaExplanation())]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(CONDITION_SENTENCE_1)).toBeVisible();
    await page.getByRole('button', { name: 'Play explanation audio', exact: true }).click();

    const region = player(page);
    await expect(region).toHaveAttribute('data-audio-player-status', 'error');
    await expect(region.getByText("We couldn't generate the audio. Your explanation stays here.")).toBeVisible();
    await expect(page.getByText(CONDITION_SENTENCE_1)).toBeVisible();
    await expect(page.getByText(MEDICINE_SENTENCE_1)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Pause explanation audio', exact: true })).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-audio-error.png` });

    await page.getByRole('button', { name: 'Retry audio' }).click();
    await expect(page.getByRole('button', { name: 'Pause explanation audio', exact: true })).toBeVisible();
    expect(audioCalls(calls).map((c) => c.body)).toEqual([
      { language: 'en-NG', part: 0 },
      { language: 'en-NG', part: 0 },
    ]);
  });

  test('long explanation queues the next part before the current ends and finishes in order', async ({ page }, testInfo) => {
    await installFakeAudio(page);
    await seedFlow(page);
    const { calls } = await mockApi(page, { replies: ['ok'], partCount: 2, durationSeconds: 30 }, [json(200, yorubaExplanation())]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(CONDITION_SENTENCE_1)).toBeVisible();
    await page.getByRole('button', { name: 'Play explanation audio', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Pause explanation audio', exact: true })).toBeVisible();

    // Part 1 is fetched (queued) while part 0 is still playing.
    await expect.poll(() => audioCalls(calls).length).toBe(2);
    expect(audioCalls(calls).map((c) => c.body)).toEqual([
      { language: 'en-NG', part: 0 },
      { language: 'en-NG', part: 1 },
    ]);

    await endGateAudio(page, 0);
    await expect.poll(async () => (await gateAudios(page)).length).toBe(2);
    await expect(page.getByRole('button', { name: 'Pause explanation audio', exact: true })).toBeVisible();
    await expect(page.locator('mark')).toContainText(MEDICINE_SENTENCE_1);
    await expect(page.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '50');
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-audio-long.png` });

    await endGateAudio(page, 1);
    await expect(player(page)).toHaveAttribute('data-audio-player-status', 'ended');
    await expect(player(page).getByText('Finished playing')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Play explanation audio', exact: true })).toBeVisible();
  });

  test('blocked playback leaves the play control visible and does not claim playing', async ({ page }, testInfo) => {
    await installFakeAudio(page);
    await seedFlow(page);
    const { calls } = await mockApi(page, OK_PLAN, [json(200, yorubaExplanation())]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(CONDITION_SENTENCE_1)).toBeVisible();
    await setGateAudioMode(page, 'block-first');
    await page.getByRole('button', { name: 'Play explanation audio', exact: true }).click();

    const region = player(page);
    await expect(region).toHaveAttribute('data-audio-player-status', 'blocked');
    await expect(region.getByText('Audio is ready. Tap play to listen.')).toBeVisible();
    await expect(region.getByText('Playing audio')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Play explanation audio', exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Pause explanation audio', exact: true })).toHaveCount(0);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-audio-blocked.png` });

    await page.getByRole('button', { name: 'Play explanation audio', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Pause explanation audio', exact: true })).toBeVisible();
    expect(audioCalls(calls)).toHaveLength(1);
  });

  test('a muted device is not reported as playing', async ({ page }, testInfo) => {
    await installFakeAudio(page);
    await seedFlow(page);
    await mockApi(page, OK_PLAN, [json(200, yorubaExplanation())]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(CONDITION_SENTENCE_1)).toBeVisible();
    await setGateAudioMode(page, 'muted');
    await page.getByRole('button', { name: 'Play explanation audio', exact: true }).click();

    const region = player(page);
    await expect(region).toHaveAttribute('data-audio-player-status', 'blocked');
    await expect(region.getByText('Audio is ready. Tap play to listen.')).toBeVisible();
    await expect(region.getByText('Playing audio')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Play explanation audio', exact: true })).toBeVisible();
    expect((await gateAudios(page))[0].pauseCalls).toBeGreaterThanOrEqual(1);
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-audio-muted.png` });
  });

  test('Yoruba offers English audio that requests en-NG part 0', async ({ page }, testInfo) => {
    await installFakeAudio(page);
    await seedFlow(page);
    const { calls } = await mockApi(page, OK_PLAN, [json(200, yorubaExplanation())]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(CONDITION_SENTENCE_1)).toBeVisible();
    await page.getByRole('button', { name: 'Choose explanation language, current: English (Nigeria)' }).click();
    const dialog = page.getByRole('dialog', { name: 'Choose explanation language' });
    await dialog.getByRole('radio', { name: 'Yoruba' }).click();
    await dialog.getByRole('button', { name: 'Apply language' }).click();

    await expect(page.getByText(YORUBA_CONDITION)).toBeVisible();
    await expect(page.getByText('Audio is not available in Yoruba.')).toBeVisible();
    await expect(page.getByText('You can listen in English instead.')).toBeVisible();
    await expect(player(page).getByText('Listen · English (Nigeria)')).toBeVisible();

    await page.getByRole('button', { name: 'Play explanation audio', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Pause explanation audio', exact: true })).toBeVisible();
    expect(audioCalls(calls).map((c) => c.body)).toEqual([{ language: 'en-NG', part: 0 }]);
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-audio-yoruba-english.png` });
  });

  test('changing language during playback stops playback and offers the new language audio', async ({ page }, testInfo) => {
    await installFakeAudio(page);
    await seedFlow(page);
    const { calls } = await mockApi(page, OK_PLAN, [json(200, yorubaExplanation())]);
    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(CONDITION_SENTENCE_1)).toBeVisible();
    await page.getByRole('button', { name: 'Play explanation audio', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Pause explanation audio', exact: true })).toBeVisible();

    await page.getByRole('button', { name: 'Choose explanation language, current: English (Nigeria)' }).click();
    const dialog = page.getByRole('dialog', { name: 'Choose explanation language' });
    await dialog.getByRole('radio', { name: 'Yoruba' }).click();
    await dialog.getByRole('button', { name: 'Apply language' }).click();

    await expect(page.getByText(YORUBA_CONDITION)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Pause explanation audio', exact: true })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Play explanation audio', exact: true })).toBeVisible();
    await expect(player(page)).toHaveAttribute('data-audio-player-status', 'idle');
    expect((await gateAudios(page))[0].pauseCalls).toBeGreaterThanOrEqual(1);
    expect(audioCalls(calls).map((c) => c.body)).toEqual([{ language: 'en-NG', part: 0 }]);
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-audio-language-changed.png` });
  });
});
