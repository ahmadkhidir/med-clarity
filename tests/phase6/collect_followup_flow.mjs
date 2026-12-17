// Drives the shipped Consultation Chat follow-up conversation against the live Phase 6 API,
// transcription/extraction/explanation workers, deterministic ASR and language-model providers,
// and the retention/expiry control server for FEAT-006/FEAT-009 journeys and alternate paths.
// Reports observed states, snapshots, requests, storage hygiene, and failures as JSON.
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
    'Usage: node collect_followup_flow.mjs <client-url> <api-base-url> <control-url> [screenshot-dir]',
  );
  process.exit(2);
}
if (screenshotDir) mkdirSync(screenshotDir, { recursive: true });
const apiOrigin = new URL(apiBaseUrl).origin;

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
    Buffer.from(`::ASR_SCENARIO:${scenario}::PHASE6_FLOW_AUDIO_MARKER`, 'utf8'),
  ]);
}

function randomSessionKey(label) {
  return `flow6-${label}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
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
  const patient = await fetch(`${apiBaseUrl}/consultations/${flow.consultationId}/consent/patient`, {
    method: 'POST',
    headers: authHeaders(flow),
  });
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
  form.append('file', new Blob([makeWav(durationSeconds, scenario)], { type: 'audio/wav' }), 'visit.wav');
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

async function apiGet(flow, suffix, headersOverride = null) {
  const response = await fetch(`${apiBaseUrl}/consultations/${flow.consultationId}${suffix}`, {
    method: 'GET',
    headers: headersOverride ?? authHeaders(flow),
  });
  const body = await response.json().catch(() => null);
  return { status: response.status, body };
}

async function apiAsk(flow, text, token, language = 'en-NG') {
  const response = await fetch(`${apiBaseUrl}/consultations/${flow.consultationId}/messages`, {
    method: 'POST',
    headers: {
      ...authHeaders(flow),
      'Content-Type': 'application/json',
      'X-Request-Token': token,
    },
    body: JSON.stringify({ text, language }),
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
      return response.status === 200 && response.body?.summary?.status === 'ready' ? response : null;
    },
    { timeout: 30000, description: `ready summary for ${scenario}` },
  );
  return flow;
}

async function apiCreateReadyExplanationFlow(scenario) {
  const flow = await apiStart(randomSessionKey(scenario.toLowerCase()));
  await apiConsent(flow);
  const upload = await apiUpload(flow, scenario);
  if (upload.status !== 201) {
    throw new Error(`upload failed: ${upload.status} ${JSON.stringify(upload.body)}`);
  }
  await pollUntil(
    async () => {
      const response = await apiGet(flow, '/explanation');
      return response.status === 200 && response.body?.explanation?.status === 'ready' ? response : null;
    },
    { timeout: 30000, description: `ready explanation for ${scenario}` },
  );
  return flow;
}

async function control(pathname, consultationId) {
  const response = await fetch(`${controlUrl}${pathname}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ consultationId }),
  });
  if (!response.ok) {
    throw new Error(`control ${pathname} failed: ${response.status} ${await response.text()}`);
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
    const target = (window.__phase6Flow = { audios: [] });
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

async function waitForChatState(page, expected, timeout = 15000) {
  await page.waitForSelector(`main[data-chat-state="${expected}"]`, { timeout });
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
    const isVisible = (element) => {
      if (!element) return false;
      const style = getComputedStyle(element);
      const box = element.getBoundingClientRect();
      return style.display !== 'none' && style.visibility !== 'hidden' && box.width > 0 && box.height > 0;
    };
    const composer = document.querySelector('[data-follow-up-composer="true"]');
    const input = document.getElementById('follow-up-input');
    const followUpRoot = main?.querySelector('[data-follow-up-state]') ?? null;
    const messages = [...(main?.querySelectorAll('[data-message-id]') ?? [])].map((node) => ({
      id: node.getAttribute('data-message-id'),
      role: node.getAttribute('data-message-role'),
      kind: node.getAttribute('data-message-kind'),
      classification: node.getAttribute('data-message-classification'),
      text: node.innerText.trim(),
      citations: [...node.querySelectorAll('[data-message-citation]')].map((button) => ({
        id: button.getAttribute('data-message-citation'),
        kind: button.getAttribute('data-citation-kind'),
        text: button.innerText.trim(),
        ariaExpanded: button.getAttribute('aria-expanded'),
        rect: rect(button),
      })),
    }));
    const pendingNodes = [...(main?.querySelectorAll('[data-pending-question="true"]') ?? [])].map(
      (node) => ({
        status: node.getAttribute('data-pending-status'),
        text: node.innerText.trim(),
      }),
    );
    const buttons = [...document.querySelectorAll('button')].map((button) => ({
      text: button.innerText.trim(),
      ariaLabel: button.getAttribute('aria-label'),
      role: button.getAttribute('role'),
      disabled: Boolean(button.disabled),
      visible: isVisible(button),
      rect: rect(button),
    }));
    const links = [...document.querySelectorAll('a')].map((link) => ({
      text: link.innerText.trim(),
      href: link.getAttribute('href'),
      visible: isVisible(link),
    }));
    const alerts = [...document.querySelectorAll('[role="alert"]')]
      .filter(isVisible)
      .map((element) => element.innerText.trim());
    const statusTexts = [...document.querySelectorAll('[role="status"]')]
      .filter(isVisible)
      .map((element) => element.innerText.trim());
    const dialogs = [...document.querySelectorAll('[role="dialog"]')].map((dialog) => ({
      id: dialog.id || null,
      ariaLabel: dialog.getAttribute('aria-label'),
      text: dialog.innerText.trim(),
      rect: rect(dialog),
      buttons: [...dialog.querySelectorAll('button')].map((button) => ({
        text: button.innerText.trim(),
        ariaLabel: button.getAttribute('aria-label'),
        rect: rect(button),
      })),
    }));
    const headings = [...(main?.querySelectorAll('h1, h2, h3') ?? [])]
      .filter(isVisible)
      .map((heading) => heading.innerText.trim());
    const storageEntries = [];
    for (const store of [sessionStorage, localStorage]) {
      for (let index = 0; index < store.length; index += 1) {
        const key = store.key(index);
        storageEntries.push(`${key}:${store.getItem(key)}`);
      }
    }
    const audios = window.__phase6Flow?.audios ?? [];
    const lastAudio = audios[audios.length - 1] ?? null;
    return {
      text: main?.innerText ?? '',
      wholeText: document.body.innerText,
      storage: storageEntries.join('\n'),
      state: main?.getAttribute('data-chat-state') ?? null,
      explanationState: main?.getAttribute('data-explanation-state') ?? null,
      followUpState: followUpRoot?.getAttribute('data-follow-up-state') ?? null,
      followUpBlocked: main?.querySelector('[data-follow-up-blocked]')?.getAttribute('data-follow-up-blocked') ?? null,
      followUpEmpty: Boolean(main?.querySelector('[data-follow-up-empty="true"]')),
      messages,
      pending: pendingNodes,
      emergencyCard: main?.querySelector('[data-emergency-card]')?.getAttribute('data-emergency-card') ?? null,
      composerPresent: Boolean(composer),
      composerVisible: isVisible(composer),
      input: input
        ? {
            value: input.value,
            disabled: Boolean(input.disabled),
            placeholder: input.getAttribute('placeholder'),
            ariaLabel: document.querySelector('label[for="follow-up-input"]')?.innerText.trim() ?? null,
          }
        : null,
      buttons,
      links,
      alerts,
      statusTexts,
      dialogs,
      headings,
      listItems: [...(main?.querySelectorAll('ol[aria-label="Conversation messages"] > li') ?? [])].map(
        (item) => item.innerText.trim(),
      ),
      transcriptLines: [...(main?.querySelectorAll('ol[aria-label="Transcript lines"] > li') ?? [])].map(
        (item) => item.innerText.trim(),
      ),
      overflow: document.documentElement.scrollWidth > window.innerWidth,
      audio: lastAudio
        ? {
            src: lastAudio.src,
            currentTime: lastAudio.currentTime,
            paused: lastAudio.paused,
            playCalls: lastAudio.playCalls,
            pauseCalls: lastAudio.pauseCalls,
          }
        : null,
    };
  });
}

async function storedFlow(page) {
  return page.evaluate(() => {
    const raw = sessionStorage.getItem('medclarity.consultationFlow');
    return {
      flow: raw ? JSON.parse(raw) : null,
      sessionKey: localStorage.getItem('medclarity.sessionKey'),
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

async function openSeeded(browser, flow, { viewport = { width: 390, height: 844 }, hasTouch = true } = {}) {
  const context = await browser.newContext({ viewport, hasTouch, deviceScaleFactor: 1 });
  await installFakeAudio(context);
  await seedFlow(context, flow);
  const page = await context.newPage();
  const result = { ...collectCommon(page) };
  await page.goto(`${clientUrl}/consultations/${flow.consultationId}`, { waitUntil: 'load' });
  return { context, page, result };
}

async function sendQuestion(page, text) {
  const input = page.locator('#follow-up-input');
  await input.fill(text);
  await page.getByRole('button', { name: 'Send question' }).click();
}

async function scenarioJourney(browser) {
  const flow = await apiCreateReadyExplanationFlow('RICH_SUMMARY');
  const { context, page, result } = await openSeeded(browser, flow);
  result.scenario = 'follow_up_journey';
  result.apiFlow = flow;
  try {
    await waitForChatState(page, 'explanation');
    await page.waitForSelector('[data-follow-up-state="empty"]', { timeout: 10000 });
    result.stateHistory.push('explanation', 'follow_up_empty');
    result.emptySnapshot = await chatSnapshot(page);

    await sendQuestion(page, 'What did the clinician say about my blood pressure?');
    await page.waitForFunction(
      () => document.querySelectorAll('[data-message-id]').length === 2 &&
        document.querySelector('[data-message-kind="answer"]'),
      null,
      { timeout: 15000 },
    );
    result.stateHistory.push('answer');
    result.answerSnapshot = await chatSnapshot(page);
    if (screenshotDir) {
      await page.screenshot({ path: resolve(screenshotDir, 'flow-follow-up-answer.png'), fullPage: true });
    }

    await page.locator('[data-message-kind="answer"] [data-message-citation]').first().click();
    await page.waitForSelector('[role="dialog"]', { timeout: 5000 });
    const playButton = page
      .locator('[role="dialog"] button')
      .filter({ hasText: 'Play segment' })
      .first();
    await playButton.waitFor({ state: 'visible', timeout: 8000 });
    result.transcriptEvidenceSnapshot = await chatSnapshot(page);
    await playButton.click();
    await page.waitForTimeout(200);
    result.audioPlaybackSnapshot = await chatSnapshot(page);
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => !document.querySelector('[role="dialog"]'), null, { timeout: 5000 });

    await sendQuestion(page, 'What is Panadol used for?');
    await page.waitForFunction(
      () => document.querySelectorAll('[data-message-id]').length === 4 &&
        document.querySelector('[data-citation-kind="reference"]'),
      null,
      { timeout: 15000 },
    );
    result.stateHistory.push('reference_answer');
    result.referenceSnapshot = await chatSnapshot(page);
    await page.locator('[data-citation-kind="reference"]').first().click();
    await page.waitForSelector('[role="dialog"]', { timeout: 5000 });
    result.referenceEvidenceSnapshot = await chatSnapshot(page);
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => !document.querySelector('[role="dialog"]'), null, { timeout: 5000 });

    await sendQuestion(page, 'Can I stop my medicine?');
    await page.waitForFunction(
      () => document.querySelectorAll('[data-message-id]').length === 6 &&
        document.querySelector('[data-message-kind="refusal"]'),
      null,
      { timeout: 15000 },
    );
    result.stateHistory.push('refusal');
    result.refusalSnapshot = await chatSnapshot(page);

    await sendQuestion(page, 'What did the clinician say about my hearing?');
    await page.waitForFunction(
      () => document.querySelectorAll('[data-message-id]').length === 8 &&
        document.querySelector('[data-message-kind="escalation"]'),
      null,
      { timeout: 15000 },
    );
    result.stateHistory.push('escalation');
    result.escalationSnapshot = await chatSnapshot(page);

    await sendQuestion(page, 'Who won the football match?');
    await page.waitForFunction(
      () => document.querySelectorAll('[data-message-id]').length === 10,
      null,
      { timeout: 15000 },
    );
    result.stateHistory.push('unrelated');
    result.unrelatedSnapshot = await chatSnapshot(page);

    await sendQuestion(page, 'I have chest pain');
    await page.waitForFunction(
      () => document.querySelectorAll('[data-message-id]').length === 11 &&
        document.querySelector('[data-emergency-card="expanded"]'),
      null,
      { timeout: 15000 },
    );
    result.stateHistory.push('emergency');
    result.emergencySnapshot = await chatSnapshot(page);

    await page.getByRole('button', { name: 'Dismiss' }).click();
    await page.waitForSelector('[data-emergency-card="collapsed"]', { timeout: 5000 });
    result.collapsedSnapshot = await chatSnapshot(page);
    await page.reload({ waitUntil: 'load' });
    await waitForChatState(page, 'explanation');
    await page.waitForSelector('[data-emergency-card="collapsed"]', { timeout: 10000 });
    await page.waitForFunction(() => document.querySelectorAll('[data-message-id]').length === 11, null, { timeout: 10000 });
    result.stateHistory.push('reloaded');
    result.reloadedSnapshot = await chatSnapshot(page);
    await page.getByRole('button', { name: /Emergency help/ }).click();
    await page.waitForSelector('[data-emergency-card="expanded"]', { timeout: 5000 });
    result.reopenedSnapshot = await chatSnapshot(page);

    await page.locator('#follow-up-input').fill('My offline draft');
    await setBrowserOnline(page, false);
    await waitForChatState(page, 'offline', 6000);
    result.stateHistory.push('offline');
    result.offlineSnapshot = await chatSnapshot(page);
    result.offlinePostCount = result.requests.filter(
      (r) => r.method === 'POST' && r.path.endsWith('/messages'),
    ).length;
    await setBrowserOnline(page, true);
    await waitForChatState(page, 'explanation');
    await page.waitForSelector('#follow-up-input', { timeout: 10000 });
    result.onlineRestoredSnapshot = await chatSnapshot(page);
    await finishScenario(page, result);
    result.finalFollowUpState = result.snapshot.followUpState;
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

async function scenarioPidgin(browser) {
  const flow = await apiCreateReadyExplanationFlow('PIDGIN');
  const stored = await apiAsk(flow, 'Wetin I go take?', 'flow-pidgin-token', 'pcm');
  if (stored.status !== 200) {
    throw new Error(`pidgin ask failed: ${stored.status} ${JSON.stringify(stored.body)}`);
  }
  const { context, page, result } = await openSeeded(browser, flow);
  result.scenario = 'follow_up_pidgin';
  result.apiFlow = flow;
  try {
    await waitForChatState(page, 'explanation');
    await page.waitForSelector('[data-follow-up-state="ready"]', { timeout: 10000 });
    await page.waitForFunction(
      () => document.querySelectorAll('[data-message-id]').length === 2 &&
        document.querySelector('[data-message-kind="answer"]'),
      null,
      { timeout: 15000 },
    );
    result.answerSnapshot = await chatSnapshot(page);
    await page.locator('[data-message-kind="answer"] [data-message-citation]').first().click();
    await page.waitForSelector('[role="dialog"]', { timeout: 5000 });
    result.evidenceSnapshot = await chatSnapshot(page);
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
  const flow = await apiCreateReadyExplanationFlow('FOLLOW_UP_FAIL_FIRST');
  const { context, page, result } = await openSeeded(browser, flow);
  result.scenario = 'follow_up_provider_failure_retry';
  result.apiFlow = flow;
  try {
    await waitForChatState(page, 'explanation');
    await page.waitForSelector('[data-follow-up-state="empty"]', { timeout: 10000 });
    await sendQuestion(page, 'When should I take it?');
    await page.waitForFunction(
      () =>
        document.body.innerText.includes(
          'We could not get an answer just now. Your question was not sent. Try again.',
        ) && document.querySelector('[data-pending-question="true"][data-pending-status="failed"]'),
      null,
      { timeout: 20000 },
    );
    result.failureSnapshot = await chatSnapshot(page);
    const retry = page.getByRole('button', { name: 'Try again' });
    await retry.click();
    await page.waitForFunction(
      () => document.querySelector('[data-message-kind="answer"]'),
      null,
      { timeout: 15000 },
    );
    result.recoveredSnapshot = await chatSnapshot(page);
    await finishScenario(page, result);
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

async function scenarioExpired(browser) {
  const flow = await apiCreateReadyExplanationFlow('TRANSCRIPT');
  await apiAsk(flow, 'When should I take it?', 'flow-expired-token');
  const controlResult = await control('/control/expire-link', flow.consultationId);
  const { context, page, result } = await openSeeded(browser, flow);
  result.scenario = 'follow_up_expired_link';
  result.apiFlow = flow;
  result.controlResult = controlResult;
  try {
    await waitForChatState(page, 'expired');
    result.snapshotBeforeFinish = await chatSnapshot(page);
    result.conversationAfter = await apiGet(flow, '/conversation');
    await finishScenario(page, result);
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

async function scenarioDeleted(browser) {
  const flow = await apiCreateReadyExplanationFlow('TRANSCRIPT');
  await apiAsk(flow, 'When should I take it?', 'flow-deleted-token');
  const { context, page, result } = await openSeeded(browser, flow);
  result.scenario = 'follow_up_deleted_consultation';
  result.apiFlow = flow;
  try {
    await waitForChatState(page, 'explanation');
    await page.waitForFunction(
      () => document.querySelectorAll('[data-message-id]').length === 2,
      null,
      { timeout: 10000 },
    );
    await page.getByRole('button', { name: 'Delete consultation' }).click();
    await page.waitForSelector('[role="dialog"]', { timeout: 5000 });
    await page.getByRole('button', { name: 'Delete', exact: true }).click();
    await waitForChatState(page, 'deleted', 12000);
    result.conversationAfter = await apiGet(flow, '/conversation');
    await finishScenario(page, result);
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

async function scenarioWithdrawn(browser) {
  const flow = await apiCreateReadyExplanationFlow('TRANSCRIPT');
  await apiAsk(flow, 'When should I take it?', 'flow-withdrawn-token');
  const revoked = await apiPost(flow, '/consent/revoke');
  const { context, page, result } = await openSeeded(browser, flow);
  result.scenario = 'follow_up_withdrawn_consultation';
  result.apiFlow = flow;
  result.revokedStatus = revoked.status;
  try {
    await waitForChatState(page, 'expired');
    result.conversationAfter = await apiGet(flow, '/conversation');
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
  const { context, page, result } = await openSeeded(browser, flow);
  result.scenario = 'follow_up_hidden_no_clinician';
  result.apiFlow = flow;
  try {
    await waitForChatState(page, 'no_instructions');
    await page.waitForTimeout(300);
    const ask = await apiAsk(flow, 'When should I take it?', 'flow-no-clinician-token');
    result.apiAskStatus = ask.status;
    result.apiAskBody = ask.body;
    await finishScenario(page, result);
  } catch (error) {
    result.error = String(error?.stack ?? error);
    await finishScenario(page, result).catch(() => {});
  } finally {
    await context.close();
  }
  return result;
}

// CORS preflight support is asserted separately; disable web security only for this journey
// driver so the remaining application behavior can be observed end to end.
const browser = await chromium.launch({ args: ['--disable-web-security'] });
const scenarios = [];
try {
  scenarios.push(await scenarioJourney(browser));
  scenarios.push(await scenarioPidgin(browser));
  scenarios.push(await scenarioProviderFailureRetry(browser));
  scenarios.push(await scenarioExpired(browser));
  scenarios.push(await scenarioDeleted(browser));
  scenarios.push(await scenarioWithdrawn(browser));
  scenarios.push(await scenarioNoClinician(browser));
} finally {
  await browser.close();
}
process.stdout.write(`${JSON.stringify({ scenarios })}\n`);
