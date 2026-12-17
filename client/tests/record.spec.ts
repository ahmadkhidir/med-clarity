import { expect, test, type Page, type Route } from '@playwright/test';

/**
 * Record screen journeys and states (screen 03-record, FEAT-002, C-008, C-012).
 * Every API response is mocked deterministically; no live network request is made.
 * The Playwright projects render every state at Mobile, Phablet, Tablet, and Desktop.
 */

const API_PATTERN = /^http:\/\/(localhost|127\.0\.0\.1):8000\/consultations\//;
const ACCESS_TOKEN = 'signed-token-playwright';
const CONSULTATION_ID = 'consult-playwright';
const SESSION_KEY = 'session-key-playwright';
const CONSENT_ROUTE = '/consultations/new/consent';
const CHAT_ROUTE = `/consultations/${CONSULTATION_ID}`;

function consentRecord(overrides: Record<string, unknown> = {}) {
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
    ...overrides,
  };
}

function clientRecording(overrides: Record<string, unknown> = {}) {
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

type UploadReply =
  | { kind: 'json'; status: number; body: unknown; delayMs?: number }
  | { kind: 'network' };

interface RecordApiMockOptions {
  consent?: ReturnType<typeof consentRecord> | null;
  consentDelayMs?: number;
  uploadReplies?: UploadReply[];
}

interface RecordedCall {
  method: string;
  path: string;
  headers: Record<string, string>;
  body: string | null;
}

async function mockRecordApi(page: Page, options: RecordApiMockOptions = {}) {
  const uploadReplies = [...(options.uploadReplies ?? [])];
  const calls: RecordedCall[] = [];

  await page.route(/^https?:\/\/(?!localhost|127\.0\.0\.1)/, (route) => route.abort());

  // App-wide preferences (FEAT-012, C-002/C-003): the root-layout provider reads
  // GET /preferences on every page, outside this harness's /consultations
  // pattern. Answer it with no saved preference (and echo a PUT if ever
  // exercised) so no real network request or console error occurs.
  await page.route(
    /^http:\/\/(localhost|127\.0\.0\.1):8000\/preferences/,
    async (route: Route) => {
      const request = route.request();
      const url = new URL(request.url());
      const corsHeaders = {
        'access-control-allow-origin': '*',
        'access-control-allow-methods': 'GET, PUT, OPTIONS',
        'access-control-allow-headers':
          'authorization, content-type, x-correlation-id, x-session-key, range',
      };
      if (request.method() === 'OPTIONS') {
        await route.fulfill({ status: 204, headers: corsHeaders });
        return;
      }
      const fulfillJson = async (status: number, payload: unknown) => {
        await route.fulfill({
          status,
          headers: { ...corsHeaders, 'content-type': 'application/json' },
          body: JSON.stringify(payload),
        });
      };
      if (url.pathname === '/preferences' && request.method() === 'GET') {
        await fulfillJson(200, { preference: null });
        return;
      }
      if (url.pathname === '/preferences/current' && request.method() === 'PUT') {
        const body = JSON.parse(request.postData() ?? '{}') as Record<string, unknown>;
        await fulfillJson(200, {
          id: 'pref-playwright',
          sessionKey: SESSION_KEY,
          ...body,
          updatedAt: '2026-12-16T10:00:00Z',
        });
        return;
      }
      await fulfillJson(404, {
        error: { code: 'not_found', message: 'Not found.', correlationId: 'corr-record' },
      });
    },
  );
  await page.route(API_PATTERN, async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const corsHeaders = {
      'access-control-allow-origin': '*',
      'access-control-allow-methods': 'GET, POST, OPTIONS',
      'access-control-allow-headers':
        'authorization, content-type, x-correlation-id, x-session-key, range',
    };

    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: corsHeaders });
      return;
    }

    const postBuffer = request.postDataBuffer();
    calls.push({
      method: request.method(),
      path: url.pathname,
      headers: request.headers(),
      body: postBuffer ? postBuffer.toString('utf8') : null,
    });

    const fulfillJson = async (status: number, payload: unknown) => {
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
      if (options.consentDelayMs) {
        await new Promise((resolve) => setTimeout(resolve, options.consentDelayMs));
      }
      await fulfillJson(200, {
        consent:
          options.consent === undefined ? consentRecord() : options.consent,
      });
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/recording` &&
      request.method() === 'POST'
    ) {
      const reply = uploadReplies.shift();
      if (reply) {
        if (reply.kind === 'network') {
          await route.abort('internetdisconnected');
          return;
        }
        if (reply.delayMs) {
          await new Promise((resolve) => setTimeout(resolve, reply.delayMs));
        }
        await fulfillJson(reply.status, reply.body);
        return;
      }
      await fulfillJson(201, { recording: clientRecording() });
      return;
    }

    await route.abort('failed');
  });

  return { calls };
}

async function seedApprovedFlow(page: Page): Promise<void> {
  await page.addInitScript(
    ({ flow, sessionKey }) => {
      sessionStorage.setItem('medclarity.consultationFlow', JSON.stringify(flow));
      localStorage.setItem('medclarity.sessionKey', sessionKey);
    },
    {
      flow: { consultationId: CONSULTATION_ID, accessToken: ACCESS_TOKEN },
      sessionKey: SESSION_KEY,
    },
  );
}

async function installFakeMedia(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const target = window as unknown as {
      __recordings?: unknown[];
      __pauses?: number;
      __resumes?: number;
      __trackStopped?: number;
      __denyMic?: boolean;
    };
    target.__recordings = [];
    target.__pauses = 0;
    target.__resumes = 0;
    target.__trackStopped = 0;
    const track = {
      stop() {
        target.__trackStopped = (target.__trackStopped ?? 0) + 1;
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
        if (target.__denyMic) {
          const error = new Error('Permission denied');
          error.name = 'NotAllowedError';
          throw error;
        }
        return { getTracks: () => [track] };
      },
    });

    class FakeMediaRecorder {
      static isTypeSupported(mimeType: string) {
        return mimeType.startsWith('audio/webm');
      }
      state = 'inactive';
      mimeType: string;
      ondataavailable: ((event: { data: Blob }) => void) | null = null;
      onstop: (() => void) | null = null;
      onerror: (() => void) | null = null;

      constructor(_stream: unknown, options?: { mimeType?: string }) {
        this.mimeType = options?.mimeType ?? 'audio/webm';
        target.__recordings?.push(this);
      }

      start() {
        this.state = 'recording';
      }

      pause() {
        this.state = 'paused';
        target.__pauses = (target.__pauses ?? 0) + 1;
      }

      resume() {
        this.state = 'recording';
        target.__resumes = (target.__resumes ?? 0) + 1;
      }

      stop() {
        if (this.state === 'inactive') return;
        this.state = 'inactive';
        this.ondataavailable?.({
          data: new Blob(['recorded-audio'], { type: 'audio/webm' }),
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

async function setBrowserOnline(page: Page, online: boolean): Promise<void> {
  await page.evaluate((nextOnline) => {
    Object.defineProperty(navigator, 'onLine', {
      configurable: true,
      get: () => nextOnline,
    });
    window.dispatchEvent(new Event(nextOnline ? 'online' : 'offline'));
  }, online);
}

async function expectNoHorizontalOverflow(page: Page) {
  const hasOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(hasOverflow).toBe(false);
}

function makeWav(durationSeconds: number): Buffer {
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
const WAV_601S = makeWav(601);

async function uploadWav(page: Page, name: string, buffer: Buffer, mimeType = 'audio/wav') {
  await page.locator('input[type="file"]').setInputFiles({ name, mimeType, buffer });
}

async function installClock(page: Page): Promise<void> {
  await page.clock.install({ time: new Date('2026-12-16T10:00:00Z') });
}

async function startRecording(page: Page): Promise<void> {
  await page.clock.pauseAt(new Date('2026-12-16T10:05:00Z'));
  await page.getByRole('button', { name: 'Start recording' }).click();
  await expect(page.locator('main')).toHaveAttribute('data-record-state', 'recording');
}

test.describe('Record screen (screen 03-record, FEAT-002)', () => {
  test('renders Loading then the Empty state with upload, help, and Back to Consent', async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on('console', (message) => {
      if (message.type() === 'error') errors.push(message.text());
    });
    page.on('pageerror', (error) => errors.push(error.message));

    await seedApprovedFlow(page);
    const api = await mockRecordApi(page, { consentDelayMs: 900 });
    await page.goto('/consultations/new/record');

    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'loading');
    await expect(page.locator('main')).toHaveAttribute('aria-busy', 'true');
    await expect(page.getByText('Starting recorder…')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Record' })).toBeDisabled();

    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'empty');
    await expect(
      page.getByRole('heading', { level: 1, name: 'Record consultation' }),
    ).toBeVisible();
    await expect(page.getByText('Consent saved')).toBeVisible();
    await expect(page.getByText('00:00 / 10:00')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Start recording' })).toBeEnabled();
    await expect(page.getByLabel('Upload an audio file')).toBeEnabled();
    await expect(page.getByText(/Accepted files: MP3, M4A, WAV, or WebM/)).toBeVisible();
    await expect(page.getByRole('link', { name: 'Back to Consent' })).toHaveAttribute(
      'href',
      CONSENT_ROUTE,
    );
    await expectNoHorizontalOverflow(page);

    expect(api.calls).toHaveLength(1);
    expect(api.calls[0].headers.authorization).toBe(`Bearer ${ACCESS_TOKEN}`);
    expect(api.calls[0].headers['x-session-key']).toBe(SESSION_KEY);
    expect(errors).toEqual([]);
  });

  test('blocks recording without approved consent and points back to Consent', async ({
    page,
  }) => {
    await mockRecordApi(page, {
      consent: consentRecord({ clinicianConsented: false }),
    });
    await page.goto('/consultations/new/record');
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'blocked');
    await expect(page.getByRole('link', { name: 'Go to Consent' })).toHaveAttribute(
      'href',
      CONSENT_ROUTE,
    );
    await expect(page.getByRole('button', { name: 'Start recording' })).toHaveCount(0);
    await expect(page.locator('input[type="file"]')).toHaveCount(0);

    await page.evaluate(
      ({ flow }) => {
        sessionStorage.setItem('medclarity.consultationFlow', JSON.stringify(flow));
      },
      { flow: { consultationId: CONSULTATION_ID, accessToken: ACCESS_TOKEN } },
    );
    await page.reload();
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'blocked');
    await expect(page.getByText(/Both you and your clinician need to approve/)).toBeVisible();
    await expect(page.getByRole('link', { name: 'Go to Consent' })).toHaveAttribute(
      'href',
      CONSENT_ROUTE,
    );
  });

  test('records live with indicator and timer, pauses and resumes, uploads, and opens Chat', async ({
    page,
  }) => {
    await seedApprovedFlow(page);
    await installFakeMedia(page);
    await installClock(page);
    const api = await mockRecordApi(page);
    await page.goto('/consultations/new/record');
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'empty');

    await startRecording(page);
    await expect(page.getByText('Recording', { exact: true })).toBeVisible();
    await expect(page.getByText('00:00 / 10:00')).toBeVisible();

    await page.clock.runFor(2000);
    await expect(page.getByText('00:02 / 10:00')).toBeVisible();

    await page.getByRole('button', { name: 'Pause' }).click();
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'paused');
    await expect(page.getByRole('status')).toHaveText('Paused');
    await page.clock.runFor(3000);
    await expect(page.getByText('00:02 / 10:00')).toBeVisible();

    await page.getByRole('button', { name: 'Resume' }).click();
    await page.clock.runFor(1000);
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'recording');
    await expect(page.getByText('00:03 / 10:00')).toBeVisible();

    await page.getByRole('button', { name: 'Stop & explain' }).click();

    await expect(page).toHaveURL(CHAT_ROUTE);
    const uploadCall = api.calls.find(
      (call) => call.method === 'POST' && call.path.endsWith('/recording'),
    );
    expect(uploadCall).toBeTruthy();
    expect(uploadCall?.headers.authorization).toBe(`Bearer ${ACCESS_TOKEN}`);
    expect(uploadCall?.headers['x-session-key']).toBe(SESSION_KEY);
    expect(uploadCall?.headers['content-type']).toContain('multipart/form-data');
    expect(uploadCall?.body).toContain('name="durationSeconds"');
    expect(uploadCall?.body).toContain('3');
    expect(uploadCall?.body).toContain('audio/webm');
  });

  test('stops automatically at ten minutes, shows the limit notice, and uploads', async ({
    page,
  }) => {
    await seedApprovedFlow(page);
    await installFakeMedia(page);
    await installClock(page);
    const api = await mockRecordApi(page, {
      uploadReplies: [
        {
          kind: 'json',
          status: 201,
          delayMs: 900,
          body: { recording: clientRecording({ durationSeconds: 600, mimeType: 'audio/webm' }) },
        },
      ],
    });
    await page.goto('/consultations/new/record');
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'empty');

    await startRecording(page);
    await page.clock.runFor(600000);

    await expect(page.locator('main')).toHaveAttribute(
      'data-record-state',
      'over_ten_minutes',
    );
    await expect(page.getByText('Ten-minute limit reached', { exact: true }).first()).toBeVisible();
    await expect(page.getByText('10:00 / 10:00')).toBeVisible();
    await expect(
      page.getByText(
        'Ten-minute limit reached. Recording stopped automatically and is being uploaded.',
      ),
    ).toBeVisible();
    await expectNoHorizontalOverflow(page);

    await expect(page).toHaveURL(CHAT_ROUTE);
    const uploadCall = api.calls.find((call) => call.method === 'POST');
    expect(uploadCall?.body).toContain('name="durationSeconds"');
    expect(uploadCall?.body).toContain('600');
  });

  test('shows Too short and No audible speech states with retake actions', async ({ page }) => {
    await seedApprovedFlow(page);
    const api = await mockRecordApi(page, {
      uploadReplies: [
        {
          kind: 'json',
          status: 201,
          body: {
            recording: clientRecording({
              status: 'rejected',
              rejectionReason: 'no_speech',
              durationSeconds: 4,
            }),
          },
        },
      ],
    });
    await page.goto('/consultations/new/record');
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'empty');

    await uploadWav(page, 'short.wav', WAV_1S);
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'too_short');
    await expect(page.getByText(/shorter than 3 seconds/)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retake recording' })).toBeVisible();
    expect(api.calls.some((call) => call.method === 'POST')).toBe(false);

    await uploadWav(page, 'visit.wav', WAV_4S);
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'no_speech');
    await expect(page.locator('main').getByRole('alert')).toContainText('No audible speech');
    await expect(page.getByRole('button', { name: 'Retake recording' })).toBeVisible();
    expect(api.calls.filter((call) => call.method === 'POST')).toHaveLength(1);
  });

  test('surfaces too_long rejection and 413, 415, and 422 transport errors', async ({ page }) => {
    await seedApprovedFlow(page);
    await mockRecordApi(page, {
      uploadReplies: [
        {
          kind: 'json',
          status: 201,
          body: {
            recording: clientRecording({
              status: 'rejected',
              rejectionReason: 'too_long',
              durationSeconds: 600,
            }),
          },
        },
        {
          kind: 'json',
          status: 413,
          body: {
            error: {
              code: 'file_too_large',
              message: 'The audio file is larger than the 25 MB limit.',
              correlationId: 'corr-server',
              retryable: false,
            },
          },
        },
        {
          kind: 'json',
          status: 415,
          body: {
            error: {
              code: 'unsupported_media_type',
              message: 'Unsupported audio MIME type.',
              correlationId: 'corr-server',
              retryable: false,
            },
          },
        },
        {
          kind: 'json',
          status: 422,
          body: {
            error: {
              code: 'validation_error',
              message: 'Malformed upload request.',
              correlationId: 'corr-server',
              retryable: false,
            },
          },
        },
      ],
    });
    await page.goto('/consultations/new/record');
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'empty');

    await uploadWav(page, 'long.wav', WAV_601S);
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'error');
    await expect(page.locator('main').getByRole('alert')).toContainText('longer than 10 minutes');

    const cases: Array<{ message: RegExp }> = [
      { message: /larger than 25 MB/ },
      { message: /MP3, M4A, WAV, or WebM/ },
      { message: /couldn't read that file/ },
    ];
    for (const entry of cases) {
      await page.getByRole('button', { name: 'Try again' }).click();
      await expect(page.locator('main')).toHaveAttribute('data-record-state', 'empty');
      await uploadWav(page, 'visit.wav', WAV_4S);
      await expect(page.locator('main')).toHaveAttribute('data-record-state', 'error');
      await expect(page.locator('main').getByRole('alert')).toContainText(entry.message);
      await expect(page.getByLabel('Upload an audio file')).toBeEnabled();
    }
  });

  test('explains microphone denial and still offers the upload path', async ({ page }) => {
    await seedApprovedFlow(page);
    await installFakeMedia(page);
    await mockRecordApi(page);
    await page.goto('/consultations/new/record');
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'empty');

    await page.evaluate(() => {
      (window as unknown as { __denyMic?: boolean }).__denyMic = true;
    });
    await page.getByRole('button', { name: 'Start recording' }).click();

    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'error');
    await expect(page.locator('main').getByRole('alert')).toContainText(
      'allow microphone access',
    );
    await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible();
    await expect(page.getByLabel('Upload an audio file')).toBeEnabled();

    await uploadWav(page, 'visit.wav', WAV_4S);
    await expect(page).toHaveURL(CHAT_ROUTE);
  });

  test('pauses on app switch and offline, then resumes when the patient returns', async ({
    page,
  }) => {
    await seedApprovedFlow(page);
    await installFakeMedia(page);
    await installClock(page);
    await mockRecordApi(page);
    await page.goto('/consultations/new/record');
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'empty');

    await startRecording(page);
    await page.evaluate(() => {
      Object.defineProperty(document, 'visibilityState', {
        configurable: true,
        get: () => 'hidden',
      });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'paused');
    await expect(page.getByRole('status')).toHaveText('Paused');

    await page.evaluate(() => {
      Object.defineProperty(document, 'visibilityState', {
        configurable: true,
        get: () => 'visible',
      });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'recording');

    await setBrowserOnline(page, false);
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'offline');
    await expect(page.getByText(/Recording is paused until you're back online/)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Resume' })).toBeDisabled();
    await expect(page.getByRole('button', { name: 'Stop & explain' })).toBeEnabled();

    await setBrowserOnline(page, true);
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'recording');
  });

  test('holds an offline upload and retries it when the connection returns', async ({ page }) => {
    await seedApprovedFlow(page);
    await mockRecordApi(page);
    await page.goto('/consultations/new/record');
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'empty');

    await setBrowserOnline(page, false);
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'offline');
    await uploadWav(page, 'visit.wav', WAV_4S);
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'offline');
    await expect(page.getByText(/It will retry when you're back online/)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retry upload' })).toBeDisabled();

    await setBrowserOnline(page, true);
    await expect(page).toHaveURL(CHAT_ROUTE);
  });

  test('offers manual retry after a network failure during upload', async ({ page }) => {
    await seedApprovedFlow(page);
    const api = await mockRecordApi(page, {
      uploadReplies: [
        { kind: 'network' },
        { kind: 'json', status: 201, body: { recording: clientRecording() } },
      ],
    });
    await page.goto('/consultations/new/record');
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'empty');

    await uploadWav(page, 'visit.wav', WAV_4S);
    await expect(page.locator('main')).toHaveAttribute('data-record-state', 'offline');
    await expect(page.getByRole('button', { name: 'Retry upload' })).toBeEnabled();

    await page.getByRole('button', { name: 'Retry upload' }).click();
    await expect(page).toHaveURL(CHAT_ROUTE);
    expect(api.calls.filter((call) => call.method === 'POST')).toHaveLength(2);
  });
});
