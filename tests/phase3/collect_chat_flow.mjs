// Drives the shipped production Consent, Record, and Consultation Chat screens against the live
// Phase 3 API, the shipped transcription worker, and the deterministic ASR provider for the
// FEAT-003 journeys and alternate paths. Reports observed states, calls, playback state, and
// failures as JSON for the Phase 3 gate.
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
    'Usage: node collect_chat_flow.mjs <client-url> <api-base-url> <control-url> [screenshot-dir]',
  );
  process.exit(2);
}
if (screenshotDir) {
  mkdirSync(screenshotDir, { recursive: true });
}
const apiOrigin = new URL(apiBaseUrl).origin;
const RECORD_ROUTE = '/consultations/new/record';

function makeWav(durationSeconds, scenario, { sampleRate = 8000, silent = false } = {}) {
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
  if (!silent) {
    for (let index = 0; index < dataBytes / 2; index += 1) {
      const sample = Math.round(
        Math.sin((2 * Math.PI * 440 * index) / sampleRate) * 12000,
      );
      buffer.writeInt16LE(sample, 44 + index * 2);
    }
  }
  const marker = Buffer.from(`::ASR_SCENARIO:${scenario}::AUDIO_PHASE3_MARKER`, 'utf8');
  return Buffer.concat([buffer, marker]);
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

async function apiGet(flow, suffix, method = 'GET') {
  const response = await fetch(`${apiBaseUrl}/consultations/${flow.consultationId}${suffix}`, {
    method,
    headers: authHeaders(flow),
  });
  const body = await response.json().catch(() => null);
  return { status: response.status, body };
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

async function waitForTranscriptViaApi(flow) {
  return pollUntil(
    async () => {
      const response = await apiGet(flow, '/transcript');
      return response.status === 200 ? response : null;
    },
    { description: 'transcript via API' },
  );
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

async function installFakeAudio(context) {
  await context.addInitScript(() => {
    const target = (window.__chatFlow = { audios: [], revokedUrls: [] });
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
    {
      consultationId: flow.consultationId,
      accessToken: flow.token,
      sessionKey: flow.sessionKey,
    },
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
      disabled: Boolean(button.disabled),
      ariaPressed: button.getAttribute('aria-pressed'),
    }));
    const target = window.__chatFlow;
    const audio = target?.audios?.[0]
      ? {
          src: target.audios[0].src,
          currentTime: target.audios[0].currentTime,
          paused: target.audios[0].paused,
          playCalls: target.audios[0].playCalls,
          pauseCalls: target.audios[0].pauseCalls,
        }
      : null;
    const storageEntries = [];
    for (const store of [sessionStorage, localStorage]) {
      for (let index = 0; index < store.length; index += 1) {
        const key = store.key(index);
        storageEntries.push(`${key}:${store.getItem(key)}`);
      }
    }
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
      audio,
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

async function scenarioProcessingTranscriptPlaybackOffline(browser) {
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    deviceScaleFactor: 1,
  });
  await installFakeAudio(context);
  const page = await context.newPage();
  const result = {
    scenario: 'processing_transcript_playback_unclear_offline',
    ...collectCommon(page),
  };
  try {
    await completeConsentToRecord(page);
    await uploadWav(page, 'SLOW_TRANSCRIPT');
    await waitForChatUrl(page);
    await waitForChatState(page, 'processing');
    result.stateHistory.push('processing');
    result.processingSnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-processing.png'),
        fullPage: true,
      });
    }
    await waitForChatState(page, 'transcript', 15000);
    result.stateHistory.push('transcript');
    result.transcriptSnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-transcript.png'),
        fullPage: true,
      });
    }
    const unclearLine = page.getByRole('button', {
      name: /should I take the other one at night/,
    });
    await unclearLine.click();
    await page.waitForFunction(
      () =>
        document.querySelector('section[data-audio-status]')?.getAttribute('data-audio-status') ===
        'playing',
      null,
      { timeout: 5000 },
    );
    result.unclearSnapshot = await chatSnapshot(page);
    await page.getByRole('button', { name: 'Pause audio' }).click();
    await waitForChatState(page, 'transcript');
    result.pausedSnapshot = await chatSnapshot(page);
    await page.getByRole('button', { name: 'Play audio' }).click();
    await page.waitForFunction(
      () =>
        document.querySelector('section[data-audio-status]')?.getAttribute('data-audio-status') ===
        'playing',
      null,
      { timeout: 5000 },
    );
    await page.getByRole('button', { name: 'Replay from 00:03' }).click();
    await waitForChatState(page, 'transcript');
    await setBrowserOnline(page, false);
    await waitForChatState(page, 'offline');
    result.stateHistory.push('offline');
    result.offlineSnapshot = await chatSnapshot(page);
    await setBrowserOnline(page, true);
    await waitForChatState(page, 'transcript', 12000);
    result.stateHistory.push('transcript-reloaded');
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

async function scenarioNoUsableSpeechRetake(browser) {
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    deviceScaleFactor: 1,
  });
  await installFakeAudio(context);
  const page = await context.newPage();
  const result = {
    scenario: 'no_usable_speech_retake_replacement',
    ...collectCommon(page),
  };
  try {
    await completeConsentToRecord(page);
    await uploadWav(page, 'NO_SPEECH');
    await waitForChatUrl(page);
    await waitForChatState(page, 'no_usable_speech', 15000);
    result.stateHistory.push('no_usable_speech');
    result.noSpeechSnapshot = await chatSnapshot(page);
    const before = await storedFlow(page);
    result.flowBeforeRetake = before.flow;
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-no-usable-speech.png'),
        fullPage: true,
      });
    }
    await page.getByRole('link', { name: 'Upload another file' }).click();
    await page.waitForURL(`**${RECORD_ROUTE}`, { timeout: 10000 });
    await page.waitForSelector('main[data-record-state="empty"]', { timeout: 10000 });
    await uploadWav(page, 'TRANSCRIPT');
    await waitForChatUrl(page);
    await waitForChatState(page, 'transcript', 15000);
    result.stateHistory.push('transcript-after-replacement');
    result.replacementSnapshot = await chatSnapshot(page);
    await finishScenario(page, result);
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

async function scenarioProviderFailureRetry(browser) {
  const flow = await apiStart(randomSessionKey('retry'));
  await apiConsent(flow);
  const upload = await apiUpload(flow, 'FAIL_THEN_SUCCESS');
  let failedRead = null;
  await pollUntil(
    async () => {
      const response = await apiGet(flow, '/transcript');
      if (response.status === 409) {
        failedRead = response;
        if (response.body?.error?.retryable === true) return true;
      }
      return false;
    },
    { description: 'provider failure 409 retryable true' },
  );
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    deviceScaleFactor: 1,
  });
  await installFakeAudio(context);
  await seedFlow(context, flow);
  const page = await context.newPage();
  const result = {
    scenario: 'provider_failure_retry',
    uploadStatus: upload.status,
    failedRead,
    ...collectCommon(page),
  };
  try {
    await page.goto(`${clientUrl}/consultations/${flow.consultationId}`, { waitUntil: 'load' });
    await waitForChatState(page, 'transcript_unavailable', 12000);
    result.stateHistory.push('transcript_unavailable');
    result.unavailableSnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-transcript-unavailable.png'),
        fullPage: true,
      });
    }
    await page.getByRole('button', { name: 'Retry transcription' }).click();
    await page.waitForFunction(
      () => {
        const state = document.querySelector('main')?.getAttribute('data-chat-state');
        return state === 'processing' || state === 'transcript';
      },
      null,
      { timeout: 5000 },
    );
    const immediateState = await page.locator('main').getAttribute('data-chat-state');
    result.stateHistory.push(immediateState);
    await waitForChatState(page, 'transcript', 12000);
    result.stateHistory.push('transcript');
    result.transcriptSnapshot = await chatSnapshot(page);
    await finishScenario(page, result);
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

async function scenarioAudioExpired(browser) {
  const flow = await apiStart(randomSessionKey('audio-expired'));
  await apiConsent(flow);
  const upload = await apiUpload(flow, 'TRANSCRIPT');
  await waitForTranscriptViaApi(flow);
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
    scenario: 'audio_expired',
    uploadStatus: upload.status,
    controlResult,
    ...collectCommon(page),
  };
  try {
    await page.goto(`${clientUrl}/consultations/${flow.consultationId}`, { waitUntil: 'load' });
    await waitForChatState(page, 'transcript', 12000);
    result.stateHistory.push('transcript');
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-audio-before-click.png'),
        fullPage: true,
      });
    }
    await page.getByRole('button', { name: /Take one tablet after breakfast/ }).click();
    await page.waitForFunction(
      () =>
        document.querySelector('section[data-audio-status]')?.getAttribute('data-audio-status') ===
        'expired',
      null,
      { timeout: 5000 },
    );
    result.stateHistory.push('audio_expired');
    result.expiredSnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-audio-expired.png'),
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

async function scenarioOfflineTranscript(browser) {
  const flow = await apiStart(randomSessionKey('offline'));
  await apiConsent(flow);
  const upload = await apiUpload(flow, 'TRANSCRIPT');
  await waitForTranscriptViaApi(flow);
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    deviceScaleFactor: 1,
  });
  await installFakeAudio(context);
  await seedFlow(context, flow);
  const page = await context.newPage();
  const result = { scenario: 'offline_transcript', uploadStatus: upload.status, ...collectCommon(page) };
  try {
    await page.goto(`${clientUrl}/consultations/${flow.consultationId}`, { waitUntil: 'load' });
    await waitForChatState(page, 'transcript', 12000);
    result.stateHistory.push('transcript');
    result.onlineSnapshot = await chatSnapshot(page);
    await setBrowserOnline(page, false);
    await waitForChatState(page, 'offline', 5000);
    result.stateHistory.push('offline');
    result.offlineSnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-offline.png'),
        fullPage: true,
      });
    }
    await setBrowserOnline(page, true);
    await waitForChatState(page, 'transcript', 12000);
    result.stateHistory.push('transcript-reloaded');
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

async function scenarioExpiredLink(browser) {
  const flow = await apiStart(randomSessionKey('expired'));
  await apiConsent(flow);
  await apiUpload(flow, 'TRANSCRIPT');
  await waitForTranscriptViaApi(flow);
  const controlResult = await control('/control/expire-link', flow.consultationId);
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    deviceScaleFactor: 1,
  });
  await installFakeAudio(context);
  await seedFlow(context, flow);
  const page = await context.newPage();
  const result = { scenario: 'expired_link', controlResult, ...collectCommon(page) };
  try {
    await page.goto(`${clientUrl}/consultations/${flow.consultationId}`, { waitUntil: 'load' });
    await waitForChatState(page, 'expired', 12000);
    result.stateHistory.push('expired');
    result.expiredSnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, 'flow-expired.png'),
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

async function scenarioWithdrawnConsultation(browser) {
  const flow = await apiStart(randomSessionKey('withdrawn'));
  await apiConsent(flow);
  await apiUpload(flow, 'TRANSCRIPT');
  await waitForTranscriptViaApi(flow);
  const revoked = await apiGet(flow, '/consent/revoke', 'POST');
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    deviceScaleFactor: 1,
  });
  await installFakeAudio(context);
  await seedFlow(context, flow);
  const page = await context.newPage();
  const result = {
    scenario: 'withdrawn_consultation',
    revokedStatus: revoked.status,
    ...collectCommon(page),
  };
  try {
    await page.goto(`${clientUrl}/consultations/${flow.consultationId}`, { waitUntil: 'load' });
    await waitForChatState(page, 'expired', 12000);
    result.stateHistory.push('expired');
    result.expiredSnapshot = await chatSnapshot(page);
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
  scenarios.push(await scenarioProcessingTranscriptPlaybackOffline(browser));
  scenarios.push(await scenarioNoUsableSpeechRetake(browser));
  scenarios.push(await scenarioProviderFailureRetry(browser));
  scenarios.push(await scenarioAudioExpired(browser));
  scenarios.push(await scenarioOfflineTranscript(browser));
  scenarios.push(await scenarioExpiredLink(browser));
  scenarios.push(await scenarioWithdrawnConsultation(browser));
} finally {
  await browser.close();
}

process.stdout.write(`${JSON.stringify({ scenarios })}\n`);
