// Drives the shipped production Consent and Record screens against the live Phase 2 API for the
// FEAT-002 end-to-end scenarios: dual consent -> live recording with pause/resume -> upload ->
// content rejections versus client/transport failures, live no-speech rejection, and offline
// upload retry. Reports observed states, requests, responses, and failures as JSON for the gate.
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(here, '..', '..');
const clientRequire = createRequire(resolve(repoRoot, 'client', 'package.json'));
const { chromium } = clientRequire('@playwright/test');

const [clientUrl, apiBaseUrl] = process.argv.slice(2);
if (!clientUrl || !apiBaseUrl) {
  console.error('Usage: node collect_record_flow.mjs <client-url> <api-base-url>');
  process.exit(2);
}
const apiOrigin = new URL(apiBaseUrl).origin;

function makeWav(durationSeconds, { sampleRate = 8000, silent = false, audible = false } = {}) {
  const channels = 1;
  const sampleWidth = 1;
  const byteRate = sampleRate * channels * sampleWidth; // 8-bit PCM
  const dataBytes = Math.max(1, Math.floor(durationSeconds * byteRate));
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
  if (silent) {
    buffer.fill(128, 44);
  } else if (audible) {
    for (let index = 0; index < dataBytes; index += 1) {
      const phase = (index % 16) / 16;
      buffer[44 + index] = Math.round(128 + Math.sin(2 * Math.PI * phase) * 90);
    }
  } else {
    buffer.fill(128, 44);
  }
  return buffer;
}

const WAV_4S_AUDIBLE = makeWav(4, { audible: true });
const WAV_4S_SILENT = makeWav(4, { silent: true });
const WAV_1S = makeWav(1, { audible: true });
const WAV_601S = makeWav(601, { sampleRate: 1 });
const GARBAGE = Buffer.from('not-an-audio-container', 'utf8');

async function installFakeMedia(context) {
  await context.addInitScript(() => {
    const target = {
      recordings: [],
      pauses: 0,
      resumes: 0,
      mode: 'audible',
    };
    window.__recordFlow = target;
    const track = {
      stop() {
        target.trackStopped = (target.trackStopped ?? 0) + 1;
      },
    };
    const mediaDevices = navigator.mediaDevices ?? {};
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: mediaDevices,
    });
    Object.defineProperty(mediaDevices, 'getUserMedia', {
      configurable: true,
      value: async () => ({ getTracks: () => [track] }),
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
        const bytes =
          target.mode === 'silent'
            ? [0x1a, 0x45, 0xdf, 0xa3, 0, 0, 0, 0, 0, 0, 0, 0]
            : [0x1a, 0x45, 0xdf, 0xa3, 1, 2, 3, 4];
        this.ondataavailable?.({
          data: new Blob([new Uint8Array(bytes)], { type: 'audio/webm' }),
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

async function setBrowserOnline(page, online) {
  await page.evaluate((nextOnline) => {
    Object.defineProperty(navigator, 'onLine', {
      configurable: true,
      get: () => nextOnline,
    });
    window.dispatchEvent(new Event(nextOnline ? 'online' : 'offline'));
  }, online);
}

async function uploadWav(page, name, buffer, mimeType = 'audio/wav') {
  await page.locator('input[type="file"]').setInputFiles({ name, mimeType, buffer });
}

async function waitForRecordState(page, state, timeout = 10000) {
  await page.waitForSelector(`main[data-record-state="${state}"]`, { timeout });
}

async function completeConsentAndOpenRecord(page, clientUrl) {
  await page.goto(`${clientUrl}/consultations/new/consent`, { waitUntil: 'load' });
  await page.waitForSelector('main[data-consent-state="empty"]', { timeout: 10000 });
  await page.getByRole('checkbox').click();
  await page.waitForSelector('main[data-consent-state="awaiting_clinician"]', { timeout: 10000 });
  await page.getByRole('button', { name: 'Clinician approves recording' }).click();
  await page.waitForSelector('main[data-consent-state="approved"]', { timeout: 10000 });
  await page.waitForURL('**/consultations/new/record', { timeout: 10000 });
  await waitForRecordState(page, 'empty');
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

async function collectCommon(page, context, name) {
  const result = {
    scenario: name,
    pageErrors: [],
    consoleErrors: [],
    failedRequests: [],
    failedResponses: [],
    requests: [],
    states: [],
    recordingResponses: [],
    pageLinks: [],
    finalUrl: null,
    finalPath: null,
    record: null,
    consent: null,
    timers: [],
    statusTexts: {},
    alertTexts: {},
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
        body: request.postDataBuffer()
          ? request.postDataBuffer().toString('utf8').slice(0, 4000)
          : null,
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
  page.on('response', async (response) => {
    const url = new URL(response.url());
    if (response.status() >= 400) {
      result.failedResponses.push({
        origin: url.origin,
        status: response.status(),
        path: url.pathname,
      });
    }
    if (
      url.origin === apiOrigin &&
      url.pathname.endsWith('/recording') &&
      response.request().method() === 'POST'
    ) {
      let body = null;
      try {
        body = await response.json();
      } catch {
        body = null;
      }
      result.recordingResponses.push({
        status: response.status(),
        body,
      });
    }
  });
  return result;
}

async function finishScenario(page, result) {
  result.finalUrl = page.url();
  result.finalPath = new URL(page.url()).pathname;
  const stored = await storedFlow(page);
  result.flow = stored.flow;
  result.sessionKey = stored.sessionKey;
  const dom = await page.evaluate(() => {
    const main = document.querySelector('main');
    const state = main?.getAttribute('data-record-state') ?? null;
    const consentState = main?.getAttribute('data-consent-state') ?? null;
    const alerts = [...document.querySelectorAll('main [role="alert"]')]
      .filter((element) => {
        const style = getComputedStyle(element);
        const box = element.getBoundingClientRect();
        return style.display !== 'none' && box.width > 0 && box.height > 0;
      })
      .map((element) => element.innerText.trim());
    const statuses = [...document.querySelectorAll('main [role="status"]')]
      .filter((element) => {
        const style = getComputedStyle(element);
        const box = element.getBoundingClientRect();
        return style.display !== 'none' && box.width > 0 && box.height > 0;
      })
      .map((element) => element.innerText.trim());
    const links = [...document.querySelectorAll('main a')].map((element) => ({
      href: element.getAttribute('href'),
      text: element.innerText.trim(),
    }));
    return {
      recordState: state,
      consentState,
      alerts,
      statuses,
      links,
      fullText: main?.innerText ?? '',
    };
  });
  result.record = dom.recordState;
  result.consent = dom.consentState;
  result.alertTexts = dom.alerts;
  result.statusTexts = dom.statuses;
  result.pageLinks = dom.links;
  result.finalText = dom.fullText;
  return result;
}

const browser = await chromium.launch();
const scenarios = [];

async function awaitUploadResponse(page, action) {
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith('/recording') && response.request().method() === 'POST',
    { timeout: 6000 },
  );
  await action();
  try {
    await responsePromise;
  } catch {
    // The response listener still records whatever happened; navigation is checked below.
  }
}

async function tryWaitForChat(page) {
  try {
    await page.waitForURL('**/consultations/*', { timeout: 3000 });
  } catch {
    // The scenario result records the final URL when navigation does not happen.
  }
}

async function runScenario(name, body) {
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    hasTouch: true,
  });
  await installFakeMedia(context);
  const page = await context.newPage();
  const result = await collectCommon(page, context, name);
  try {
    await body(page, result);
  } catch (error) {
    result.error = error instanceof Error ? error.message : String(error);
  }
  try {
    await finishScenario(page, result);
  } catch (error) {
    result.finishError = error instanceof Error ? error.message : String(error);
  }
  scenarios.push(result);
  await context.close();
}

try {
  // 1. Dual consent -> live recording with pause/resume -> accepted upload -> processing.
  await runScenario('live_accepted', async (page, result) => {
    await completeConsentAndOpenRecord(page, clientUrl);
    result.states.push('record:empty');
    await page.clock.install({ time: new Date('2026-12-16T10:00:00Z') });
    await page.clock.pauseAt(new Date('2026-12-16T10:05:00Z'));
    await page.getByRole('button', { name: 'Start recording' }).click();
    await waitForRecordState(page, 'recording');
    result.states.push('record:recording');
    await page.clock.runFor(4000);
    result.timers.push(await page.getByLabel(/Recording time/).getAttribute('aria-label'));

    await page.getByRole('button', { name: 'Pause' }).click();
    await waitForRecordState(page, 'paused');
    result.states.push('record:paused');
    await page.clock.runFor(2000);
    result.timers.push(await page.getByLabel(/Recording time/).getAttribute('aria-label'));

    await page.getByRole('button', { name: 'Resume' }).click();
    await waitForRecordState(page, 'recording');
    result.states.push('record:recording-resumed');
    await page.clock.runFor(1000);
    result.timers.push(await page.getByLabel(/Recording time/).getAttribute('aria-label'));

    await awaitUploadResponse(page, async () => {
      await page.getByRole('button', { name: 'Stop & explain' }).click();
      await page.clock.resume();
    });
    await tryWaitForChat(page);
  });

  // 2. Live recording with silent audio returns a 201 rejected no_speech Recording.
  await runScenario('live_no_speech', async (page, result) => {
    await completeConsentAndOpenRecord(page, clientUrl);
    await page.evaluate(() => {
      window.__recordFlow.mode = 'silent';
    });
    await page.clock.install({ time: new Date('2026-12-16T10:00:00Z') });
    await page.clock.pauseAt(new Date('2026-12-16T10:05:00Z'));
    await page.getByRole('button', { name: 'Start recording' }).click();
    await waitForRecordState(page, 'recording');
    await page.clock.runFor(4000);
    await awaitUploadResponse(page, async () => {
      await page.getByRole('button', { name: 'Stop & explain' }).click();
    });
    await page.clock.resume();
    await waitForRecordState(page, 'no_speech');
    result.states.push('record:no_speech');
  });

  // 3. Upload accepted file -> upload multipart -> accepted -> processing.
  await runScenario('upload_accepted', async (page, result) => {
    await completeConsentAndOpenRecord(page, clientUrl);
    await awaitUploadResponse(page, async () => {
      await uploadWav(page, 'visit.wav', WAV_4S_AUDIBLE);
    });
    await tryWaitForChat(page);
  });

  // 4. Upload too short (client check, no POST) then no-speech content rejection (201 rejected).
  await runScenario('upload_too_short_no_speech', async (page, result) => {
    await completeConsentAndOpenRecord(page, clientUrl);
    await uploadWav(page, 'short.wav', WAV_1S);
    await waitForRecordState(page, 'too_short');
    result.states.push('record:too_short');
    await uploadWav(page, 'silent.wav', WAV_4S_SILENT);
    await waitForRecordState(page, 'no_speech');
    result.states.push('record:no_speech');
  });

  // 5. Upload longer than ten minutes -> 201 rejected too_long -> ten-minute limit copy.
  await runScenario('upload_too_long', async (page, result) => {
    await completeConsentAndOpenRecord(page, clientUrl);
    await uploadWav(page, 'long.wav', WAV_601S);
    await waitForRecordState(page, 'error');
    result.states.push('record:error');
  });

  // 6. Unsupported audio content -> 201 rejected unsupported_format -> format copy.
  await runScenario('upload_unsupported_content', async (page, result) => {
    await completeConsentAndOpenRecord(page, clientUrl);
    await uploadWav(page, 'garbage.wav', GARBAGE);
    await waitForRecordState(page, 'error');
    result.states.push('record:error');
  });

  // 7. Client-side transport validation: unsupported MIME and oversized file never POST.
  await runScenario('client_file_validation', async (page, result) => {
    await completeConsentAndOpenRecord(page, clientUrl);
    await uploadWav(page, 'clip.ogg', GARBAGE, 'audio/ogg');
    await waitForRecordState(page, 'error');
    result.states.push('record:error-unsupported-mime');
    result.unsupportedFormatsCopy = (await page.locator('main [role="alert"]').innerText()).trim();
    await page.getByRole('button', { name: 'Try again' }).click();
    await waitForRecordState(page, 'empty');

    await page.evaluate(() => {
      const input = document.querySelector('input[type="file"]');
      const bytes = new Uint8Array(26214401);
      const file = new File([bytes], 'huge.wav', { type: 'audio/wav' });
      const transfer = new DataTransfer();
      transfer.items.add(file);
      input.files = transfer.files;
      input.dispatchEvent(new Event('change', { bubbles: true }));
    });
    await waitForRecordState(page, 'error');
    result.states.push('record:error-too-large');
    result.tooLargeCopy = (await page.locator('main [role="alert"]').innerText()).trim();
  });

  // 8. Offline upload is held, then retried automatically when the connection returns.
  await runScenario('offline_upload_retry', async (page, result) => {
    await completeConsentAndOpenRecord(page, clientUrl);
    await setBrowserOnline(page, false);
    await waitForRecordState(page, 'offline');
    result.states.push('record:offline-empty');
    await uploadWav(page, 'visit.wav', WAV_4S_AUDIBLE);
    await waitForRecordState(page, 'offline');
    result.states.push('record:offline-pending-upload');
    result.offlineCopy = (await page.locator('main [role="alert"]').innerText()).trim();
    result.requestsBeforeOnline = result.requests.filter(
      (request) => request.method === 'POST' && request.path.endsWith('/recording'),
    ).length;
    await awaitUploadResponse(page, async () => {
      await setBrowserOnline(page, true);
    });
    await tryWaitForChat(page);
  });
} finally {
  await browser.close();
}

process.stdout.write(`${JSON.stringify({ scenarios })}\n`);
