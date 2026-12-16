// Renders every declared Record screen state at Mobile, Phablet, Tablet, and Desktop against
// deterministic mocked C-008/C-012 responses and prints layout, typography, state, control,
// contrast, motion, and keyboard-focus measurements as JSON for the Phase 2 gate test
// (FEAT-002, C-008, C-012, C-013, C-014, NFR-020, NFR-034, NFR-035; screen 03-record).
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
    'Usage: node collect_record_metrics.mjs <client-url> <api-base-url> [screenshot-dir]',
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
  'empty',
  'error',
  'recording',
  'paused',
  'over_ten_minutes',
  'no_speech',
  'too_short',
  'offline',
];

const CONSULTATION_ID = 'consult-playwright';
const ACCESS_TOKEN = 'record-gate-access-token';
const SESSION_KEY = 'record-gate-session-key';

function consentRecord() {
  return {
    id: 'consent-playwright',
    consultationId: CONSULTATION_ID,
    patientConsented: true,
    clinicianConsented: true,
    patientConsentedAt: '2026-12-16T10:00:00Z',
    clinicianConsentedAt: '2026-12-16T10:01:00Z',
    consentMethod: 'screen',
    declinedAt: null,
    revokedAt: null,
    createdAt: '2026-12-16T10:00:00Z',
  };
}

function clientRecording(overrides = {}) {
  return {
    id: 'recording-playwright',
    status: 'accepted',
    durationSeconds: 4,
    mimeType: 'audio/wav',
    sizeBytes: 32044,
    rejectionReason: null,
    uploadedAt: '2026-12-16T10:05:00Z',
    expiresAt: '2026-12-17T10:05:00Z',
    ...overrides,
  };
}

function makeWav(durationSeconds) {
  const sampleRate = 8000;
  const dataBytes = Math.floor(durationSeconds * sampleRate);
  const buffer = Buffer.alloc(44 + dataBytes);
  buffer.write('RIFF', 0);
  buffer.writeUInt32LE(36 + dataBytes, 4);
  buffer.write('WAVE', 8);
  buffer.write('fmt ', 12);
  buffer.writeUInt32LE(16, 16);
  buffer.writeUInt16LE(1, 20);
  buffer.writeUInt16LE(1, 22);
  buffer.writeUInt32LE(sampleRate, 24);
  buffer.writeUInt32LE(sampleRate, 28);
  buffer.writeUInt16LE(1, 32);
  buffer.writeUInt16LE(8, 34);
  buffer.write('data', 36);
  buffer.writeUInt32LE(dataBytes, 40);
  return buffer;
}

const WAV_4S = makeWav(4);
const WAV_1S = makeWav(1);

async function seedApprovedFlow(context) {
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

async function installFakeMedia(context) {
  await context.addInitScript(() => {
    window.__recordGate = {
      recordings: [],
      pauses: 0,
      resumes: 0,
      trackStopped: 0,
      denyMic: false,
    };
    const target = window.__recordGate;
    const track = {
      stop() {
        target.trackStopped += 1;
      },
    };
    const mediaDevices = navigator.mediaDevices ?? {};
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: mediaDevices,
    });
    Object.defineProperty(mediaDevices, 'getUserMedia', {
      configurable: true,
      value: async () => {
        if (target.denyMic) {
          const error = new Error('Permission denied');
          error.name = 'NotAllowedError';
          throw error;
        }
        return { getTracks: () => [track] };
      },
    });

    class FakeMediaRecorder {
      static isTypeSupported(mimeType) {
        return mimeType.startsWith('audio/webm');
      }
      state = 'inactive';
      mimeType;
      ondataavailable = null;
      onstop = null;
      onerror = null;

      constructor(_stream, options) {
        this.mimeType = options?.mimeType ?? 'audio/webm';
        target.recordings.push(this);
      }
      start() {
        this.state = 'recording';
      }
      pause() {
        this.state = 'paused';
        target.pauses += 1;
      }
      resume() {
        this.state = 'recording';
        target.resumes += 1;
      }
      stop() {
        if (this.state === 'inactive') return;
        this.state = 'inactive';
        this.ondataavailable?.({
          data: new Blob(
            [new Uint8Array([0x1a, 0x45, 0xdf, 0xa3, 1, 2, 3, 4])],
            { type: 'audio/webm' },
          ),
        });
        this.onstop?.();
      }
    }

    Object.defineProperty(window, 'MediaRecorder', {
      configurable: true,
      value: FakeMediaRecorder,
    });
  });
}

async function installRecordMocks(page, apiBaseUrl, state) {
  const calls = [];
  const apiPattern = new RegExp(
    `^${apiBaseUrl.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}/consultations/`,
  );
  const corsHeaders = {
    'access-control-allow-origin': '*',
    'access-control-allow-methods': 'GET, POST, OPTIONS',
    'access-control-allow-headers':
      'authorization, content-type, x-correlation-id, x-session-key, range',
  };

  await page.route(apiPattern, async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: corsHeaders });
      return;
    }
    const postBody = request.postDataBuffer();
    calls.push({
      method: request.method(),
      path: url.pathname,
      body: postBody ? postBody.toString('utf8').slice(0, 2000) : null,
    });

    const fulfillJson = async (status, payload) => {
      await route.fulfill({
        status,
        headers: { ...corsHeaders, 'content-type': 'application/json' },
        body: JSON.stringify(payload),
      });
    };

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/consent` &&
      request.method() === 'GET'
    ) {
      if (state === 'loading') {
        await new Promise((resolveTimeout) => setTimeout(resolveTimeout, 15000));
      }
      await fulfillJson(200, { consent: consentRecord() });
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/recording` &&
      request.method() === 'POST'
    ) {
      if (state === 'over_ten_minutes') {
        await new Promise((resolveTimeout) => setTimeout(resolveTimeout, 15000));
        await fulfillJson(201, { recording: clientRecording({ mimeType: 'audio/webm' }) });
        return;
      }
      if (state === 'no_speech') {
        await fulfillJson(201, {
          recording: clientRecording({
            status: 'rejected',
            rejectionReason: 'no_speech',
            durationSeconds: 4,
            mimeType: 'audio/wav',
            sizeBytes: WAV_4S.length,
          }),
        });
        return;
      }
      await fulfillJson(201, {
        recording: clientRecording({ mimeType: 'audio/webm' }),
      });
      return;
    }

    await fulfillJson(404, {
      error: {
        code: 'not_found',
        message: 'The requested resource was not found.',
        correlationId: 'corr-record-gate-404',
      },
    });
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

async function uploadWav(page, name, buffer) {
  await page.locator('input[type="file"]').setInputFiles({
    name,
    mimeType: 'audio/wav',
    buffer,
  });
}

async function waitForRecordState(page, state, timeout = 10000) {
  await page.waitForSelector(`main[data-record-state="${state}"]`, { timeout });
}

async function bringToState(page, state) {
  const navigationResponse = await page.goto(`${clientUrl}/consultations/new/record`, {
    waitUntil: 'load',
  });
  if (state === 'loading') {
    await waitForRecordState(page, 'loading');
    return navigationResponse;
  }
  await waitForRecordState(page, 'empty');

  if (state === 'empty') return navigationResponse;

  if (state === 'error') {
    await page.evaluate(() => {
      window.__recordGate.denyMic = true;
    });
    await page.getByRole('button', { name: 'Start recording' }).click();
    await waitForRecordState(page, 'error');
    return navigationResponse;
  }

  if (state === 'too_short') {
    await uploadWav(page, 'short.wav', WAV_1S);
    await waitForRecordState(page, 'too_short');
    return navigationResponse;
  }

  if (state === 'no_speech') {
    await uploadWav(page, 'visit.wav', WAV_4S);
    await waitForRecordState(page, 'no_speech');
    return navigationResponse;
  }

  // Recording-derived states use a fake MediaRecorder and a deterministic clock.
  await page.clock.pauseAt(new Date('2026-12-16T10:05:00Z'));
  await page.getByRole('button', { name: 'Start recording' }).click();
  await waitForRecordState(page, 'recording');

  if (state === 'recording') {
    await page.clock.runFor(2000);
    return navigationResponse;
  }

  if (state === 'paused') {
    await page.clock.runFor(2000);
    await page.getByRole('button', { name: 'Pause' }).click();
    await waitForRecordState(page, 'paused');
    return navigationResponse;
  }

  if (state === 'over_ten_minutes') {
    await page.clock.runFor(600000);
    await waitForRecordState(page, 'over_ten_minutes');
    return navigationResponse;
  }

  if (state === 'offline') {
    await page.clock.runFor(2000);
    await setBrowserOnline(page, false);
    await waitForRecordState(page, 'offline');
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
        text: (element.innerText || element.textContent || '').trim(),
        ariaLabel: element.getAttribute('aria-label'),
        ariaDisabled: element.getAttribute('aria-disabled'),
        href: element.getAttribute('href'),
        accept: element.getAttribute('accept'),
        disabled: Boolean(element.disabled),
        visible: isVisible(element) || (label ? isVisible(label) : false),
        rect: rect(element),
        targetRect: rect(label) || rect(element),
        labelText: label ? label.innerText.trim() : null,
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
    const titleSection = main?.querySelector('section[aria-labelledby="record-title"]') ?? null;
    const controlsSection = main?.querySelector('section[aria-label="Recording controls"]') ?? null;
    const uploadSection = main?.querySelector('section[aria-label="Upload or help"]') ?? null;
    const fileInput = main?.querySelector('input[type="file"]') ?? null;
    const uploadLabel = fileInput?.closest('label') ?? null;

    const buttons = [...(main?.querySelectorAll('button') ?? [])].map(control);
    const mainLinks = [...(main?.querySelectorAll('a') ?? [])].map(control);
    const headerLinks = [...(header?.querySelectorAll('a') ?? [])].map(control);
    const recordButtonElement = controlsSection?.querySelector('button') ?? null;
    const recordButton = control(recordButtonElement);
    const statusElement = controlsSection?.querySelector('[role="status"]') ?? null;
    const indicatorChip = statusElement?.parentElement ?? null;
    const breatheRing =
      recordButtonElement?.parentElement?.querySelector('div[aria-hidden="true"]') ?? null;
    const timerElement = controlsSection?.querySelector('[aria-label^="Recording time"]') ?? null;

    const alertElement = [...(main?.querySelectorAll('[role="alert"]') ?? [])].find(isVisible);
    const statusTexts = [...(main?.querySelectorAll('[role="status"]') ?? [])]
      .filter(isVisible)
      .map((element) => (element.innerText || element.textContent || '').trim())
      .filter(Boolean);

    const contrastCandidates = [
      ...(main?.querySelectorAll('h1, p, strong, span, button, a') ?? []),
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

    const h1 = main?.querySelector('h1') ?? null;
    const bodyStyle = getComputedStyle(document.body);
    const mainStyle = main ? getComputedStyle(main) : null;

    return {
      state: main?.getAttribute('data-record-state') ?? null,
      phase: main?.getAttribute('data-record-phase') ?? null,
      ariaBusy: main?.getAttribute('aria-busy') ?? null,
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
      h1: h1
        ? { text: h1.innerText.trim(), rect: rect(h1), style: styleInfo(h1) }
        : null,
      titleSectionRect: rect(titleSection),
      controlsRect: rect(controlsSection),
      uploadSectionRect: rect(uploadSection),
      indicatorChip: indicatorChip
        ? { rect: rect(indicatorChip), text: indicatorChip.innerText.trim(), style: styleInfo(indicatorChip) }
        : null,
      recordButton,
      timer: timerElement
        ? {
            text: (timerElement.innerText || timerElement.textContent || '').trim(),
            ariaLabel: timerElement.getAttribute('aria-label'),
            rect: rect(timerElement),
            style: styleInfo(timerElement),
          }
        : null,
      breatheRing: breatheRing
        ? { rect: rect(breatheRing), style: styleInfo(breatheRing), visible: isVisible(breatheRing) }
        : null,
      uploadLabel: uploadLabel ? control(uploadLabel) : null,
      uploadInput: control(fileInput),
      buttons,
      mainLinks,
      alert: alertElement
        ? { text: alertElement.innerText.trim(), rect: rect(alertElement), style: styleInfo(alertElement) }
        : null,
      statusTexts,
      fullText: main?.innerText ?? '',
      contrastViolations,
      todoMarkersPresent: /TODO|lorem ipsum|coming soon|placeholder/i.test(
        main?.innerText ?? '',
      ),
    };
  });
}

async function collectReducedMotion(page) {
  return page.evaluate(() => {
    const main = document.querySelector('main');
    const controlsSection = main?.querySelector('section[aria-label="Recording controls"]') ?? null;
    const recordButtonElement = controlsSection?.querySelector('button') ?? null;
    const breatheRing =
      recordButtonElement?.parentElement?.querySelector('div[aria-hidden="true"]') ?? null;
    if (!breatheRing) return null;
    const style = getComputedStyle(breatheRing);
    return {
      animationName: style.animationName,
      animationDuration: style.animationDuration,
      animationIterationCount: style.animationIterationCount,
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
  for (let index = 0; index < 20; index += 1) {
    await page.keyboard.press('Tab');
    await page.waitForTimeout(10);
    const info = await page.evaluate(() => {
      const element = document.activeElement;
      if (!element || element === document.body) return { tag: 'BODY' };
      const outlineTarget = element.matches('input[type="file"]')
        ? element.closest('label') ?? element
        : element;
      const style = getComputedStyle(outlineTarget);
      const box = outlineTarget.getBoundingClientRect();
      const label =
        element.getAttribute('aria-label') ||
        element.getAttribute('aria-labelledby') ||
        (element.matches('input[type="file"]') ? element.closest('label')?.innerText.trim() : null) ||
        element.innerText?.trim().slice(0, 80) ||
        element.getAttribute('value') ||
        element.getAttribute('type') ||
        '';
      return {
        tag: element.tagName,
        type: element.getAttribute('type'),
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
      await seedApprovedFlow(context);
      await installFakeMedia(context);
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

      if (['recording', 'paused', 'over_ten_minutes', 'offline'].includes(state)) {
        await page.clock.install({ time: new Date('2026-12-16T10:00:00Z') });
      }
      const harness = await installRecordMocks(page, apiBaseUrl, state);
      const navigationResponse = await bringToState(page, state);
      // Let the 180 ms token-defined color transitions settle before measuring appearance.
      await page.waitForTimeout(350);
      const metrics = await collectMetrics(page);
      if (screenshotDir) {
        await page.screenshot({
          path: resolve(screenshotDir, `${state}-${target.name}.png`),
          fullPage: true,
        });
      }
      const normalMotion = metrics.breatheRing;
      await page.emulateMedia({ reducedMotion: 'reduce' });
      const reducedMotion = await collectReducedMotion(page);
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
        normalMotion,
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
