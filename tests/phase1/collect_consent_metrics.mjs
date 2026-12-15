// Renders every declared Consent screen state at every declared device class against deterministic
// mocked C-004/C-008-C-010 responses, and prints layout, typography, state, control, contrast, and
// keyboard-focus measurements as JSON for the Phase 1 gate test (FEAT-001, C-004, C-008-C-010,
// NFR-034, NFR-038; screen 02-consent).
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
    'Usage: node collect_consent_metrics.mjs <client-url> <api-base-url> [screenshot-dir]',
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
  'awaiting_patient',
  'awaiting_clinician',
  'approved',
  'declined',
  'error',
  'offline',
];

const consultation = {
  id: 'consult-playwright',
  status: 'consent_pending',
  createdAt: '2026-12-15T10:00:00Z',
  updatedAt: '2026-12-15T10:00:00Z',
  followUpDate: null,
  retentionExpiresAt: '2026-12-29T10:00:00Z',
};
const ACCESS_TOKEN = 'consent-gate-access-token';

function consentRecord(overrides = {}) {
  return {
    id: 'consent-playwright',
    consultationId: consultation.id,
    patientConsented: false,
    clinicianConsented: false,
    patientConsentedAt: null,
    clinicianConsentedAt: null,
    consentMethod: 'screen',
    declinedAt: null,
    revokedAt: null,
    createdAt: '2026-12-15T10:00:00Z',
    ...overrides,
  };
}

function initialConsentFor(state) {
  if (state === 'empty' || state === 'loading' || state === 'error' || state === 'offline') {
    return null;
  }
  if (state === 'awaiting_patient') {
    return consentRecord();
  }
  if (state === 'awaiting_clinician' || state === 'approved') {
    return consentRecord({
      patientConsented: true,
      patientConsentedAt: '2026-12-15T10:00:00Z',
    });
  }
  return consentRecord({
    patientConsented: true,
    patientConsentedAt: '2026-12-15T10:00:00Z',
    declinedAt: '2026-12-15T10:01:00Z',
  });
}

async function installConsentMocks(page, state) {
  const harness = {
    consent: initialConsentFor(state),
    calls: [],
  };
  const apiPattern = new RegExp(`^${apiBaseUrl.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}/consultations/`);
  const corsHeaders = {
    'access-control-allow-origin': '*',
    'access-control-allow-methods': 'GET, POST, OPTIONS',
    'access-control-allow-headers':
      'authorization, content-type, x-correlation-id, x-session-key',
  };

  await page.route(apiPattern, async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: corsHeaders });
      return;
    }

    const body = request.postData() ? JSON.parse(request.postData()) : null;
    harness.calls.push({
      method: request.method(),
      path: url.pathname,
      headers: request.headers(),
      body,
    });

    const fulfillJson = async (status, payload) => {
      await route.fulfill({
        status,
        headers: { ...corsHeaders, 'content-type': 'application/json' },
        body: JSON.stringify(payload),
      });
    };

    if (url.pathname === '/consultations/start' && request.method() === 'POST') {
      if (state === 'loading') {
        await new Promise((resolve) => setTimeout(resolve, 15000));
      }
      await fulfillJson(201, { consultation, accessToken: ACCESS_TOKEN });
      return;
    }

    if (
      url.pathname === `/consultations/${consultation.id}/consent` &&
      request.method() === 'GET'
    ) {
      await fulfillJson(200, { consent: harness.consent });
      return;
    }

    if (
      url.pathname === `/consultations/${consultation.id}/consent/patient` &&
      request.method() === 'POST'
    ) {
      if (state === 'error') {
        await fulfillJson(500, {
          error: {
            code: 'internal_error',
            message: 'Unexpected server error.',
            correlationId: 'corr-gate-500',
            retryable: true,
          },
        });
        return;
      }
      if (state === 'offline') {
        await route.abort('internetdisconnected');
        return;
      }
      harness.consent = consentRecord({
        patientConsented: true,
        patientConsentedAt: '2026-12-15T10:00:00Z',
      });
      await fulfillJson(200, harness.consent);
      return;
    }

    if (
      url.pathname === `/consultations/${consultation.id}/consent/clinician` &&
      request.method() === 'POST'
    ) {
      const input = body;
      harness.consent = input.approved
        ? consentRecord({
            patientConsented: true,
            patientConsentedAt: '2026-12-15T10:00:00Z',
            clinicianConsented: true,
            clinicianConsentedAt: '2026-12-15T10:01:00Z',
            consentMethod: input.method === 'spoken' ? 'mixed' : 'screen',
          })
        : consentRecord({
            patientConsented: true,
            patientConsentedAt: '2026-12-15T10:00:00Z',
            declinedAt: '2026-12-15T10:01:00Z',
          });
      await fulfillJson(200, harness.consent);
      return;
    }

    await fulfillJson(404, {
      error: {
        code: 'not_found',
        message: 'The requested resource was not found.',
        correlationId: 'corr-gate-404',
      },
    });
  });

  return harness;
}

async function installFakeSpeech(context) {
  await context.addInitScript(() => {
    window.__consentSpeech = { spoken: [], cancelled: 0 };
    class FakeUtterance {
      constructor(text) {
        this.text = text;
        this.lang = '';
        this.onend = null;
        this.onerror = null;
      }
    }
    Object.defineProperty(window, 'SpeechSynthesisUtterance', {
      configurable: true,
      value: FakeUtterance,
    });
    Object.defineProperty(window, 'speechSynthesis', {
      configurable: true,
      value: {
        speak(utterance) {
          window.__consentSpeech.spoken.push(utterance.text);
        },
        cancel() {
          window.__consentSpeech.cancelled += 1;
        },
      },
    });
  });
}

async function bringToState(page, state) {
  const navigationResponse = await page.goto(`${clientUrl}/consultations/new/consent`, {
    waitUntil: 'load',
  });
  if (state === 'loading') {
    await page.waitForSelector('main[data-consent-state="loading"]', { timeout: 10000 });
    return navigationResponse;
  }
  if (state === 'empty' || state === 'error' || state === 'offline') {
    await page.waitForSelector('main[data-consent-state="empty"]', { timeout: 10000 });
    if (state === 'error' || state === 'offline') {
      await page.getByRole('checkbox').click();
      await page.waitForSelector(`main[data-consent-state="${state}"]`, { timeout: 10000 });
    }
    return navigationResponse;
  }
  if (state === 'approved') {
    await page.waitForSelector('main[data-consent-state="awaiting_clinician"]', {
      timeout: 10000,
    });
    await page.getByRole('button', { name: 'Clinician approves recording' }).click();
    await page.waitForSelector('main[data-consent-state="approved"]', { timeout: 10000 });
    return navigationResponse;
  }
  await page.waitForSelector(`main[data-consent-state="${state}"]`, { timeout: 10000 });
  return navigationResponse;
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
        ariaPressed: element.getAttribute('aria-pressed'),
        href: element.getAttribute('href'),
        disabled: Boolean(element.disabled),
        checked: 'checked' in element ? Boolean(element.checked) : null,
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
    const titleSection = document.querySelector('section[aria-labelledby="consent-title"]');
    const summaryCard = titleSection?.children[1] ?? null;
    const scriptSection = document.querySelector('section[aria-labelledby="consent-script-title"]');
    const confirmationSection = document.querySelector('section[aria-label="Consent confirmation"]');
    const header = document.querySelector('header');

    const buttons = [...(main?.querySelectorAll('button') ?? [])].map(control);
    const mainLinks = [...(main?.querySelectorAll('a') ?? [])].map(control);
    const headerLinks = [...(header?.querySelectorAll('a') ?? [])].map(control);
    const checkbox = control(main?.querySelector('input[type="checkbox"]'));
    const radios = [...(main?.querySelectorAll('input[type="radio"]') ?? [])].map(control);
    const playButton = buttons.find((button) =>
      button.text.startsWith('Play consent summary') || button.text.startsWith('Pause consent summary'),
    );

    const alertElement = [...(main?.querySelectorAll('[role="alert"]') ?? [])].find(isVisible);
    const statusTexts = [...(main?.querySelectorAll('[role="status"]') ?? [])]
      .filter(isVisible)
      .map((element) => (element.innerText || element.textContent || '').trim())
      .filter(Boolean);

    const contrastCandidates = [
      ...(main?.querySelectorAll(
        'h1, h2, p, li span, li strong, blockquote, legend, label span, button, a',
      ) ?? []),
    ].filter(
      (element) =>
        (element.innerText || element.textContent || '').trim().length > 0 &&
        isVisible(element) &&
        !element.classList.contains('sr-only'),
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
    const summaryHeading = titleSection?.querySelector('h2') ?? null;
    const bodyStyle = getComputedStyle(document.body);
    const mainStyle = main ? getComputedStyle(main) : null;

    return {
      state: main?.getAttribute('data-consent-state') ?? null,
      ariaBusy: main?.getAttribute('aria-busy') ?? null,
      htmlLang: document.documentElement.lang,
      htmlDir: document.documentElement.dir,
      title: document.title,
      bodyBackground: bodyStyle.backgroundColor,
      bodyColor: bodyStyle.color,
      bodyFontFamily: bodyStyle.fontFamily,
      innerWidth: window.innerWidth,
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
      summaryHeading: summaryHeading
        ? {
            text: summaryHeading.innerText.trim(),
            rect: rect(summaryHeading),
            style: styleInfo(summaryHeading),
          }
        : null,
      titleSectionRect: rect(titleSection),
      summaryCardRect: rect(summaryCard),
      scriptRect: rect(scriptSection),
      confirmationRect: rect(confirmationSection),
      summaryText: titleSection?.innerText ?? '',
      scriptText: scriptSection?.innerText ?? '',
      fullText: main?.innerText ?? '',
      buttons,
      mainLinks,
      checkbox,
      radios,
      playButton,
      alert: alertElement
        ? {
            text: alertElement.innerText.trim(),
            failureKind: alertElement.getAttribute('data-failure-kind'),
            rect: rect(alertElement),
            style: styleInfo(alertElement),
          }
        : null,
      statusTexts,
      srOnlyTexts: [...(main?.querySelectorAll('.sr-only') ?? [])].map((element) =>
        (element.textContent || '').trim(),
      ),
      contrastViolations,
      spokenBeforeTap: window.__consentSpeech?.spoken?.length ?? null,
      speechCancelled: window.__consentSpeech?.cancelled ?? null,
      todoMarkersPresent: /TODO|lorem ipsum|coming soon|placeholder/i.test(
        main?.innerText ?? '',
      ),
    };
  });
}

async function collectFocusSequence(page) {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
  });
  const sequence = [];
  for (let index = 0; index < 20; index += 1) {
    await page.keyboard.press('Tab');
    await page.waitForTimeout(10);
    const info = await page.evaluate(() => {
      const element = document.activeElement;
      if (!element || element === document.body) return { tag: 'BODY' };
      const style = getComputedStyle(element);
      const box = element.getBoundingClientRect();
      return {
        tag: element.tagName,
        type: element.getAttribute('type'),
        href: element.getAttribute('href'),
        label:
          element.getAttribute('aria-label') ||
          element.innerText?.trim().slice(0, 80) ||
          element.getAttribute('value') ||
          element.getAttribute('type') ||
          '',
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
      await installFakeSpeech(context);
      const page = await context.newPage();
      const pageErrors = [];
      const failedResponses = [];
      page.on('pageerror', (error) => pageErrors.push(error.message));
      page.on('response', (response) => {
        if (response.status() >= 400) {
          failedResponses.push({
            status: response.status(),
            path: new URL(response.url()).pathname,
          });
        }
      });

      const harness = await installConsentMocks(page, state);
      const navigationResponse = await bringToState(page, state);
      const metrics = await collectMetrics(page);
      if (screenshotDir) {
        await page.screenshot({
          path: resolve(screenshotDir, `${state}-${target.name}.png`),
          fullPage: true,
        });
      }
      let focusSequence = null;
      if (state === 'empty' || state === 'awaiting_clinician') {
        focusSequence = await collectFocusSequence(page);
      }

      results.push({
        target: target.name,
        viewport: { width: target.width, height: target.height, hasTouch: target.hasTouch },
        requestedState: state,
        status: navigationResponse?.status() ?? null,
        pageErrors,
        failedResponses,
        calls: harness.calls.map((call) => ({
          method: call.method,
          path: call.path,
          headers: call.headers,
          body: call.body,
        })),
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
