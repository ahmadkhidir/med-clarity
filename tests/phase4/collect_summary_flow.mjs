// Drives the shipped production Consent, Record, and Consultation Chat screens against the live
// Phase 4 API, transcription and visit-extraction workers, deterministic ASR and language-model
// providers, and the retention/expiry control server for the FEAT-004 journeys and alternate
// paths. Reports observed states, snapshots, requests, storage hygiene, and failures as JSON.
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(here, '..', '..');
const clientRequire = createRequire(resolve(repoRoot, 'client', 'package.json'));
const { chromium } = clientRequire('@playwright/test');

const [clientUrl, apiBaseUrl, controlUrl, screenshotDir] = process.argv.slice(2);
if (!clientUrl || !apiBaseUrl || !controlUrl) {
  console.error(
    'Usage: node collect_summary_flow.mjs <client-url> <api-base-url> <control-url> [screenshot-dir]',
  );
  process.exit(2);
}
if (screenshotDir) {
  mkdirSync(screenshotDir, { recursive: true });
}
const apiOrigin = new URL(apiBaseUrl).origin;
const RECORD_ROUTE = '/consultations/new/record';

function makeWav(durationSeconds, scenario, { sampleRate = 8000 } = {}) {
  const channels = 1;
  const sampleWidth = 2;
  const byteRate = sampleRate * channels * sampleWidth;
  const dataBytes = Math.floor(durationSeconds * byteRate);
  const buffer = Buffer.alloc(44 + dataBytes);
  buffer.write('RIFF', 0);
  buffer.writeUInt32LE(36 + dataBytes, 4);
  buffer.write('WAVE', 8);
  buffer.write('fmt ', 12);
  buffer.writeUInt32LE(16, 16);
  buffer.writeUInt16LE(1, 20);
  buffer.writeUInt16LE(channels, 22);
  buffer.writeUInt32LE(sampleRate, 24);
  buffer.writeUInt32LE(byteRate, 28);
  buffer.writeUInt16LE(channels * sampleWidth, 32);
  buffer.writeUInt16LE(sampleWidth * 8, 34);
  buffer.write('data', 36);
  buffer.writeUInt32LE(dataBytes, 40);
  for (let index = 0; index < dataBytes / 2; index += 1) {
    const sample = Math.round(
      Math.sin((2 * Math.PI * 440 * index) / sampleRate) * 12000,
    );
    buffer.writeInt16LE(sample, 44 + index * 2);
  }
  return Buffer.concat([
    buffer,
    Buffer.from(`::ASR_SCENARIO:${scenario}::PHASE4_FLOW_AUDIO_MARKER`, 'utf8'),
  ]);
}

function randomSessionKey(label) {
  return `flow-${label}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

function authHeaders({ token, sessionKey }) {
  const headers = { 'X-Session-Key': sessionKey };
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

async function apiStart(sessionKey) {
  const response = await fetch(`${apiBaseUrl}/consultations/start`, {
    method: 'POST',
    headers: { 'X-Session-Key': sessionKey },
  });
  const body = await response.json();
  if (response.status !== 201) {
    throw new Error(`start consultation failed: ${response.status} ${JSON.stringify(body)}`);
  }
  return { consultationId: body.consultation.id, token: body.accessToken, sessionKey };
}

async function apiConsent(flow) {
  const patient = await fetch(
    `${apiBaseUrl}/consultations/${flow.consultationId}/consent/patient`,
    { method: 'POST', headers: authHeaders(flow) },
  );
  if (patient.status !== 200) {
    throw new Error(`patient consent failed: ${patient.status} ${await patient.text()}`);
  }
  const clinician = await fetch(
    `${apiBaseUrl}/consultations/${flow.consultationId}/consent/clinician`,
    {
      method: 'POST',
      headers: { ...authHeaders(flow), 'Content-Type': 'application/json' },
      body: JSON.stringify({ approved: true, method: 'screen' }),
    },
  );
  if (clinician.status !== 200) {
    throw new Error(`clinician consent failed: ${clinician.status} ${await clinician.text()}`);
  }
}

async function apiUpload(flow, scenario, durationSeconds = 8) {
  const form = new FormData();
  const wav = makeWav(durationSeconds, scenario);
  form.append('file', new Blob([wav], { type: 'audio/wav' }), 'visit.wav');
  form.append('durationSeconds', String(durationSeconds));
  form.append('mimeType', 'audio/wav');
  const response = await fetch(`${apiBaseUrl}/consultations/${flow.consultationId}/recording`, {
    method: 'POST',
    headers: authHeaders(flow),
    body: form,
  });
  const body = await response.json().catch(() => null);
  return { status: response.status, body };
}

async function apiPost(flow, suffix, payload = null) {
  const headers = authHeaders(flow);
  if (payload !== null) headers['Content-Type'] = 'application/json';
  const response = await fetch(`${apiBaseUrl}/consultations/${flow.consultationId}${suffix}`, {
    method: 'POST',
    headers,
    body: payload === null ? undefined : JSON.stringify(payload),
  });
  const body = await response.json().catch(() => null);
  return { status: response.status, body };
}

async function apiGet(flow, suffix) {
  const response = await fetch(`${apiBaseUrl}/consultations/${flow.consultationId}${suffix}`, {
    method: 'GET',
    headers: authHeaders(flow),
  });
  const body = await response.json().catch(() => null);
  return { status: response.status, body };
}

async function apiCreateReadyFlow(scenario) {
  const flow = await apiStart(randomSessionKey(scenario.toLowerCase()));
  await apiConsent(flow);
  const upload = await apiUpload(flow, scenario);
  if (upload.status !== 201) {
    throw new Error(`upload failed: ${upload.status} ${JSON.stringify(upload.body)}`);
  }
  await pollUntil(
    async () => {
      const response = await apiGet(flow, '/summary');
      return response.status === 200 && response.body?.summary?.status === 'ready'
        ? response
        : null;
    },
    { timeout: 25000, description: `ready summary for ${scenario}` },
  );
  return flow;
}

async function control(path, consultationId) {
  const response = await fetch(`${controlUrl}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ consultationId }),
  });
  if (!response.ok) {
    throw new Error(`control ${path} failed: ${response.status} ${await response.text()}`);
  }
  return response.json();
}

async function pollUntil(check, { timeout = 20000, interval = 150, description = 'condition' } = {}) {
  const deadline = Date.now() + timeout;
  let last = null;
  while (Date.now() < deadline) {
    last = await check();
    if (last) return last;
    await new Promise((resolveTimeout) => setTimeout(resolveTimeout, interval));
  }
  throw new Error(`Timed out waiting for ${description}; last=${JSON.stringify(last)}`);
}

async function installFakeAudio(context) {
  await context.addInitScript(() => {
    const target = (window.__phase4Flow = { audios: [], revokedUrls: [] });
    const originalRevoke = URL.revokeObjectURL.bind(URL);
    URL.revokeObjectURL = (url) => {
      target.revokedUrls.push(url);
      originalRevoke(url);
    };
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
      emit(type) {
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
    Object.defineProperty(window, 'Audio', { configurable: true, value: FakeAudio });
  });
}

async function seedFlow(context, flow) {
  await context.addInitScript(
    ({ consultationId, accessToken, sessionKey }) => {
      sessionStorage.setItem(
        'medclarity.consultationFlow',
        JSON.stringify({ consultationId, accessToken }),
      );
      localStorage.setItem('medclarity.sessionKey', sessionKey);
    },
    { consultationId: flow.consultationId, accessToken: flow.token, sessionKey: flow.sessionKey },
  );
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

async function uploadWav(page, scenario) {
  await page.locator('input[type="file"]').setInputFiles({
    name: 'visit.wav',
    mimeType: 'audio/wav',
    buffer: makeWav(8, scenario),
  });
}

async function waitForChatState(page, expected, timeout = 12000) {
  await page.waitForSelector(`main[data-chat-state="${expected}"]`, { timeout });
}

async function waitForChatUrl(page, timeout = 10000) {
  await page.waitForURL(
    (url) => {
      const path = new URL(url).pathname;
      return path.startsWith('/consultations/') && path !== '/consultations/new/record';
    },
    { timeout },
  );
}

async function completeConsentToRecord(page) {
  await page.goto(`${clientUrl}/consultations/new/consent`, { waitUntil: 'load' });
  await page.waitForSelector('main[data-consent-state="empty"]', { timeout: 10000 });
  await page.getByRole('checkbox').click();
  await page.waitForSelector('main[data-consent-state="awaiting_clinician"]', {
    timeout: 10000,
  });
  await page.getByRole('button', { name: 'Clinician approves recording' }).click();
  await page.waitForSelector('main[data-consent-state="approved"]', { timeout: 10000 });
  await page.waitForURL(`**${RECORD_ROUTE}`, { timeout: 10000 });
  await page.waitForSelector('main[data-record-state="empty"]', { timeout: 10000 });
}

function storedFlow(page) {
  return page.evaluate(() => {
    const raw = sessionStorage.getItem('medclarity.consultationFlow');
    return {
      flow: raw ? JSON.parse(raw) : null,
      sessionKey: localStorage.getItem('medclarity.sessionKey'),
    };
  });
}

function collectCommon(page) {
  const result = {
    pageErrors: [],
    consoleErrors: [],
    failedRequests: [],
    failedResponses: [],
    requests: [],
    stateHistory: [],
    finalPath: null,
    finalState: null,
    flow: null,
    sessionKey: null,
  };
  page.on('pageerror', (error) => result.pageErrors.push(error.message));
  page.on('console', (message) => {
    if (message.type() === 'error') result.consoleErrors.push(message.text());
  });
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (url.origin === apiOrigin && request.method() !== 'OPTIONS') {
      result.requests.push({
        method: request.method(),
        path: url.pathname,
        headers: request.headers(),
      });
    }
  });
  page.on('requestfailed', (request) => {
    result.failedRequests.push({
      method: request.method(),
      url: request.url(),
      failure: request.failure()?.errorText ?? null,
    });
  });
  page.on('response', (response) => {
    const url = new URL(response.url());
    if (response.status() >= 400) {
      result.failedResponses.push({
        origin: url.origin,
        status: response.status(),
        path: url.pathname,
      });
    }
  });
  return result;
}

async function chatSnapshot(page) {
  return page.evaluate(() => {
    const main = document.querySelector('main');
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
    const lines = [...(main?.querySelectorAll('ol[aria-label="Transcript lines"] > li') ?? [])].map(
      (item) => item.innerText.trim(),
    );
    const alerts = [...(main?.querySelectorAll('[role="alert"]') ?? [])]
      .filter((element) => element.getBoundingClientRect().width > 0)
      .map((element) => element.innerText.trim());
    const links = [...(main?.querySelectorAll('a') ?? [])].map((link) => ({
      text: link.innerText.trim(),
      href: link.getAttribute('href'),
    }));
    const buttons = [...(main?.querySelectorAll('button') ?? [])].map((button) => ({
      text: button.innerText.trim(),
      ariaLabel: button.getAttribute('aria-label'),
      role: button.getAttribute('role'),
      selected: button.getAttribute('aria-selected'),
      disabled: Boolean(button.disabled),
      rect: rect(button),
    }));
    const steps = [...(main?.querySelectorAll('ol[aria-label="Processing steps"] > li') ?? [])].map(
      (element) => ({
        text: element.innerText.trim(),
        ariaCurrent: element.getAttribute('aria-current'),
      }),
    );
    const summaryRoot = main?.querySelector('[data-summary]') ?? null;
    const summarySections = summaryRoot
      ? [...summaryRoot.querySelectorAll('[data-summary-section]')].map((section) => {
          const items = [...section.querySelectorAll('[data-summary-item]')].map((item) => ({
            id: item.getAttribute('data-summary-item'),
            text: item.innerText.trim(),
            flags: [...item.querySelectorAll('[data-summary-flag]')].map((flag) => ({
              flag: flag.getAttribute('data-summary-flag'),
              text: flag.innerText.trim(),
            })),
            sources: [...item.querySelectorAll('button')].map((button) => button.innerText.trim()),
          }));
          return {
            id: section.getAttribute('data-summary-section'),
            heading: section.querySelector('h3')?.innerText.trim() ?? '',
            items,
            emptyText:
              items.length === 0 ? section.querySelector('p')?.innerText.trim() ?? '' : '',
          };
        })
      : [];
    const dialogs = [...document.querySelectorAll('[role="dialog"]')].map((dialog) => ({
      text: dialog.innerText.trim(),
      rect: rect(dialog),
    }));
    const tabs = [...(main?.querySelectorAll('[role="tab"]') ?? [])].map((tab) => ({
      text: tab.innerText.trim(),
      selected: tab.getAttribute('aria-selected'),
    }));
    const storageEntries = [];
    for (const store of [sessionStorage, localStorage]) {
      for (let index = 0; index < store.length; index += 1) {
        const key = store.key(index);
        storageEntries.push(`${key}:${store.getItem(key)}`);
      }
    }
    const target = window.__phase4Flow;
    return {
      text: main?.innerText ?? '',
      storage: storageEntries.join('\n'),
      state: main?.getAttribute('data-chat-state') ?? null,
      audioStatus:
        main?.querySelector('section[data-audio-status]')?.getAttribute('data-audio-status') ??
        null,
      lines,
      alerts,
      links,
      buttons,
      steps,
      tabs,
      dialogs,
      summaryKind: summaryRoot?.getAttribute('data-summary') ?? null,
      summarySections,
      textboxCount: main
        ? main.querySelectorAll('input:not([type="file"]), textarea, [role="textbox"]').length
        : 0,
      overflow: document.documentElement.scrollWidth > window.innerWidth,
      audio: target?.audios?.[0]
        ? {
            src: target.audios[0].src,
            currentTime: target.audios[0].currentTime,
            paused: target.audios[0].paused,
            playCalls: target.audios[0].playCalls,
            pauseCalls: target.audios[0].pauseCalls,
          }
        : null,
    };
  });
}

async function finishScenario(page, result) {
  result.finalPath = new URL(page.url()).pathname;
  const snapshot = await chatSnapshot(page);
  result.finalState = snapshot.state;
  result.snapshot = snapshot;
  const stored = await storedFlow(page);
  result.flow = stored.flow;
  result.sessionKey = stored.sessionKey;
  if (screenshotDir) {
    await page.screenshot({
      path: resolve(screenshotDir, `${result.scenario}-final.png`),
      fullPage: true,
    });
  }
}

async function scenarioFullJourneyRichSummaryOffline(browser) {
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    deviceScaleFactor: 1,
  });
  await installFakeAudio(context);
  const page = await context.newPage();
  const result = {
    scenario: 'full_journey_rich_summary_offline',
    ...collectCommon(page),
  };
  try {
    await completeConsentToRecord(page);
    await uploadWav(page, 'SLOW_RICH_SUMMARY');
    await waitForChatUrl(page);
    await waitForChatState(page, 'processing', 12000);
    result.stateHistory.push('processing');
    result.processingSnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-processing.png'),
        fullPage: true,
      });
    }
    await waitForChatState(page, 'extraction_pending', 15000);
    result.stateHistory.push('extraction_pending');
    result.pendingSnapshot = await chatSnapshot(page);
    await page.getByRole('tab', { name: 'Transcript' }).click();
    await waitForChatState(page, 'transcript', 6000);
    result.pendingTranscriptSnapshot = await chatSnapshot(page);
    await page.getByRole('tab', { name: 'Explanation' }).click();
    await waitForChatState(page, 'extraction_pending', 6000);
    await waitForChatState(page, 'visit_summary', 15000);
    result.stateHistory.push('visit_summary');
    result.summarySnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-visit-summary.png'),
        fullPage: true,
      });
    }
    const sourceButton = page
      .locator('[data-summary-section="condition"] [data-summary-item] button')
      .first();
    await sourceButton.click();
    await page.waitForSelector('#summary-evidence', { timeout: 5000 });
    await page.waitForTimeout(250);
    result.evidenceSnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-summary-evidence.png'),
        fullPage: true,
      });
    }
    await page.keyboard.press('Escape');
    await page.waitForFunction(
      () => !document.querySelector('#summary-evidence'),
      null,
      { timeout: 5000 },
    );

    await setBrowserOnline(page, false);
    await waitForChatState(page, 'offline', 6000);
    result.stateHistory.push('offline');
    result.offlineSnapshot = await chatSnapshot(page);
    await setBrowserOnline(page, true);
    await waitForChatState(page, 'visit_summary', 12000);
    result.stateHistory.push('visit_summary-reloaded');
    result.reloadedSnapshot = await chatSnapshot(page);
    await finishScenario(page, result);
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

async function scenarioDoseSimilar(browser) {
  const flow = await apiCreateReadyFlow('DOSE_SIMILAR');
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    deviceScaleFactor: 1,
  });
  await installFakeAudio(context);
  await seedFlow(context, flow);
  const page = await context.newPage();
  const result = {
    scenario: 'dose_similar_unverified',
    flow,
    ...collectCommon(page),
  };
  try {
    await page.goto(`${clientUrl}/consultations/${flow.consultationId}`, { waitUntil: 'load' });
    await waitForChatState(page, 'visit_summary', 15000);
    result.stateHistory.push('visit_summary');
    result.summarySnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-dose-similar.png'),
        fullPage: true,
      });
    }
    await finishScenario(page, result);
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

async function scenarioNoClinician(browser) {
  const flow = await apiCreateReadyFlow('NO_CLINICIAN');
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    deviceScaleFactor: 1,
  });
  await installFakeAudio(context);
  await seedFlow(context, flow);
  const page = await context.newPage();
  const result = {
    scenario: 'no_clinician_instructions',
    flow,
    ...collectCommon(page),
  };
  try {
    await page.goto(`${clientUrl}/consultations/${flow.consultationId}`, { waitUntil: 'load' });
    await waitForChatState(page, 'no_instructions', 15000);
    result.stateHistory.push('no_instructions');
    result.noticeSnapshot = await chatSnapshot(page);
    await page.getByRole('tab', { name: 'Transcript' }).click();
    await waitForChatState(page, 'transcript', 6000);
    result.transcriptSnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-no-clinician-instructions.png'),
        fullPage: true,
      });
    }
    await finishScenario(page, result);
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

async function scenarioExtractionFailureRetry(browser) {
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    deviceScaleFactor: 1,
  });
  await installFakeAudio(context);
  const page = await context.newPage();
  const result = {
    scenario: 'extraction_failure_retry_success',
    ...collectCommon(page),
  };
  try {
    await completeConsentToRecord(page);
    await uploadWav(page, 'EXTRACT_FAIL_THEN_SUCCESS');
    await waitForChatUrl(page);
    await waitForChatState(page, 'extraction_failed', 15000);
    result.stateHistory.push('extraction_failed');
    result.failedSnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-extraction-failed.png'),
        fullPage: true,
      });
    }
    await page.getByRole('tab', { name: 'Transcript' }).click();
    await waitForChatState(page, 'transcript', 6000);
    result.failedTranscriptSnapshot = await chatSnapshot(page);
    await page.getByRole('tab', { name: 'Explanation' }).click();
    await waitForChatState(page, 'extraction_failed', 6000);
    await page.getByRole('button', { name: 'Retry summary' }).click();
    await waitForChatState(page, 'extraction_pending', 6000);
    result.stateHistory.push('extraction_pending');
    await waitForChatState(page, 'visit_summary', 15000);
    result.stateHistory.push('visit_summary');
    result.retriedSnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-extraction-retried.png'),
        fullPage: true,
      });
    }
    await finishScenario(page, result);
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

async function scenarioAudioExpiredSummaryEvidence(browser) {
  const flow = await apiCreateReadyFlow('RICH_SUMMARY');
  const controlResult = await control('/control/expire-audio', flow.consultationId);
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    deviceScaleFactor: 1,
  });
  await installFakeAudio(context);
  await seedFlow(context, flow);
  const page = await context.newPage();
  const result = {
    scenario: 'audio_expired_summary_evidence',
    flow,
    controlResult,
    ...collectCommon(page),
  };
  try {
    await page.goto(`${clientUrl}/consultations/${flow.consultationId}`, { waitUntil: 'load' });
    await waitForChatState(page, 'visit_summary', 15000);
    result.stateHistory.push('visit_summary');
    await page
      .locator('[data-summary-section="condition"] [data-summary-item] button')
      .first()
      .click();
    await page.waitForSelector('#summary-evidence', { timeout: 5000 });
    await page.waitForFunction(
      () => document.querySelector('#summary-evidence')?.innerText.includes('Audio expired'),
      null,
      { timeout: 5000 },
    );
    result.evidenceSnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-audio-expired-evidence.png'),
        fullPage: true,
      });
    }
    await finishScenario(page, result);
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

async function scenarioExpiredLink(browser) {
  const flow = await apiCreateReadyFlow('RICH_SUMMARY');
  const controlResult = await control('/control/expire-link', flow.consultationId);
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    deviceScaleFactor: 1,
  });
  await installFakeAudio(context);
  await seedFlow(context, flow);
  const page = await context.newPage();
  const result = {
    scenario: 'expired_link_after_summary',
    flow,
    controlResult,
    ...collectCommon(page),
  };
  try {
    await page.goto(`${clientUrl}/consultations/${flow.consultationId}`, { waitUntil: 'load' });
    await waitForChatState(page, 'expired', 12000);
    result.stateHistory.push('expired');
    await finishScenario(page, result);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-expired-link.png'),
        fullPage: true,
      });
    }
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

async function scenarioWithdrawnConsultation(browser) {
  const flow = await apiCreateReadyFlow('RICH_SUMMARY');
  const revoked = await apiPost(flow, '/consent/revoke');
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    deviceScaleFactor: 1,
  });
  await installFakeAudio(context);
  await seedFlow(context, flow);
  const page = await context.newPage();
  const result = {
    scenario: 'withdrawn_consultation_summary_gone',
    flow,
    revokedStatus: revoked.status,
    ...collectCommon(page),
  };
  try {
    await page.goto(`${clientUrl}/consultations/${flow.consultationId}`, { waitUntil: 'load' });
    await waitForChatState(page, 'expired', 12000);
    result.stateHistory.push('expired');
    await finishScenario(page, result);
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

const browser = await chromium.launch();
const scenarios = [];
try {
  scenarios.push(await scenarioFullJourneyRichSummaryOffline(browser));
  scenarios.push(await scenarioDoseSimilar(browser));
  scenarios.push(await scenarioNoClinician(browser));
  scenarios.push(await scenarioExtractionFailureRetry(browser));
  scenarios.push(await scenarioAudioExpiredSummaryEvidence(browser));
  scenarios.push(await scenarioExpiredLink(browser));
  scenarios.push(await scenarioWithdrawnConsultation(browser));
} finally {
  await browser.close();
}
process.stdout.write(`${JSON.stringify({ scenarios })}\n`);
