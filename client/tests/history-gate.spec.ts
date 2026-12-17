import { expect, test, type Page, type Route, type TestInfo } from '@playwright/test';

/**
 * Phase 10 gate browser acceptance for History (screen 05-history, FEAT-011, C-005, C-006,
 * C-007, NFR-021). Gate journeys beyond the #135 suite, rendered at every declared device
 * class (Mobile, Phablet, Tablet, Desktop) against the Stitch History design
 * (projects/17458754848807280155): opening a row restores the transcript, explanation,
 * citation evidence, and explanation audio through same-session authorization with no tab
 * token; a deleted consultation cannot be reopened (the mock mirrors the server 410 after
 * C-007 deletion); another browser session lists only its own rows and is refused on the
 * chat restore; the empty state left by expired rows still shows the retention notice; and
 * opening History while already offline shows the offline banner with no rows, then loads
 * on reconnect. Screenshots capture each gate state per project for visual inspection.
 * Every API response is mocked deterministically; no live request is made.
 */

const API_PATTERN = /^http:\/\/(localhost|127\.0\.0\.1):8000\//;
const SESSION_A = 'session-key-gate-a';
const SESSION_B = 'session-key-gate-b';
const READY_ID = 'consult-gate-ready';
const OTHER_ID = 'consult-gate-other';
const PROCESSING_ID = 'consult-gate-processing';
const GATE_TRANSCRIPT = 'Clinician gate line: take one tablet after breakfast.';
const GATE_CONDITION = 'Gate explanation: your blood pressure is higher than normal today.';
const GATE_MEDICINE = 'Gate explanation: take one tablet after breakfast.';
const RETENTION =
  'Consultations are automatically deleted after 14 days. Audio recordings are removed after 24 hours.';

interface RowBody {
  id: string;
  status: string;
  createdAt: string;
  followUpDate: string | null;
  retentionExpiresAt: string;
  medicines: string[];
}

interface RecordedCall {
  method: string;
  path: string;
  headers: Record<string, string>;
  body: unknown;
}

const readyRow: RowBody = {
  id: READY_ID,
  status: 'ready',
  createdAt: '2026-12-14T10:00:00Z',
  followUpDate: '2026-12-28',
  retentionExpiresAt: '2026-12-28T10:00:00Z',
  medicines: ['Amlodipine 5 mg', 'Metformin 500 mg'],
};
const processingRow: RowBody = {
  id: PROCESSING_ID,
  status: 'processing',
  createdAt: '2026-12-15T10:00:00Z',
  followUpDate: null,
  retentionExpiresAt: '2026-12-29T10:00:00Z',
  medicines: [],
};
const otherRow: RowBody = {
  id: OTHER_ID,
  status: 'ready',
  createdAt: '2026-12-13T10:00:00Z',
  followUpDate: '2026-12-27',
  retentionExpiresAt: '2026-12-27T10:00:00Z',
  medicines: ['Artemether-Lumefantrine 20/120 mg'],
};

function errorBody(code: string, message: string) {
  return { error: { code, message, correlationId: 'corr-gate-history', retryable: false } };
}

const FAKE_AUDIO_SCRIPT = [
  'window.__gateAudios = [];',
  'class GateAudio {',
  '  constructor(src) { this._src = src || ""; this.currentTime = 0; this.muted = false; this.paused = true; this.playCalls = 0; this._listeners = new Map(); window.__gateAudios.push(this); }',
  '  get src() { return this._src; }',
  '  set src(v) { this._src = v; }',
  '  addEventListener(t, fn) { if (!this._listeners.has(t)) this._listeners.set(t, new Set()); this._listeners.get(t).add(fn); }',
  '  removeEventListener(t, fn) { this._listeners.get(t)?.delete(fn); }',
  '  async play() { this.playCalls += 1; this.paused = false; }',
  '  pause() { this.paused = true; }',
  '  removeAttribute(n) { if (n === "src") this._src = ""; }',
  '  load() {}',
  '}',
  'window.Audio = GateAudio;',
].join('\n');

interface GateAudioInfo {
  playCalls: number;
  paused: boolean;
}

async function installFakeAudio(page: Page): Promise<void> {
  await page.addInitScript(FAKE_AUDIO_SCRIPT);
}

async function gateAudios(page: Page): Promise<GateAudioInfo[]> {
  return page.evaluate(() => {
    const w = window as unknown as { __gateAudios?: GateAudioInfo[] };
    return (w.__gateAudios ?? []).map((a) => ({ playCalls: a.playCalls, paused: a.paused }));
  });
}

async function seedSession(page: Page, sessionKey: string): Promise<void> {
  await page.addInitScript((key) => {
    localStorage.setItem('medclarity.sessionKey', key);
  }, sessionKey);
}

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  const hasOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(hasOverflow).toBe(false);
}

function consultationBody(id: string, followUpDate: string | null) {
  return {
    id,
    status: 'ready',
    createdAt: '2026-12-14T10:00:00Z',
    updatedAt: '2026-12-14T10:05:00Z',
    followUpDate,
    retentionExpiresAt: '2026-12-28T10:00:00Z',
  };
}

async function mockGateApi(page: Page, options: { aRows?: RowBody[] } = {}) {
  const deleted = new Set<string>();
  const calls: RecordedCall[] = [];
  const rowsBySession = new Map<string, RowBody[]>([
    [SESSION_A, options.aRows ?? [processingRow, readyRow]],
    [SESSION_B, [otherRow]],
  ]);

  await page.route(/^https?:\/\/(?!localhost|127\.0\.0\.1)/, (route) => route.abort());
  await page.route(API_PATTERN, async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const corsHeaders = {
      'access-control-allow-origin': '*',
      'access-control-allow-methods': 'GET, DELETE, POST, OPTIONS',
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
    calls.push({
      method: request.method(),
      path: url.pathname,
      headers: request.headers(),
      body,
    });
    const fulfillJson = async (status: number, payload: unknown) => {
      await route.fulfill({
        status,
        headers: { ...corsHeaders, 'content-type': 'application/json' },
        body: JSON.stringify(payload),
      });
    };
    const sessionKey = request.headers()['x-session-key'];
    const owns = (id: string) =>
      (rowsBySession.get(sessionKey ?? '') ?? []).some((row) => row.id === id);

    if (url.pathname === '/consultations' && request.method() === 'GET') {
      const visible = (rowsBySession.get(sessionKey ?? '') ?? []).filter(
        (row) => !deleted.has(row.id),
      );
      await fulfillJson(200, { consultations: visible });
      return;
    }

    const deleteMatch = url.pathname.match(/^\/consultations\/([^/]+)\/content$/);
    if (deleteMatch && request.method() === 'DELETE') {
      const id = deleteMatch[1];
      if (!owns(id) || deleted.has(id)) {
        await fulfillJson(401, errorBody('unauthorized', 'Not your session.'));
        return;
      }
      deleted.add(id);
      await fulfillJson(200, {
        ...consultationBody(id, '2026-12-28'),
        status: 'deleted',
      });
      return;
    }

    const idMatch = url.pathname.match(
      /^\/consultations\/(consult-gate-ready|consult-gate-other)(\/.*)?$/,
    );
    if (idMatch) {
      const id = idMatch[1];
      const rest = idMatch[2] ?? '';
      if (deleted.has(id)) {
        await fulfillJson(410, errorBody('gone', 'This consultation is gone.'));
        return;
      }
      if (!owns(id)) {
        await fulfillJson(401, errorBody('unauthorized', 'Not your session.'));
        return;
      }
      if (rest === '' && request.method() === 'GET') {
        await fulfillJson(
          200,
          consultationBody(id, id === READY_ID ? '2026-12-28' : '2026-12-27'),
        );
        return;
      }
      if (rest === '/recording/status' && request.method() === 'GET') {
        await fulfillJson(200, {
          recording: {
            id: 'recording-gate',
            status: 'transcribed',
            durationSeconds: 372,
            mimeType: 'audio/webm',
            sizeBytes: 2048,
            rejectionReason: null,
            uploadedAt: '2026-12-14T10:00:00Z',
            expiresAt: '2026-12-15T10:00:00Z',
          },
        });
        return;
      }
      if (rest === '/transcript' && request.method() === 'GET') {
        await fulfillJson(200, {
          segments: [
            {
              id: 'seg-gate',
              consultationId: id,
              recordingId: 'recording-gate',
              speaker: 'clinician',
              startSeconds: 42,
              endSeconds: 55,
              text: GATE_TRANSCRIPT,
              confidence: 0.91,
              unclear: false,
              createdAt: '2026-12-14T10:05:00Z',
            },
          ],
        });
        return;
      }
      if (rest === '/summary' && request.method() === 'GET') {
        await fulfillJson(200, {
          summary: {
            id: 'summary-gate',
            consultationId: id,
            status: 'ready',
            createdAt: '2026-12-14T10:06:00Z',
            updatedAt: '2026-12-14T10:06:00Z',
          },
          items: [
            {
              id: 'item-gate-med',
              summaryId: 'summary-gate',
              section: 'medicines',
              text: 'Amlodipine 5 mg',
              position: 0,
              flags: [],
              genericName: 'Amlodipine',
              createdAt: '2026-12-14T10:06:00Z',
              sources: [{ id: 'source-gate', summaryItemId: 'item-gate-med', segmentId: 'seg-gate', quote: GATE_TRANSCRIPT }],
            },
          ],
        });
        return;
      }
      if (rest === '/explanation' && request.method() === 'GET') {
        await fulfillJson(200, {
          explanation: {
            id: 'explanation-gate',
            consultationId: id,
            language: 'en-NG',
            status: 'ready',
            createdAt: '2026-12-14T10:07:00Z',
            updatedAt: '2026-12-14T10:07:30Z',
          },
          statements: [
            {
              id: 'statement-gate-condition',
              explanationId: 'explanation-gate',
              section: 'condition',
              text: GATE_CONDITION,
              position: 0,
              createdAt: '2026-12-14T10:07:30Z',
              citations: [
                {
                  id: 'citation-gate',
                  statementId: 'statement-gate-condition',
                  segmentId: 'seg-gate',
                  medicineReferenceId: null,
                  referenceField: null,
                  quote: GATE_TRANSCRIPT,
                  quoteTranslation: null,
                  quoteLanguage: 'en-NG',
                  createdAt: '2026-12-14T10:07:30Z',
                  quoteStartSeconds: 42,
                },
              ],
            },
            {
              id: 'statement-gate-medicine',
              explanationId: 'explanation-gate',
              section: 'medicines',
              text: GATE_MEDICINE,
              position: 0,
              createdAt: '2026-12-14T10:07:30Z',
              citations: [
                {
                  id: 'citation-gate-medicine',
                  statementId: 'statement-gate-medicine',
                  segmentId: 'seg-gate',
                  medicineReferenceId: null,
                  referenceField: null,
                  quote: GATE_TRANSCRIPT,
                  quoteTranslation: null,
                  quoteLanguage: 'en-NG',
                  createdAt: '2026-12-14T10:07:30Z',
                  quoteStartSeconds: 42,
                },
              ],
            },
          ],
        });
        return;
      }
      if (rest === '/explanation/audio' && request.method() === 'POST') {
        await route.fulfill({
          status: 200,
          headers: {
            ...corsHeaders,
            'content-type': 'audio/mpeg',
            'x-audio-duration-seconds': '30',
            'x-audio-part-index': '0',
            'x-audio-part-count': '1',
          },
          body: Buffer.from('FAKE-MP3-GATE'),
        });
        return;
      }
      if (rest === '/conversation' && request.method() === 'GET') {
        await fulfillJson(200, { messages: [] });
        return;
      }
      if (rest === '/recording/audio' && request.method() === 'GET') {
        await route.fulfill({
          status: 200,
          headers: { ...corsHeaders, 'content-type': 'audio/mpeg' },
          body: Buffer.from('FAKE-RECORDING-GATE'),
        });
        return;
      }
    }

    await fulfillJson(404, errorBody('not_found', 'Not mocked.'));
  });

  return { calls, deleted };
}

function audioCalls(calls: RecordedCall[]): RecordedCall[] {
  return calls.filter(
    (call) => call.method === 'POST' && call.path.endsWith('/explanation/audio'),
  );
}

test.describe('Phase 10 gate: History (FEAT-011)', () => {
  test('opening a row restores transcript, explanation, citation evidence, and audio', async ({
    page,
  }, testInfo: TestInfo) => {
    await installFakeAudio(page);
    await seedSession(page, SESSION_A);
    const { calls } = await mockGateApi(page);

    await page.goto('/consultations');
    await expect(page.getByText('Processing')).toBeVisible();
    await expect(page.getByText(RETENTION)).toBeVisible();
    await page.screenshot({ path: testInfo.outputDir + '/gate-history-list.png' });
    await expectNoHorizontalOverflow(page);

    await page.locator('a[href="/consultations/' + READY_ID + '?from=history"]').click();
    await expect(page).toHaveURL(new RegExp('/consultations/' + READY_ID + '\\?from=history$'));

    await expect(page.getByText(GATE_CONDITION)).toBeVisible();
    await expect(page.getByText(GATE_MEDICINE)).toBeVisible();
    expect(audioCalls(calls)).toHaveLength(0);

    const citation = page.locator('[data-explanation-citation="citation-gate"]');
    await expect(citation).toContainText(GATE_TRANSCRIPT);
    await expect(citation).toContainText('00:42');
    await citation.click();
    const dialog = page.getByRole('dialog', { name: 'Source in transcript' });
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText(GATE_TRANSCRIPT);
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);

    await page.getByRole('tab', { name: 'Transcript' }).click();
    await expect(
      page.getByRole('button', { name: /Hear this line from 00:42/ }),
    ).toBeVisible();
    await page.getByRole('tab', { name: 'Explanation' }).click();
    await expect(page.getByText(GATE_CONDITION)).toBeVisible();

    const region = page.getByRole('region', { name: 'Explanation audio player' });
    await expect(region).toBeVisible();
    await expect(region).toHaveAttribute('data-audio-player-status', 'idle');
    await page.getByRole('button', { name: 'Play explanation audio', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Pause explanation audio', exact: true })).toBeVisible();
    await expect(region).toHaveAttribute('data-audio-player-status', 'playing');
    expect(audioCalls(calls).map((call) => call.body)).toEqual([
      { language: 'en-NG', part: 0 },
    ]);
    const totalPlayCalls = (await gateAudios(page)).reduce(
      (sum, audio) => sum + audio.playCalls,
      0,
    );
    expect(totalPlayCalls).toBe(1);
    await page.screenshot({ path: testInfo.outputDir + '/gate-history-restored.png' });
    await expectNoHorizontalOverflow(page);

    for (const suffix of ['', '/transcript', '/summary', '/explanation']) {
      const call = calls.find(
        (entry) => entry.method === 'GET' && entry.path === '/consultations/' + READY_ID + suffix,
      );
      expect(call?.headers['x-session-key'], suffix).toBe(SESSION_A);
      expect(call?.headers.authorization, suffix).toBeUndefined();
    }
  });

  test('a deleted consultation disappears and cannot be reopened', async ({
    page,
  }, testInfo: TestInfo) => {
    await seedSession(page, SESSION_A);
    const { calls } = await mockGateApi(page);

    await page.goto('/consultations');
    await page.getByRole('button', { name: /Delete consultation 14 Dec 2026/ }).click();
    await page.getByRole('button', { name: 'Delete', exact: true }).click();

    await expect(
      page.getByText('Consultation deleted. Audio and transcript are removed within 24 hours.'),
    ).toBeVisible();
    await expect(page.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toHaveCount(0);
    await page.screenshot({ path: testInfo.outputDir + '/gate-history-deleted.png' });

    await page.goto('/consultations/' + READY_ID + '?from=history');
    await expect(page.getByRole('heading', { name: 'This link has expired' })).toBeVisible();
    await expect(page.getByText(GATE_TRANSCRIPT)).toHaveCount(0);
    await expect(page.getByText(GATE_CONDITION)).toHaveCount(0);
    await page.screenshot({ path: testInfo.outputDir + '/gate-history-cannot-reopen.png' });
    await expectNoHorizontalOverflow(page);

    const reopen = calls.filter(
      (call) => call.method === 'GET' && call.path === '/consultations/' + READY_ID,
    );
    expect(reopen.length).toBeGreaterThanOrEqual(1);
    expect(reopen[reopen.length - 1]?.headers['x-session-key']).toBe(SESSION_A);
    expect(reopen[reopen.length - 1]?.headers.authorization).toBeUndefined();
  });

  test('another browser session sees only its own rows and cannot open the first sessions chat', async ({
    page,
  }, testInfo: TestInfo) => {
    await seedSession(page, SESSION_B);
    const { calls } = await mockGateApi(page);

    await page.goto('/consultations');
    await expect(
      page.getByText('Medicine: Artemether-Lumefantrine 20/120 mg'),
    ).toBeVisible();
    await expect(page.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toHaveCount(0);
    await expect(page.getByText(RETENTION)).toBeVisible();
    await page.screenshot({ path: testInfo.outputDir + '/gate-history-other-session.png' });

    await page.goto('/consultations/' + READY_ID + '?from=history');
    await expect(
      page.getByRole('heading', { name: "We couldn't open this consultation" }),
    ).toBeVisible();
    await expect(page.getByText(GATE_TRANSCRIPT)).toHaveCount(0);
    await expect(page.getByText(GATE_CONDITION)).toHaveCount(0);
    await page.screenshot({ path: testInfo.outputDir + '/gate-history-other-session-chat.png' });
    await expectNoHorizontalOverflow(page);

    const chatCall = calls.find(
      (call) => call.method === 'GET' && call.path === '/consultations/' + READY_ID,
    );
    expect(chatCall?.headers['x-session-key']).toBe(SESSION_B);
    expect(chatCall?.headers.authorization).toBeUndefined();
  });

  test('empty history left by expired rows still shows the retention notice', async ({
    page,
  }, testInfo: TestInfo) => {
    await seedSession(page, SESSION_A);
    await mockGateApi(page, { aRows: [] });

    await page.goto('/consultations');
    await expect(page.getByAltText('No saved consultations yet')).toBeVisible();
    await page.waitForFunction(() => {
      const el = document.querySelector('img[alt="No saved consultations yet"]');
      return el instanceof HTMLImageElement && el.complete && el.naturalWidth > 0;
    });
    await expect(page.getByRole('heading', { name: 'No saved consultations' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Start a consultation' })).toHaveAttribute(
      'href',
      '/',
    );
    await expect(page.getByText(RETENTION)).toBeVisible();
    await page.screenshot({ path: testInfo.outputDir + '/gate-history-empty.png' });
    await expectNoHorizontalOverflow(page);
  });

  test('opening History while already offline shows no rows, then loads on reconnect', async ({
    page,
  }, testInfo: TestInfo) => {
    await seedSession(page, SESSION_A);
    await page.addInitScript(() => {
      Object.defineProperty(window.navigator, 'onLine', {
        configurable: true,
        get: () => false,
      });
    });
    await mockGateApi(page);

    await page.goto('/consultations');
    await expect(page.getByText("You're offline")).toBeVisible();
    await expect(page.locator('main')).toHaveAttribute('data-history-state', 'offline');
    await expect(page.getByRole('link', { name: 'Open consultation' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Try again' })).toBeDisabled();
    await page.screenshot({ path: testInfo.outputDir + '/gate-history-offline.png' });
    await expectNoHorizontalOverflow(page);

    await page.evaluate(() => {
      Object.defineProperty(window.navigator, 'onLine', {
        configurable: true,
        get: () => true,
      });
      window.dispatchEvent(new Event('online'));
    });
    await expect(page.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeVisible();
    await expectNoHorizontalOverflow(page);
  });
});
