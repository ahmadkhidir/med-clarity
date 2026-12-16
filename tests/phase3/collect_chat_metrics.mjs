// Renders every declared Phase 3 Consultation Chat state at Mobile, Phablet, Tablet, and Desktop
// against deterministic mocked C-006/C-013/C-014/C-015 responses and prints layout, typography,
// state, control, contrast, motion, and keyboard-focus measurements as JSON for the Phase 3 gate
// (FEAT-003, C-006, C-013, C-014, C-015, C-016, NFR-001, NFR-034, NFR-035; screen
// 04-consultation-chat, Stitch project 17458754848807280155 Consultation Chat design).
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(here, '..', '..');
const clientRequire = createRequire(resolve(repoRoot, 'client', 'package.json'));
const { chromium } = clientRequire('@playwright/test');

const [clientUrl, apiBaseUrl, screenshotDir] = process.argv.slice(2);
if (!clientUrl || !apiBaseUrl) {
  console.error(
    'Usage: node collect_chat_metrics.mjs <client-url> <api-base-url> [screenshot-dir]',
  );
  process.exit(2);
}
if (screenshotDir) {
  mkdirSync(screenshotDir, { recursive: true });
}

const targets = [
  { name: 'mobile', width: 390, height: 844, hasTouch: true },
  { name: 'phablet', width: 440, height: 900, hasTouch: true },
  { name: 'tablet', width: 768, height: 1024, hasTouch: true },
  { name: 'desktop', width: 1280, height: 900, hasTouch: false },
];

const states = [
  'loading',
  'error',
  'processing',
  'transcript',
  'unclear',
  'audio_expired',
  'offline',
  'expired',
  'no_usable_speech',
];

const CONSULTATION_ID = 'consult-playwright';
const ACCESS_TOKEN = 'chat-gate-access-token';
const SESSION_KEY = 'chat-gate-session-key';

function consultation(overrides = {}) {
  return {
    id: CONSULTATION_ID,
    status: 'ready',
    createdAt: '2026-12-16T10:00:00Z',
    updatedAt: '2026-12-16T10:05:00Z',
    followUpDate: null,
    retentionExpiresAt: '2026-12-30T10:00:00Z',
    ...overrides,
  };
}

function recording(overrides = {}) {
  return {
    id: 'recording-playwright',
    status: 'transcribed',
    durationSeconds: 372,
    mimeType: 'audio/webm',
    sizeBytes: 2048,
    rejectionReason: null,
    uploadedAt: '2026-12-16T10:00:00Z',
    expiresAt: '2026-12-17T10:00:00Z',
    ...overrides,
  };
}

function transcriptSegments() {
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
      createdAt: '2026-12-16T10:06:00Z',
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
      createdAt: '2026-12-16T10:06:00Z',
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
      createdAt: '2026-12-16T10:06:00Z',
    },
  ];
}

function errorEnvelope(code, message, retryable) {
  return {
    error: { code, message, correlationId: 'corr-chat-gate', retryable },
  };
}

async function seedFlow(context) {
  await context.addInitScript(
    ({ consultationId, accessToken, sessionKey }) => {
      sessionStorage.setItem(
        'medclarity.consultationFlow',
        JSON.stringify({ consultationId, accessToken }),
      );
      localStorage.setItem('medclarity.sessionKey', sessionKey);
    },
    {
      consultationId: CONSULTATION_ID,
      accessToken: ACCESS_TOKEN,
      sessionKey: SESSION_KEY,
    },
  );
}

async function installFakeAudio(context) {
  await context.addInitScript(() => {
    const target = window.__chatGate = { audios: [] };
    class FakeAudio {
      src;
      currentTime = 0;
      paused = true;
      playCalls = 0;
      pauseCalls = 0;
      listeners = new Map();

      constructor(src) {
        this.src = src;
        target.audios.push(this);
      }
      addEventListener(type, listener) {
        const set = this.listeners.get(type) ?? new Set();
        set.add(listener);
        this.listeners.set(type, set);
      }
      removeEventListener(type, listener) {
        this.listeners.get(type)?.delete(listener);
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
    Object.defineProperty(window, 'Audio', { configurable: true, value: FakeAudio });
  });
}

async function installMocks(page, apiBaseUrl, state) {
  const calls = [];
  const escaped = apiBaseUrl.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const apiPattern = new RegExp(`^${escaped}/consultations/`);
  const corsHeaders = {
    'access-control-allow-origin': '*',
    'access-control-allow-methods': 'GET, POST, OPTIONS',
    'access-control-allow-headers':
      'authorization, content-type, x-correlation-id, x-session-key, range',
    'access-control-expose-headers': 'content-type, content-range, accept-ranges, x-correlation-id',
  };
  const delay = (ms) => new Promise((resolveTimeout) => setTimeout(resolveTimeout, ms));

  await page.route(apiPattern, async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: corsHeaders });
      return;
    }
    calls.push({
      method: request.method(),
      path: url.pathname,
      headers: request.headers(),
    });
    const fulfillJson = async (status, payload) => {
      await route.fulfill({
        status,
        headers: { ...corsHeaders, 'content-type': 'application/json' },
        body: JSON.stringify(payload),
      });
    };

    if (url.pathname === `/consultations/${CONSULTATION_ID}` && request.method() === 'GET') {
      if (state === 'loading') {
        await delay(15000);
        await fulfillJson(200, consultation());
        return;
      }
      if (state === 'error') {
        await fulfillJson(500, errorEnvelope('internal_error', 'Server error.', true));
        return;
      }
      if (state === 'expired') {
        await fulfillJson(410, errorEnvelope('gone', 'This link expired.', false));
        return;
      }
      if (state === 'processing') {
        await fulfillJson(200, consultation({ status: 'processing' }));
        return;
      }
      if (state === 'no_usable_speech') {
        await fulfillJson(200, consultation({ status: 'recording' }));
        return;
      }
      await fulfillJson(200, consultation());
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/recording/status` &&
      request.method() === 'GET'
    ) {
      if (state === 'loading') {
        await delay(15000);
        await fulfillJson(200, { recording: recording() });
        return;
      }
      if (state === 'processing') {
        await fulfillJson(200, { recording: recording({ status: 'accepted' }) });
        return;
      }
      if (state === 'no_usable_speech') {
        await fulfillJson(200, {
          recording: recording({ status: 'rejected', rejectionReason: 'no_speech' }),
        });
        return;
      }
      if (state === 'error' || state === 'expired') {
        await fulfillJson(200, { recording: null });
        return;
      }
      await fulfillJson(200, { recording: recording() });
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/transcript` &&
      request.method() === 'GET'
    ) {
      if (state === 'processing') {
        await fulfillJson(
          409,
          errorEnvelope('conflict', 'The transcript is not available.', false),
        );
        return;
      }
      if (state === 'no_usable_speech') {
        await fulfillJson(
          409,
          errorEnvelope('conflict', 'The transcript is not available.', false),
        );
        return;
      }
      await fulfillJson(200, { segments: transcriptSegments() });
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/recording/audio` &&
      request.method() === 'GET'
    ) {
      if (state === 'audio_expired') {
        await fulfillJson(410, errorEnvelope('recording_expired', 'Recording audio expired.', false));
        return;
      }
      await route.fulfill({
        status: 200,
        headers: {
          ...corsHeaders,
          'content-type': 'audio/wav',
          'accept-ranges': 'bytes',
        },
        body: Buffer.from([0x52, 0x49, 0x46, 0x46, 0, 0, 0, 0, 0x57, 0x41, 0x56, 0x45]),
      });
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/transcription/retry` &&
      request.method() === 'POST'
    ) {
      await fulfillJson(202, consultation({ status: 'processing' }));
      return;
    }

    await fulfillJson(404, errorEnvelope('not_found', 'The requested resource was not found.', false));
  });

  return { calls };
}

async function setBrowserOnline(page, online) {
  await page.evaluate((nextOnline) => {
    Object.defineProperty(navigator, 'onLine', {
      configurable: true,
      get: () => nextOnline,
    });
    window.dispatchEvent(new Event(nextOnline ? 'online' : 'offline'));
  }, online);
}

async function waitForChatState(page, state, timeout = 10000) {
  await page.waitForSelector(`main[data-chat-state="${state}"]`, { timeout });
}

async function bringToState(page, state) {
  const navigationResponse = await page.goto(
    `${clientUrl}/consultations/${CONSULTATION_ID}`,
    { waitUntil: 'load' },
  );
  if (state === 'loading') {
    await waitForChatState(page, 'loading');
    return navigationResponse;
  }
  if (state === 'error') {
    await waitForChatState(page, 'error');
    return navigationResponse;
  }
  if (state === 'expired') {
    await waitForChatState(page, 'expired');
    return navigationResponse;
  }
  if (state === 'processing') {
    await waitForChatState(page, 'processing');
    return navigationResponse;
  }
  if (state === 'no_usable_speech') {
    await waitForChatState(page, 'no_usable_speech');
    return navigationResponse;
  }
  await waitForChatState(page, 'transcript');
  if (state === 'transcript') return navigationResponse;
  if (state === 'unclear') {
    await page.getByRole('button', { name: /should I take the other one at night/ }).click();
    await page.waitForFunction(
      () => document.querySelector('section[data-audio-status]')?.getAttribute('data-audio-status') === 'playing',
      null,
      { timeout: 5000 },
    );
    return navigationResponse;
  }
  if (state === 'audio_expired') {
    await page.getByRole('button', { name: /Take one tablet after breakfast/ }).click();
    await page.waitForFunction(
      () => document.querySelector('section[data-audio-status]')?.getAttribute('data-audio-status') === 'expired',
      null,
      { timeout: 5000 },
    );
    return navigationResponse;
  }
  if (state === 'offline') {
    await setBrowserOnline(page, false);
    await waitForChatState(page, 'offline');
    return navigationResponse;
  }
  throw new Error(`Unknown state ${state}`);
}

async function collectMetrics(page) {
  return page.evaluate(() => {
    const round = (value) => Math.round(value * 100) / 100;
    const rect = (element) => {
      if (!element) return null;
      const box = element.getBoundingClientRect();
      return {
        x: round(box.x),
        y: round(box.y),
        width: round(box.width),
        height: round(box.height),
        top: round(box.top),
        bottom: round(box.bottom),
        left: round(box.left),
        right: round(box.right),
      };
    };
    const isVisible = (element) => {
      if (!element) return false;
      const style = getComputedStyle(element);
      const box = element.getBoundingClientRect();
      return (
        style.display !== 'none' &&
        style.visibility !== 'hidden' &&
        Number(style.opacity) !== 0 &&
        box.width > 0 &&
        box.height > 0
      );
    };
    const styleInfo = (element) => {
      if (!element) return null;
      const style = getComputedStyle(element);
      return {
        color: style.color,
        backgroundColor: style.backgroundColor,
        borderColor: style.borderColor,
        borderRadius: style.borderRadius,
        fontFamily: style.fontFamily,
        fontSize: style.fontSize,
        fontWeight: style.fontWeight,
        lineHeight: style.lineHeight,
        paddingLeft: style.paddingLeft,
        paddingRight: style.paddingRight,
        maxWidth: style.maxWidth,
        textAlign: style.textAlign,
        animationName: style.animationName,
        animationDuration: style.animationDuration,
        animationIterationCount: style.animationIterationCount,
      };
    };
    const control = (element) => {
      if (!element) return null;
      const label = element.closest('label');
      return {
        tag: element.tagName,
        type: element.getAttribute('type'),
        role: element.getAttribute('role'),
        text: (element.innerText || element.textContent || '').trim(),
        ariaLabel: element.getAttribute('aria-label'),
        ariaPressed: element.getAttribute('aria-pressed'),
        ariaSelected: element.getAttribute('aria-selected'),
        ariaBusy: element.getAttribute('aria-busy'),
        href: element.getAttribute('href'),
        disabled: Boolean(element.disabled),
        dataUnclear: element.getAttribute('data-unclear'),
        visible: isVisible(element) || (label ? isVisible(label) : false),
        rect: rect(element),
        targetRect: rect(label) || rect(element),
        style: styleInfo(element),
      };
    };

    const parseColor = (value) => {
      const match = value.match(/rgba?\(([^)]+)\)/);
      if (!match) return null;
      const parts = match[1]
        .split(/[,\s/]+/)
        .filter(Boolean)
        .map(Number);
      if (parts.length < 3 || parts.some(Number.isNaN)) return null;
      return { r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1 };
    };
    const composite = (top, bottom) => {
      const alpha = top.a + bottom.a * (1 - top.a);
      if (alpha === 0) return { r: 0, g: 0, b: 0, a: 0 };
      return {
        r: (top.r * top.a + bottom.r * bottom.a * (1 - top.a)) / alpha,
        g: (top.g * top.a + bottom.g * bottom.a * (1 - top.a)) / alpha,
        b: (top.b * top.a + bottom.b * bottom.a * (1 - top.a)) / alpha,
        a: alpha,
      };
    };
    const effectiveBackground = (element) => {
      const layers = [];
      for (let current = element; current; current = current.parentElement) {
        const background = parseColor(getComputedStyle(current).backgroundColor);
        if (background && background.a > 0) layers.push(background);
      }
      let result = { r: 255, g: 255, b: 255, a: 1 };
      for (let index = layers.length - 1; index >= 0; index -= 1) {
        result = composite(layers[index], result);
      }
      return result;
    };
    const luminance = ({ r, g, b }) => {
      const channels = [r, g, b].map((value) => {
        const normalized = value / 255;
        return normalized <= 0.04045
          ? normalized / 12.92
          : ((normalized + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
    };
    const contrastRatio = (foreground, background) => {
      const lighter = Math.max(luminance(foreground), luminance(background));
      const darker = Math.min(luminance(foreground), luminance(background));
      return (lighter + 0.05) / (darker + 0.05);
    };

    const main = document.querySelector('main');
    const header = document.querySelector('header');
    const h1 = main?.querySelector('h1') ?? null;
    const bodyStyle = getComputedStyle(document.body);
    const mainStyle = main ? getComputedStyle(main) : null;

    const buttons = [...(main?.querySelectorAll('button') ?? [])].map(control);
    const mainLinks = [...(main?.querySelectorAll('a') ?? [])].map(control);
    const headerLinks = [...(header?.querySelectorAll('a') ?? [])].map(control);
    const alerts = [...(main?.querySelectorAll('[role="alert"]') ?? [])]
      .filter(isVisible)
      .map((element) => ({ text: element.innerText.trim(), rect: rect(element), style: styleInfo(element) }));
    const statusTexts = [...(main?.querySelectorAll('[role="status"]') ?? [])]
      .filter(isVisible)
      .map((element) => (element.innerText || element.textContent || '').trim())
      .filter(Boolean);
    const listItems = [...(main?.querySelectorAll('ol[aria-label="Transcript lines"] > li') ?? [])].map(
      (element) => ({
        text: element.innerText.trim(),
        rect: rect(element),
        button: control(element.querySelector('button')),
      }),
    );
    const transcriptPanel = main?.querySelector('section[role="tabpanel"]') ?? null;
    const motionRive = main?.querySelector('[data-processing-motion="rive"]') ?? null;
    const motionStatic = main?.querySelector('[data-processing-motion="static"]') ?? null;
    const pulseDot = main?.querySelector('ol[aria-label="Processing steps"] li span[aria-hidden="true"]') ?? null;
    const steps = [...(main?.querySelectorAll('ol[aria-label="Processing steps"] > li') ?? [])].map(
      (element) => ({
        text: element.innerText.trim(),
        ariaCurrent: element.getAttribute('aria-current'),
      }),
    );

    const contrastCandidates = [
      ...(main?.querySelectorAll('h1, h2, p, strong, span, button, a') ?? []),
    ].filter(
      (element) =>
        (element.innerText || element.textContent || '').trim().length > 0 &&
        isVisible(element) &&
        !element.classList.contains('sr-only') &&
        !element.closest('.sr-only'),
    );
    const contrastViolations = [];
    for (const element of contrastCandidates) {
      const style = getComputedStyle(element);
      const foreground = parseColor(style.color);
      if (!foreground) continue;
      const background = effectiveBackground(element);
      const blendedForeground = composite(foreground, background);
      const ratio = contrastRatio(blendedForeground, background);
      const fontSize = Number.parseFloat(style.fontSize);
      const fontWeight = Number.parseInt(style.fontWeight, 10) || 400;
      const large = fontSize >= 24 || (fontSize >= 18.66 && fontWeight >= 700);
      const threshold = large ? 3 : 4.5;
      if (ratio + 0.01 < threshold) {
        contrastViolations.push({
          tag: element.tagName,
          text: (element.innerText || element.textContent || '').trim().slice(0, 80),
          ratio: round(ratio),
          threshold,
          color: style.color,
          background: `rgb(${Math.round(background.r)}, ${Math.round(background.g)}, ${Math.round(background.b)})`,
          fontSize: style.fontSize,
          fontWeight: style.fontWeight,
        });
      }
    }

    return {
      dataChatState: main?.getAttribute('data-chat-state') ?? null,
      ariaBusy: main?.getAttribute('aria-busy') ?? null,
      audioStatus: transcriptPanel?.getAttribute('data-audio-status') ?? null,
      htmlLang: document.documentElement.lang,
      htmlDir: document.documentElement.dir,
      title: document.title,
      bodyBackground: bodyStyle.backgroundColor,
      bodyColor: bodyStyle.color,
      bodyFontFamily: bodyStyle.fontFamily,
      innerWidth: window.innerWidth,
      innerHeight: window.innerHeight,
      scrollWidth: document.documentElement.scrollWidth,
      mainRect: rect(main),
      mainStyle: styleInfo(main),
      mainPaddingLeft: mainStyle?.paddingLeft ?? null,
      mainPaddingRight: mainStyle?.paddingRight ?? null,
      headerVisible: isVisible(header),
      headerRect: rect(header),
      headerLinks,
      h1: h1 ? { text: h1.innerText.trim(), rect: rect(h1), style: styleInfo(h1) } : null,
      buttons,
      mainLinks,
      alerts,
      statusTexts,
      listItems,
      transcriptPanelRect: rect(transcriptPanel),
      motionRive: motionRive
        ? {
            visible: isVisible(motionRive),
            rect: rect(motionRive),
            ariaLabel: motionRive.getAttribute('aria-label'),
          }
        : null,
      motionStatic: motionStatic
        ? {
            visible: isVisible(motionStatic),
            rect: rect(motionStatic),
            ariaLabel: motionStatic.getAttribute('role') === 'img' ? motionStatic.getAttribute('aria-label') : motionStatic.querySelector('[role="img"]')?.getAttribute('aria-label'),
          }
        : null,
      pulseDot: pulseDot
        ? { style: styleInfo(pulseDot), rect: rect(pulseDot) }
        : null,
      steps,
      fullText: main?.innerText ?? '',
      contrastViolations,
      todoMarkersPresent: /TODO|lorem ipsum|coming soon|placeholder/i.test(
        main?.innerText ?? '',
      ),
    };
  });
}

async function collectFocusSequence(page) {
  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    document.body.setAttribute('tabindex', '-1');
    document.body.focus();
  });
  const sequence = [];
  for (let index = 0; index < 24; index += 1) {
    await page.keyboard.press('Tab');
    // Let the 180 ms token-defined focus-ring color transition settle before measuring it.
    await page.waitForTimeout(220);
    const info = await page.evaluate(() => {
      const element = document.activeElement;
      if (!element || element === document.body) return { tag: 'BODY' };
      const style = getComputedStyle(element);
      const box = element.getBoundingClientRect();
      const label =
        element.getAttribute('aria-label') ||
        element.getAttribute('aria-labelledby') ||
        element.innerText?.trim().slice(0, 80) ||
        element.getAttribute('href') ||
        element.getAttribute('type') ||
        '';
      return {
        tag: element.tagName,
        type: element.getAttribute('type'),
        role: element.getAttribute('role'),
        href: element.getAttribute('href'),
        ariaLabel: element.getAttribute('aria-label'),
        label,
        outlineStyle: style.outlineStyle,
        outlineWidth: style.outlineWidth,
        outlineColor: style.outlineColor,
        outlineOffset: style.outlineOffset,
        width: Math.round(box.width),
        height: Math.round(box.height),
      };
    });
    const key = `${info.tag}|${info.type}|${info.href}|${info.label}`;
    if (info.tag === 'BODY' || sequence.some((entry) => entry.key === key)) break;
    sequence.push({ ...info, key });
  }
  return sequence;
}

const browser = await chromium.launch();
const results = [];
try {
  for (const target of targets) {
    for (const state of states) {
      const context = await browser.newContext({
        viewport: { width: target.width, height: target.height },
        hasTouch: target.hasTouch,
        deviceScaleFactor: 1,
      });
      await seedFlow(context);
      await installFakeAudio(context);
      const page = await context.newPage();
      const pageErrors = [];
      const consoleErrors = [];
      const failedResponses = [];
      page.on('pageerror', (error) => pageErrors.push(error.message));
      page.on('console', (message) => {
        if (message.type() === 'error') consoleErrors.push(message.text());
      });
      page.on('response', (response) => {
        if (response.status() >= 400) {
          failedResponses.push({
            status: response.status(),
            path: new URL(response.url()).pathname,
          });
        }
      });
      const harness = await installMocks(page, apiBaseUrl, state);
      const navigationResponse = await bringToState(page, state);
      // Give the Rive runtime (canvas + wasm + .riv asset) time to emit its first frame.
      await page.waitForTimeout(state === 'processing' ? 2500 : 350);
      const metrics = await collectMetrics(page);
      if (screenshotDir) {
        await page.screenshot({
          path: resolve(screenshotDir, `${state}-${target.name}.png`),
          fullPage: true,
        });
      }
      let reducedMotion = null;
      if (state === 'processing') {
        await page.emulateMedia({ reducedMotion: 'reduce' });
        try {
          await page.waitForSelector('[data-processing-motion="static"]', { timeout: 3000 });
        } catch {
          // Captured below for the gate assertion to report if the static frame never appears.
        }
        reducedMotion = await page.evaluate(() => {
          const staticFrame = document.querySelector('[data-processing-motion="static"]');
          const riveFrame = document.querySelector('[data-processing-motion="rive"]');
          const dot = document.querySelector('ol[aria-label="Processing steps"] li span[aria-hidden="true"]');
          return {
            staticVisible: Boolean(staticFrame && staticFrame.getBoundingClientRect().width > 0),
            riveCount: riveFrame ? 1 : 0,
            dotAnimationName: dot ? getComputedStyle(dot).animationName : null,
          };
        });
      }
      const focusSequence = await collectFocusSequence(page);

      results.push({
        target: target.name,
        viewport: {
          width: target.width,
          height: target.height,
          hasTouch: target.hasTouch,
        },
        requestedState: state,
        status: navigationResponse?.status() ?? null,
        pageErrors,
        consoleErrors,
        failedResponses,
        calls: harness.calls,
        reducedMotion,
        focusSequence,
        ...metrics,
      });
      await context.close();
    }
  }
} finally {
  await browser.close();
}

process.stdout.write(`${JSON.stringify({ results })}\n`);
