import { expect, test, type Page, type Route } from '@playwright/test';

/**
 * Phase 11 gate browser acceptance for Settings and app-wide preferences
 * (screen 06-settings, screen 04-consultation-chat, FEAT-012, C-002, C-003,
 * C-011, C-018, C-019, C-021, NFR-034). Gate journeys beyond the #142
 * implementer suite in settings.spec.ts: Loading and Empty states, preference
 * persistence across reload, measured text growth with no overlap or clipped
 * controls at extra-large, measured WCAG contrast on rendered text and
 * controls, device reduced-motion defaulting the preference on, save-error
 * keeping the previously applied preference, offline cannot-save, revoke
 * cancel keeping the consultation, the preferred language opening new
 * explanations, a mid-conversation Settings language change reloading the
 * current explanation, and autoplay starting only for a voiced language
 * (falling back to the play control when the browser blocks it, and explaining
 * the disabled audio when the language has no voice). Every Playwright
 * project (Mobile, Phablet, Tablet, Desktop) renders each state; screenshots
 * are captured per state. All API traffic is mocked deterministically.
 */

const API_PATTERN = /^http:\/\/(localhost|127\.0\.0\.1):8000\//;
const ACCESS_TOKEN = 'signed-token-playwright';
const SESSION_KEY = 'session-key-playwright';
const CONSULTATION_ID = 'consult-playwright';
const CHAT_ROUTE = `/consultations/${CONSULTATION_ID}`;

interface PreferenceBody {
  language: string;
  textSize: string;
  highContrast: boolean;
  autoplay: boolean;
  reduceMotion: boolean;
}

interface RecordedCall {
  method: string;
  path: string;
  body: unknown;
}

interface GateMockOptions {
  initialPreference?: PreferenceBody | null;
  getFailures?: number;
  saveFailures?: number;
  revokeFailures?: number;
  getDelayMs?: number;
}

const EN_CONDITION = 'Your blood pressure is higher than normal today.';
const HA_CONDITION = 'Hawan jini na kai ya fi yadda ya kamata girma a yau.';
const YO_CONDITION = 'Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.';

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

function summaryItem(id: string, section: string, text: string) {
  return {
    id,
    summaryId: 'summary-playwright',
    section,
    text,
    position: 0,
    flags: [],
    genericName: null,
    createdAt: '2026-12-14T10:06:00Z',
    sources: [
      { id: `source-${id}`, summaryItemId: id, segmentId: 'seg-1', quote: 'Take one tablet after breakfast.' },
    ],
  };
}

function statement(id: string, explanationId: string, section: string, text: string) {
  return {
    id,
    explanationId,
    section,
    text,
    position: 0,
    createdAt: '2026-12-14T10:07:30Z',
    citations: [
      {
        id: `citation-${id}`,
        statementId: id,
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
  };
}

function explanationFor(language: string, conditionText: string, medicineText: string) {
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
      statement(`statement-${prefix}-condition`, explanationId, 'condition', conditionText),
      statement(`statement-${prefix}-medicine`, explanationId, 'medicines', medicineText),
    ],
  };
}

function englishExplanation() {
  return explanationFor(
    'en-NG',
    `${EN_CONDITION} Rest and drink water this week.`,
    'Amlodipine 5 mg - take one tablet after breakfast.',
  );
}

function hausaExplanation() {
  return explanationFor(
    'ha',
    `${HA_CONDITION} Ku huta ku sha ruwa a wannan mako.`,
    'Amlodipine 5 mg - sha allon daya bayan karin kumallo.',
  );
}

function yorubaExplanation() {
  return explanationFor(
    'yo',
    `${YO_CONDITION} Sinmi ki o si mu omi pupo ni ose yi.`,
    'Amlodipine 5 mg - mu oogun kan lehin ounje owuro.',
  );
}

async function mockGateApi(page: Page, options: GateMockOptions = {}) {
  const state = {
    preference: options.initialPreference ?? null,
    getFailures: options.getFailures ?? 0,
    saveFailures: options.saveFailures ?? 0,
    revokeFailures: options.revokeFailures ?? 0,
    calls: [] as RecordedCall[],
    revokeCalls: 0,
  };

  await page.route(/^https?:\/\/(?!localhost|127\.0\.0\.1)/, (route) => route.abort());

  await page.route(API_PATTERN, async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const corsHeaders = {
      'access-control-allow-origin': '*',
      'access-control-allow-methods': 'GET, PUT, POST, OPTIONS',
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
    state.calls.push({ method: request.method(), path: url.pathname, body });

    const fulfillJson = async (status: number, payload: unknown) => {
      await route.fulfill({
        status,
        headers: { ...corsHeaders, 'content-type': 'application/json' },
        body: JSON.stringify(payload),
      });
    };
    const errorBody = {
      error: { code: 'server_error', message: 'Gate request failed.', correlationId: 'corr-gate' },
    };
    const preferencePayload = (values: PreferenceBody) => ({
      id: 'pref-playwright',
      sessionKey: SESSION_KEY,
      ...values,
      updatedAt: '2026-12-15T10:00:00Z',
    });

    if (url.pathname === '/preferences' && request.method() === 'GET') {
      if (options.getDelayMs) {
        await new Promise((resolve) => setTimeout(resolve, options.getDelayMs));
      }
      if (state.getFailures > 0) {
        state.getFailures -= 1;
        await fulfillJson(500, errorBody);
        return;
      }
      await fulfillJson(200, {
        preference: state.preference ? preferencePayload(state.preference) : null,
      });
      return;
    }

    if (url.pathname === '/preferences/current' && request.method() === 'PUT') {
      const values = body as PreferenceBody;
      if (state.saveFailures > 0) {
        state.saveFailures -= 1;
        await fulfillJson(500, errorBody);
        return;
      }
      state.preference = values;
      await fulfillJson(200, preferencePayload(values));
      return;
    }

    if (/^\/consultations\/[^/]+\/consent\/revoke$/.test(url.pathname) && request.method() === 'POST') {
      state.revokeCalls += 1;
      if (state.revokeFailures > 0) {
        state.revokeFailures -= 1;
        await fulfillJson(500, errorBody);
        return;
      }
      await fulfillJson(200, { id: 'consent-playwright', consultationId: CONSULTATION_ID });
      return;
    }

    if (url.pathname === `/consultations/${CONSULTATION_ID}` && request.method() === 'GET') {
      await fulfillJson(200, consultation());
      return;
    }
    if (url.pathname === `/consultations/${CONSULTATION_ID}/recording/status` && request.method() === 'GET') {
      await fulfillJson(200, { recording: recording() });
      return;
    }
    if (url.pathname === `/consultations/${CONSULTATION_ID}/transcript` && request.method() === 'GET') {
      await fulfillJson(200, { segments: transcripts() });
      return;
    }
    if (url.pathname === `/consultations/${CONSULTATION_ID}/summary` && request.method() === 'GET') {
      await fulfillJson(200, {
        summary: {
          id: 'summary-playwright',
          consultationId: CONSULTATION_ID,
          status: 'ready',
          createdAt: '2026-12-14T10:06:00Z',
          updatedAt: '2026-12-14T10:06:00Z',
        },
        items: [
          summaryItem('condition-1', 'condition', 'Higher blood pressure today'),
          summaryItem('medicine-1', 'medicines', 'Amlodipine 5 mg'),
        ],
      });
      return;
    }
    if (url.pathname === `/consultations/${CONSULTATION_ID}/explanation` && request.method() === 'GET') {
      const language = url.searchParams.get('language');
      const payload =
        language === 'ha'
          ? hausaExplanation()
          : language === 'yo'
            ? yorubaExplanation()
            : englishExplanation();
      await fulfillJson(200, payload);
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/explanation/translations` &&
      request.method() === 'POST'
    ) {
      const language = (body as { language?: string } | null)?.language;
      const payload =
        language === 'ha'
          ? hausaExplanation()
          : language === 'yo'
            ? yorubaExplanation()
            : englishExplanation();
      await fulfillJson(200, payload);
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/explanation/audio` &&
      request.method() === 'POST'
    ) {
      const part =
        typeof body === 'object' && body !== null && 'part' in body
          ? Number((body as { part: unknown }).part)
          : 0;
      await route.fulfill({
        status: 200,
        headers: {
          ...corsHeaders,
          'content-type': 'audio/mpeg',
          'x-audio-duration-seconds': '30',
          'x-audio-part-index': String(Number.isFinite(part) ? part : 0),
          'x-audio-part-count': '1',
        },
        body: Buffer.from('FAKE-MP3-GATE'),
      });
      return;
    }
    if (url.pathname === `/consultations/${CONSULTATION_ID}/conversation` && request.method() === 'GET') {
      await fulfillJson(200, { messages: [] });
      return;
    }
    if (url.pathname === `/consultations/${CONSULTATION_ID}/medicine-checks` && request.method() === 'GET') {
      await fulfillJson(200, { medicineChecks: [] });
      return;
    }

    await fulfillJson(404, errorBody);
  });

  return state;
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
  '    this.paused = false;',
  '  }',
  '  pause() { this.pauseCalls += 1; this.paused = true; }',
  '  removeAttribute(name) { if (name === "src") this._src = ""; }',
  '  load() {}',
  '}',
  'window.Audio = GateAudio;',
].join('\n');

interface GateAudioInfo {
  playCalls: number;
  paused: boolean;
}

async function installFakeAudio(page: Page, mode: string = 'ok'): Promise<void> {
  await page.addInitScript(FAKE_AUDIO_SCRIPT);
  if (mode !== 'ok') {
    await page.addInitScript((m) => {
      (window as unknown as { __gateAudioMode: string }).__gateAudioMode = m;
    }, mode);
  }
}

async function gateAudios(page: Page): Promise<GateAudioInfo[]> {
  return page.evaluate(() => {
    const w = window as unknown as { __gateAudios: Array<{ playCalls: number; paused: boolean }> };
    return (w.__gateAudios ?? []).map((a) => ({ playCalls: a.playCalls, paused: a.paused }));
  });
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

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  const hasHorizontalOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(hasHorizontalOverflow).toBe(false);
}

/** WCAG contrast of one rendered element's text against its effective background (NFR-034). */
function measureContrast(element: HTMLElement): number {
  const parse = (value: string): [number, number, number] => {
    const parts = value.match(/[\d.]+/g) ?? [];
    return [Number(parts[0] ?? 0), Number(parts[1] ?? 0), Number(parts[2] ?? 0)];
  };
  const luminance = (rgb: [number, number, number]) => {
    const channel = (c: number) => {
      const s = c / 255;
      return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * channel(rgb[0]) + 0.7152 * channel(rgb[1]) + 0.0722 * channel(rgb[2]);
  };
  const foreground = parse(getComputedStyle(element).color);
  let background: [number, number, number] = [255, 255, 255];
  let node: HTMLElement | null = element;
  while (node) {
    const color = getComputedStyle(node).backgroundColor;
    if (color && color !== 'transparent' && !/, 0\)$/.test(color)) {
      background = parse(color);
      break;
    }
    node = node.parentElement;
  }
  const lighter = Math.max(luminance(foreground), luminance(background));
  const darker = Math.min(luminance(foreground), luminance(background));
  return (lighter + 0.05) / (darker + 0.05);
}

function putCalls(state: { calls: RecordedCall[] }): RecordedCall[] {
  return state.calls.filter((c) => c.method === 'PUT' && c.path === '/preferences/current');
}

function translationCalls(state: { calls: RecordedCall[] }): RecordedCall[] {
  return state.calls.filter((c) => c.path.endsWith('/explanation/translations'));
}

function audioCalls(state: { calls: RecordedCall[] }): RecordedCall[] {
  return state.calls.filter((c) => c.path.endsWith('/explanation/audio'));
}

const basePreference: PreferenceBody = {
  language: 'en-NG',
  textSize: 'default',
  highContrast: false,
  autoplay: false,
  reduceMotion: false,
};

test.describe('Phase 11 gate: Settings screen (screen 06-settings, FEAT-012)', () => {
  test('loading skeleton holds, then Empty defaults with the preview', async ({ page }, testInfo) => {
    await mockGateApi(page, { initialPreference: null, getDelayMs: 1500 });

    await page.goto('/settings');

    const main = page.locator('main[data-settings-state]');
    await expect(main).toHaveAttribute('data-settings-state', 'loading');
    await expect(page.getByLabel('Explanation language')).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-settings-loading.png`, fullPage: true });

    await expect(page.getByLabel('Explanation language')).toHaveValue('en-NG');
    await expect(main).toHaveAttribute('data-settings-state', 'empty');
    await expect(page.getByRole('radio', { name: 'Default', exact: true })).toBeChecked();
    await expect(page.getByRole('switch', { name: /High contrast/ })).not.toBeChecked();
    await expect(page.getByRole('switch', { name: /Autoplay audio/ })).not.toBeChecked();
    await expect(page.getByText('Audio: Tap Play to listen in English (Nigeria).')).toBeVisible();
    await expectNoHorizontalOverflow(page);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-settings-empty.png`, fullPage: true });
  });

  test('preference persists across reload from the server copy', async ({ page }) => {
    const state = await mockGateApi(page, {
      initialPreference: { ...basePreference, language: 'yo', textSize: 'large' },
    });

    await page.goto('/settings');
    await expect(page.getByLabel('Explanation language')).toHaveValue('yo');

    await page.getByLabel('Explanation language').selectOption('ha');
    await page.getByRole('switch', { name: /High contrast/ }).click();
    await expect
      .poll(() => page.evaluate(() => document.documentElement.dataset.highContrast ?? ''))
      .toBe('true');

    await page.reload();

    await expect(page.getByLabel('Explanation language')).toHaveValue('ha');
    await expect(page.getByRole('radio', { name: 'Large', exact: true })).toBeChecked();
    await expect(page.getByRole('switch', { name: /High contrast/ })).toBeChecked();
    await expect(page.locator('[data-preview-text-size]')).toHaveAttribute('data-high-contrast', 'true');
    const cached = await page.evaluate(() => localStorage.getItem('medclarity.preference') ?? '');
    expect(JSON.parse(cached)).toMatchObject({ language: 'ha', highContrast: true });
    expect(putCalls(state).length).toBeGreaterThanOrEqual(2);
  });

  test('text sizes grow the preview with no overlap or clipped controls at extra-large', async ({
    page,
  }, testInfo) => {
    await mockGateApi(page, { initialPreference: basePreference });

    await page.goto('/settings');
    await expect(page.getByLabel('Explanation language')).toHaveValue('en-NG');

    const sampleFontSize = () =>
      page
        .locator('[data-preview-text-size] p')
        .first()
        .evaluate((el) => parseFloat(getComputedStyle(el).fontSize));

    const defaultSize = await sampleFontSize();

    await page.getByRole('radio', { name: 'Large', exact: true }).click();
    await expect(page.locator('[data-preview-text-size]')).toHaveAttribute('data-preview-text-size', 'large');
    const largeSize = await sampleFontSize();

    await page.getByRole('radio', { name: 'Extra large', exact: true }).click();
    await expect(page.locator('[data-preview-text-size]')).toHaveAttribute('data-preview-text-size', 'xlarge');
    const xlargeSize = await sampleFontSize();

    expect(largeSize).toBeGreaterThan(defaultSize);
    expect(xlargeSize).toBeGreaterThan(largeSize);

    const layout = await page.evaluate(() => {
      const selectors: Array<[string, string]> = [
        ['language', '#settings-language'],
        ['text-size', 'fieldset'],
        ['high-contrast', 'label[for="settings-high-contrast"]'],
        ['autoplay', 'label[for="settings-autoplay"]'],
        ['reduce-motion', 'label[for="settings-reduce-motion"]'],
        ['preview', '[data-preview-text-size]'],
      ];
      const rects = selectors.map(([name, selector]) => {
        const el = document.querySelector(selector);
        const rect = el?.getBoundingClientRect();
        return {
          name,
          left: rect?.left ?? -1,
          right: rect?.right ?? -1,
          top: rect?.top ?? 0,
          bottom: rect?.bottom ?? 0,
        };
      });
      const overlaps: string[] = [];
      for (let i = 0; i < rects.length; i += 1) {
        for (let j = i + 1; j < rects.length; j += 1) {
          const a = rects[i];
          const b = rects[j];
          const overlapX = Math.min(a.right, b.right) - Math.max(a.left, b.left);
          const overlapY = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
          if (overlapX > 1 && overlapY > 1) {
            overlaps.push(`${a.name}/${b.name}`);
          }
        }
      }
      const clipped = rects
        .filter((r) => r.left < -1 || r.right > window.innerWidth + 1)
        .map((r) => r.name);
      return { overlaps, clipped };
    });
    expect(layout.overlaps).toEqual([]);
    expect(layout.clipped).toEqual([]);
    await expectNoHorizontalOverflow(page);

    for (const name of ['Extra large'] as const) {
      const radio = page.getByRole('radio', { name, exact: true });
      await radio.scrollIntoViewIfNeeded();
      await expect(radio).toBeVisible();
    }
    await page.screenshot({
      path: `${testInfo.outputDir}/gate-settings-xlarge.png`,
      fullPage: true,
    });
  });

  test('high contrast meets the WCAG AA target on rendered text and controls', async ({ page }) => {
    await mockGateApi(page, { initialPreference: basePreference });

    await page.goto('/settings');
    await expect(page.getByLabel('Explanation language')).toHaveValue('en-NG');

    const sampleText = page.locator('[data-preview-text-size] p').first();

    await page.getByRole('switch', { name: /High contrast/ }).click();
    await expect(page.locator('[data-preview-text-size]')).toHaveAttribute('data-high-contrast', 'true');

    const sampleRatio = await sampleText.evaluate(measureContrast);
    const titleRatio = await page
      .getByRole('heading', { name: 'Live preview' })
      .evaluate(measureContrast);
    const switchLabelRatio = await page
      .locator('label[for="settings-high-contrast"] span span')
      .first()
      .evaluate(measureContrast);
    const backRatio = await page
      .getByRole('link', { name: 'Back to welcome' })
      .evaluate(measureContrast);

    for (const ratio of [sampleRatio, titleRatio, switchLabelRatio, backRatio]) {
      expect(ratio).toBeGreaterThanOrEqual(4.5);
    }
    await expectNoHorizontalOverflow(page);
  });

  test('reduce motion stops the preview loop and zeroes the motion tokens', async ({ page }) => {
    await mockGateApi(page, { initialPreference: basePreference });

    await page.goto('/settings');
    await expect(page.getByLabel('Explanation language')).toHaveValue('en-NG');

    const dotAnimation = () =>
      page
        .locator('[data-preview-text-size] div[aria-hidden="true"] span')
        .first()
        .evaluate((el) => getComputedStyle(el).animationName);
    await expect.poll(dotAnimation).not.toBe('none');

    await page.getByRole('switch', { name: /Reduce motion/ }).click();
    await expect(page.getByText('Motion: Reduced — loops paused and transitions off.')).toBeVisible();
    await expect.poll(dotAnimation).toBe('none');

    const tokens = await page.evaluate(() => {
      const style = getComputedStyle(document.documentElement);
      return {
        breathe: style.getPropertyValue('--mc-motion-ambient-breathe-duration').trim(),
        stateChange: style.getPropertyValue('--mc-motion-state-change-duration').trim(),
      };
    });
    expect(['0ms', '0s']).toContain(tokens.breathe);
    expect(['0ms', '0s']).toContain(tokens.stateChange);
  });

  test('autoplay preview notes: voiced autoplay-on vs voiceless explanation', async ({ page }) => {
    await mockGateApi(page, {
      initialPreference: { ...basePreference, language: 'ha', autoplay: true },
    });

    await page.goto('/settings');
    await expect(page.getByLabel('Explanation language')).toHaveValue('ha');
    await expect(
      page.getByText('Audio: Autoplay on — starts after the explanation is visible.'),
    ).toBeVisible();

    await page.getByLabel('Explanation language').selectOption('yo');
    await expect(
      page.getByText('Audio: Not available in Yoruba. You can listen in English instead.'),
    ).toBeVisible();
    await expect(
      page.getByText('Audio: Autoplay on — starts after the explanation is visible.'),
    ).toHaveCount(0);
  });

  test('save error keeps the previous applied preference after reload', async ({ page }, testInfo) => {
    const state = await mockGateApi(page, {
      initialPreference: { ...basePreference, language: 'yo', textSize: 'large' },
      saveFailures: 99,
    });

    await page.goto('/settings');
    await expect(page.getByLabel('Explanation language')).toHaveValue('yo');

    await page.getByRole('switch', { name: /High contrast/ }).click();

    const alert = page.locator('[data-failure-kind="error"]').first();
    await expect(alert).toContainText("We couldn't save your settings.");
    await expect
      .poll(() => page.evaluate(() => document.documentElement.dataset.highContrast ?? ''))
      .not.toBe('true');
    expect(state.preference?.highContrast).toBe(false);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-settings-save-error.png`, fullPage: true });

    await page.reload();
    await expect(page.getByLabel('Explanation language')).toHaveValue('yo');
    await expect(page.getByRole('switch', { name: /High contrast/ })).not.toBeChecked();
  });

  test('offline leaves changes unsavable and issues no save', async ({ page }) => {
    const state = await mockGateApi(page, {
      initialPreference: { ...basePreference, language: 'yo' },
    });

    await page.goto('/settings');
    await expect(page.getByLabel('Explanation language')).toHaveValue('yo');
    const putsBefore = putCalls(state).length;

    await page.evaluate(() => {
      Object.defineProperty(window.navigator, 'onLine', { configurable: true, get: () => false });
      window.dispatchEvent(new Event('offline'));
    });

    await expect(page.getByText('Changes cannot be saved while you are offline.')).toBeVisible();
    await expect(page.getByLabel('Explanation language')).toBeDisabled();
    await expect(page.getByRole('switch', { name: /High contrast/ })).toBeDisabled();
    expect(putCalls(state)).toHaveLength(putsBefore);
  });

  test('revoke cancel keeps the consultation and issues no revocation', async ({ page }, testInfo) => {
    const state = await mockGateApi(page, { initialPreference: basePreference });

    await page.goto('/settings?consultationId=cons-1');
    await page.getByRole('button', { name: 'Revoke consent & delete' }).click();

    const dialog = page.getByRole('dialog');
    await expect(dialog).toContainText('Revoke consent and delete consultation?');
    await page.screenshot({ path: `${testInfo.outputDir}/gate-settings-delete-open.png`, fullPage: true });

    await dialog.getByRole('button', { name: 'Cancel' }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page).toHaveURL(/\/settings/);
    expect(state.revokeCalls).toBe(0);
  });
});

test.describe('Phase 11 gate: device reduced-motion default (FEAT-012)', () => {
  test.use({ reducedMotion: 'reduce' });

  test('device prefers-reduced-motion turns the preference on with no loop', async ({
    page,
  }, testInfo) => {
    await mockGateApi(page, { initialPreference: null });

    await page.goto('/settings');

    await expect(page.getByRole('switch', { name: /Reduce motion/ })).toBeChecked();
    await expect
      .poll(() => page.evaluate(() => document.documentElement.dataset.reduceMotion ?? ''))
      .toBe('true');
    await expect(page.getByText('Motion: Reduced — loops paused and transitions off.')).toBeVisible();

    const dotAnimation = await page
      .locator('[data-preview-text-size] div[aria-hidden="true"] span')
      .first()
      .evaluate((el) => getComputedStyle(el).animationName);
    expect(dotAnimation).toBe('none');

    await page.screenshot({
      path: `${testInfo.outputDir}/gate-settings-device-reduced-motion.png`,
      fullPage: true,
    });
  });
});

test.describe('Phase 11 gate: preferences applied in Consultation Chat (FEAT-012)', () => {
  test('preferred language opens the new explanation version', async ({ page }) => {
    await installFakeAudio(page);
    await seedFlow(page);
    const state = await mockGateApi(page, {
      initialPreference: { ...basePreference, language: 'ha' },
    });

    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(HA_CONDITION)).toBeVisible();
    expect(translationCalls(state).map((c) => c.body)).toEqual([{ language: 'ha' }]);
    expect(audioCalls(state)).toHaveLength(0);
  });

  test('mid-conversation Settings language change reloads the current explanation', async ({
    page,
  }, testInfo) => {
    await installFakeAudio(page);
    await seedFlow(page);
    const state = await mockGateApi(page, { initialPreference: basePreference });

    await page.goto(CHAT_ROUTE);
    await expect(page.getByText(EN_CONDITION)).toBeVisible();

    await page.getByRole('link', { name: 'Settings', exact: true }).click();
    await expect(page).toHaveURL(/\/settings/);
    await expect(page.getByLabel('Explanation language')).toHaveValue('en-NG');
    await page.getByLabel('Explanation language').selectOption('ha');
    await expect.poll(() => state.preference?.language ?? '').toBe('ha');

    await page.getByRole('link', { name: 'Back to consultation' }).click();

    await expect(page.getByText(HA_CONDITION)).toBeVisible();
    expect(
      translationCalls(state).some(
        (c) => (c.body as { language?: string } | null)?.language === 'ha',
      ),
    ).toBe(true);
    await page.screenshot({
      path: `${testInfo.outputDir}/gate-chat-mid-conversation-language.png`,
      fullPage: true,
    });
  });

  test('autoplay on with a voiced language starts audio without a tap', async ({ page }, testInfo) => {
    await installFakeAudio(page);
    await seedFlow(page);
    const state = await mockGateApi(page, {
      initialPreference: { ...basePreference, autoplay: true },
    });

    await page.goto(CHAT_ROUTE);
    await expect(page.getByText(EN_CONDITION)).toBeVisible();

    const region = page.getByRole('region', { name: 'Explanation audio player' });
    await expect(region).toHaveAttribute('data-audio-player-status', 'playing');
    expect((await gateAudios(page)).some((a) => a.playCalls >= 1)).toBe(true);
    expect(audioCalls(state).map((c) => c.body)).toEqual([{ language: 'en-NG', part: 0 }]);
    await page.screenshot({ path: `${testInfo.outputDir}/gate-chat-autoplay-playing.png`, fullPage: true });
  });

  test('autoplay blocked by the browser falls back to the play control', async ({ page }) => {
    await installFakeAudio(page, 'block-first');
    await seedFlow(page);
    await mockGateApi(page, {
      initialPreference: { ...basePreference, autoplay: true },
    });

    await page.goto(CHAT_ROUTE);
    await expect(page.getByText(EN_CONDITION)).toBeVisible();

    const region = page.getByRole('region', { name: 'Explanation audio player' });
    await expect(region).toHaveAttribute('data-audio-player-status', 'blocked');
    await expect(region.getByText('Audio is ready. Tap play to listen.')).toBeVisible();
    await expect(
      page.getByRole('button', { name: 'Play explanation audio', exact: true }),
    ).toBeVisible();
    expect((await gateAudios(page))[0]?.playCalls).toBe(1);
  });

  test('autoplay on with a voiceless language explains the audio and never plays', async ({
    page,
  }, testInfo) => {
    await installFakeAudio(page);
    await seedFlow(page);
    const state = await mockGateApi(page, {
      initialPreference: { ...basePreference, language: 'yo', autoplay: true },
    });

    await page.goto(CHAT_ROUTE);

    await expect(page.getByText(YO_CONDITION)).toBeVisible();
    await expect(page.getByText('Audio is not available in Yoruba.')).toBeVisible();
    await expect(page.getByText('You can listen in English instead.')).toBeVisible();
    expect(audioCalls(state)).toHaveLength(0);
    expect((await gateAudios(page)).every((a) => a.playCalls === 0)).toBe(true);
    const region = page.getByRole('region', { name: 'Explanation audio player' });
    await expect(region).toHaveAttribute('data-audio-player-status', 'idle');
    await page.screenshot({
      path: `${testInfo.outputDir}/gate-chat-autoplay-voiceless.png`,
      fullPage: true,
    });
  });
});