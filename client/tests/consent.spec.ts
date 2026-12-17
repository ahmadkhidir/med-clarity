import { expect, test, type Page, type Route } from '@playwright/test';

/**
 * Consent screen journeys and states (screen 02-consent, FEAT-001, C-004, C-008-C-010).
 * Every API response is mocked deterministically; no live network request is made.
 */

const API_PATTERN = /^http:\/\/(localhost|127\.0\.0\.1):8000\/consultations\//;
const ACCESS_TOKEN = 'signed-token-playwright';
const CONSULTATION_ID = 'consult-playwright';
const RECORD_ROUTE = '/consultations/new/record';

const consultation = {
  id: CONSULTATION_ID,
  status: 'consent_pending',
  createdAt: '2026-12-15T10:00:00Z',
  updatedAt: '2026-12-15T10:00:00Z',
  followUpDate: null,
  retentionExpiresAt: '2026-12-29T10:00:00Z',
};

function consentRecord(overrides: Record<string, unknown> = {}) {
  return {
    id: 'consent-playwright',
    consultationId: CONSULTATION_ID,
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

const awaitingPatientRecord = consentRecord();
const awaitingClinicianRecord = consentRecord({
  patientConsented: true,
  patientConsentedAt: '2026-12-15T10:00:00Z',
});

type ApiReply =
  | { kind: 'json'; status: number; body: unknown }
  | { kind: 'network' }
  | { kind: 'delay'; ms: number; status: number; body: unknown };

interface ConsentApiMockOptions {
  initialConsent?: ReturnType<typeof consentRecord> | null;
  startReplies?: ApiReply[];
  consentReplies?: ApiReply[];
  patientReplies?: ApiReply[];
  clinicianReplies?: ApiReply[];
}

interface RecordedCall {
  method: string;
  path: string;
  headers: Record<string, string>;
  body: unknown;
}

async function mockConsentApi(page: Page, options: ConsentApiMockOptions = {}) {
  const state = {
    consent: options.initialConsent ?? null,
    calls: [] as RecordedCall[],
  };
  const queues: Record<'start' | 'consent' | 'patient' | 'clinician', ApiReply[]> = {
    start: [...(options.startReplies ?? [])],
    consent: [...(options.consentReplies ?? [])],
    patient: [...(options.patientReplies ?? [])],
    clinician: [...(options.clinicianReplies ?? [])],
  };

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
          'authorization, content-type, x-correlation-id, x-session-key',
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
          sessionKey: 'session-key-playwright',
          ...body,
          updatedAt: '2026-12-15T10:00:00Z',
        });
        return;
      }
      await fulfillJson(404, {
        error: { code: 'not_found', message: 'Not found.', correlationId: 'corr-consent' },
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
        'authorization, content-type, x-correlation-id, x-session-key',
    };

    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: corsHeaders });
      return;
    }

    const body = request.postData() ? (JSON.parse(request.postData() ?? '{}') as unknown) : null;
    state.calls.push({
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

    const nextReply = async (queueKey: keyof typeof queues): Promise<ApiReply | null> => {
      const queue = queues[queueKey];
      if (queue.length === 0) return null;
      const reply = queue.shift() as ApiReply;
      if (reply.kind === 'delay') {
        await new Promise((resolve) => setTimeout(resolve, reply.ms));
      }
      return reply;
    };

    if (url.pathname === '/consultations/start' && request.method() === 'POST') {
      const queued = await nextReply('start');
      if (queued) {
        if (queued.kind === 'network') {
          await route.abort('internetdisconnected');
          return;
        }
        await fulfillJson(queued.status, queued.body);
        return;
      }
      await fulfillJson(201, { consultation, accessToken: ACCESS_TOKEN });
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/consent` &&
      request.method() === 'GET'
    ) {
      const queued = await nextReply('consent');
      if (queued) {
        if (queued.kind === 'network') {
          await route.abort('internetdisconnected');
          return;
        }
        await fulfillJson(queued.status, queued.body);
        return;
      }
      await fulfillJson(200, { consent: state.consent });
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/consent/patient` &&
      request.method() === 'POST'
    ) {
      const queued = await nextReply('patient');
      if (queued) {
        if (queued.kind === 'network') {
          await route.abort('internetdisconnected');
          return;
        }
        await fulfillJson(queued.status, queued.body);
        return;
      }
      const saved = consentRecord({
        patientConsented: true,
        patientConsentedAt: '2026-12-15T10:00:00Z',
      });
      state.consent = saved;
      await fulfillJson(200, saved);
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/consent/clinician` &&
      request.method() === 'POST'
    ) {
      const queued = await nextReply('clinician');
      if (queued) {
        if (queued.kind === 'network') {
          await route.abort('internetdisconnected');
          return;
        }
        await fulfillJson(queued.status, queued.body);
        return;
      }
      const input = body as { approved: boolean; method: 'screen' | 'spoken' };
      const saved = input.approved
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
      state.consent = saved;
      await fulfillJson(200, saved);
      return;
    }

    await route.abort('failed');
  });

  return state;
}

async function expectNoHorizontalOverflow(page: Page) {
  const hasOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(hasOverflow).toBe(false);
}

const CONSENT_SUMMARY_SNIPPETS = [
  'What is recorded:',
  'Only the spoken consultation (up to 10 minutes)',
  'Who can see it:',
  'Clinicians and clinics do not receive a copy.',
  'Retention & deletion:',
  'Audio is kept for 24 hours and the transcript for 14 days.',
  'Right to decline:',
  'Your clinician can say no at any time, and no recording will start.',
  'What you can say to your doctor',
];

test.describe('Consent screen (screen 02-consent, FEAT-001)', () => {
  test('loads a new consultation, renders the summary and unlocks clinician controls after patient consent', async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on('console', (message) => {
      if (message.type() === 'error') errors.push(message.text());
    });
    page.on('pageerror', (error) => errors.push(error.message));

    const api = await mockConsentApi(page, { initialConsent: null });
    await page.goto('/consultations/new/consent');

    await expect(
      page.getByRole('heading', { level: 1, name: 'Consent before recording' }),
    ).toBeVisible();
    for (const snippet of CONSENT_SUMMARY_SNIPPETS) {
      await expect(page.getByText(snippet, { exact: false }).first()).toBeVisible();
    }
    await expectNoHorizontalOverflow(page);

    const checkbox = page.getByRole('checkbox', {
      name: 'I agree to record this consultation for my own understanding.',
    });
    const approve = page.getByRole('button', { name: 'Clinician approves recording' });
    const decline = page.getByRole('button', { name: 'Clinician declines' });
    await expect(checkbox).toBeVisible();
    await expect(checkbox).not.toBeChecked();
    await expect(approve).toBeDisabled();
    await expect(decline).toBeDisabled();
    await expect(page.getByRole('link', { name: 'Back to Welcome' })).toHaveAttribute('href', '/');

    await expect(page.locator('main')).toHaveAttribute('data-consent-state', 'empty');

    expect(api.calls).toHaveLength(2);
    const startCall = api.calls.find((call) => call.path === '/consultations/start');
    const getConsentCall = api.calls.find((call) => call.path.endsWith('/consent'));
    expect(startCall?.method).toBe('POST');
    expect(startCall?.headers['x-session-key']).toBeTruthy();
    expect(getConsentCall?.headers.authorization).toBe(`Bearer ${ACCESS_TOKEN}`);
    expect(getConsentCall?.headers['x-session-key']).toBe(startCall?.headers['x-session-key']);

    const stored = await page.evaluate(() => ({
      sessionKey: localStorage.getItem('medclarity.sessionKey'),
      flow: sessionStorage.getItem('medclarity.consultationFlow'),
    }));
    expect(stored.sessionKey).toBe(startCall?.headers['x-session-key']);
    expect(JSON.parse(stored.flow ?? '{}')).toEqual({
      consultationId: CONSULTATION_ID,
      accessToken: ACCESS_TOKEN,
    });

    await checkbox.click();
    await expect(approve).toBeEnabled();
    await expect(decline).toBeEnabled();
    await expect(checkbox).toBeChecked();
    await expect(checkbox).toBeDisabled();
    await expect(page.locator('main')).toHaveAttribute(
      'data-consent-state',
      'awaiting_clinician',
    );

    const patientCall = api.calls.find((call) => call.path.endsWith('/consent/patient'));
    expect(patientCall?.headers.authorization).toBe(`Bearer ${ACCESS_TOKEN}`);
    expect(patientCall?.body).toBeNull();
    expect(errors).toEqual([]);
  });

  test('renders the Loading skeleton before the Empty state resolves', async ({ page }) => {
    const api = await mockConsentApi(page, {
      initialConsent: null,
      startReplies: [
        {
          kind: 'delay',
          ms: 2000,
          status: 201,
          body: { consultation, accessToken: ACCESS_TOKEN },
        },
      ],
    });
    await page.goto('/consultations/new/consent');

    await expect(page.locator('main')).toHaveAttribute('data-consent-state', 'loading');
    await expect(page.locator('main')).toHaveAttribute('aria-busy', 'true');
    await expect(page.getByText('Loading consent')).toBeAttached();

    await expect(
      page.getByRole('checkbox', {
        name: 'I agree to record this consultation for my own understanding.',
      }),
    ).toBeVisible();
    await expect(page.locator('main')).toHaveAttribute('data-consent-state', 'empty');
    expect(api.calls.filter((call) => call.path === '/consultations/start')).toHaveLength(1);
  });

  test('renders the Awaiting patient state with disabled clinician controls', async ({ page }) => {
    await mockConsentApi(page, { initialConsent: awaitingPatientRecord });
    await page.goto('/consultations/new/consent');

    const checkbox = page.getByRole('checkbox', {
      name: 'I agree to record this consultation for my own understanding.',
    });
    await expect(checkbox).toBeVisible();
    await expect(page.locator('main')).toHaveAttribute('data-consent-state', 'awaiting_patient');
    await expect(page.getByRole('button', { name: 'Clinician approves recording' })).toBeDisabled();
    await expect(page.getByRole('button', { name: 'Clinician declines' })).toBeDisabled();
  });

  test('captures spoken clinician approval and opens Record after brief confirmation', async ({
    page,
  }) => {
    const api = await mockConsentApi(page, { initialConsent: awaitingClinicianRecord });
    await page.goto('/consultations/new/consent');

    const approve = page.getByRole('button', { name: 'Clinician approves recording' });
    await expect(approve).toBeEnabled();
    await page.getByRole('radio', { name: 'They said it out loud' }).check();
    await approve.click();

    await expect(page.getByText('Both parties approved. Opening the recorder…')).toBeVisible();
    await expect(page.locator('main')).toHaveAttribute('data-consent-state', 'approved');

    const clinicianCall = api.calls.find((call) => call.path.endsWith('/consent/clinician'));
    expect(clinicianCall?.body).toEqual({ approved: true, method: 'spoken' });
    expect(api.calls.some((call) => call.path.includes('/recording'))).toBe(false);

    await expect(page).toHaveURL(RECORD_ROUTE, { timeout: 3000 });
  });

  test('captures on-screen clinician approval with the screen method', async ({ page }) => {
    const api = await mockConsentApi(page, { initialConsent: awaitingClinicianRecord });
    await page.goto('/consultations/new/consent');

    const approve = page.getByRole('button', { name: 'Clinician approves recording' });
    await expect(approve).toBeEnabled();
    await approve.click();

    await expect(page.getByText('Both parties approved. Opening the recorder…')).toBeVisible();
    const clinicianCall = api.calls.find((call) => call.path.endsWith('/consent/clinician'));
    expect(clinicianCall?.body).toEqual({ approved: true, method: 'screen' });
    await expect(page).toHaveURL(RECORD_ROUTE, { timeout: 3000 });
  });

  test('records clinician decline, blocks recording and returns to Welcome', async ({ page }) => {
    const api = await mockConsentApi(page, { initialConsent: awaitingClinicianRecord });
    await page.goto('/consultations/new/consent');

    const decline = page.getByRole('button', { name: 'Clinician declines' });
    await expect(decline).toBeEnabled();
    await expectNoHorizontalOverflow(page);
    await decline.click();

    await expect(
      page.getByText('Recording is blocked because the clinician declined. No audio was recorded.'),
    ).toBeVisible();
    await expect(page.locator('main')).toHaveAttribute('data-consent-state', 'declined');
    expect(
      api.calls.find((call) => call.path.endsWith('/consent/clinician'))?.body,
    ).toEqual({ approved: false, method: 'screen' });
    await expect(
      page.getByRole('button', { name: 'Clinician approves recording' }),
    ).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Return to Welcome' })).toHaveAttribute('href', '/');
    await expect(page).toHaveURL('/consultations/new/consent');

    await page.getByRole('link', { name: 'Return to Welcome' }).click();
    await expect(page).toHaveURL('/');
  });

  test('shows the Error state with retry when saving consent fails', async ({ page }) => {
    const api = await mockConsentApi(page, {
      initialConsent: null,
      patientReplies: [
        {
          kind: 'json',
          status: 500,
          body: {
            error: {
              code: 'internal_error',
              message: 'Unexpected server error.',
              correlationId: 'corr-server',
              retryable: true,
            },
          },
        },
      ],
    });
    await page.goto('/consultations/new/consent');

    const checkbox = page.getByRole('checkbox', {
      name: 'I agree to record this consultation for my own understanding.',
    });
    await expect(checkbox).toBeVisible();
    await checkbox.click();

    await expect(
      page.getByText("We couldn't save your consent. Nothing was recorded. Try again."),
    ).toBeVisible();
    await expect(page.locator('main')).toHaveAttribute('data-consent-state', 'error');
    await expect(page.getByRole('button', { name: 'Clinician approves recording' })).toBeDisabled();

    await page.getByRole('button', { name: 'Try again' }).click();
    await expect(page.getByRole('button', { name: 'Clinician approves recording' })).toBeEnabled();
    await expect(page.locator('main')).toHaveAttribute(
      'data-consent-state',
      'awaiting_clinician',
    );
    expect(api.calls.filter((call) => call.path.endsWith('/consent/patient'))).toHaveLength(2);
  });

  test('shows the Offline state when the connection drops during save and retries', async ({
    page,
  }) => {
    await mockConsentApi(page, {
      initialConsent: null,
      patientReplies: [{ kind: 'network' }],
    });
    await page.goto('/consultations/new/consent');

    const checkbox = page.getByRole('checkbox', {
      name: 'I agree to record this consultation for my own understanding.',
    });
    await checkbox.click();

    await expect(
      page.getByText(
        "You're offline. Consent can't be saved until you're back online. Nothing is recording.",
      ),
    ).toBeVisible();
    await expect(page.locator('main')).toHaveAttribute('data-consent-state', 'offline');
    await expect(page.getByRole('button', { name: 'Clinician approves recording' })).toBeDisabled();

    await page.getByRole('button', { name: 'Try again' }).click();
    await expect(page.getByRole('button', { name: 'Clinician approves recording' })).toBeEnabled();
    await expect(page.locator('main')).toHaveAttribute(
      'data-consent-state',
      'awaiting_clinician',
    );
  });

  test('plays the consent summary aloud only after a tap and toggles pause', async ({ page }) => {
    await page.addInitScript(() => {
      const target = window as unknown as {
        __spoken: string[];
        __cancelled: number;
        SpeechSynthesisUtterance: new (text: string) => {
          text: string;
          lang: string;
          onend: (() => void) | null;
          onerror: (() => void) | null;
        };
        speechSynthesis: { speak: (utterance: unknown) => void; cancel: () => void };
      };
      target.__spoken = [];
      target.__cancelled = 0;
      class FakeUtterance {
        text: string;
        lang = '';
        onend: (() => void) | null = null;
        onerror: (() => void) | null = null;

        constructor(text: string) {
          this.text = text;
        }
      }
      Object.defineProperty(window, 'SpeechSynthesisUtterance', {
        configurable: true,
        value: FakeUtterance,
      });
      Object.defineProperty(window, 'speechSynthesis', {
        configurable: true,
        value: {
          speak(utterance: unknown) {
            target.__spoken.push((utterance as FakeUtterance).text);
          },
          cancel() {
            target.__cancelled += 1;
          },
        },
      });
    });

    await mockConsentApi(page, { initialConsent: null });
    await page.goto('/consultations/new/consent');
    await expect(
      page.getByRole('heading', { level: 1, name: 'Consent before recording' }),
    ).toBeVisible();

    expect(await page.evaluate(() => (window as unknown as { __spoken: string[] }).__spoken)).toEqual(
      [],
    );

    await page.getByRole('button', { name: 'Play consent summary for clinician' }).click();
    const spoken = await page.evaluate(
      () => (window as unknown as { __spoken: string[] }).__spoken,
    );
    expect(spoken).toHaveLength(1);
    expect(spoken[0]).toContain('Consent before recording');
    expect(spoken[0]).toContain('What is recorded:');
    expect(spoken[0]).toContain('Retention & deletion:');

    const pause = page.getByRole('button', { name: 'Pause consent summary' });
    await expect(pause).toBeVisible();
    await pause.click();
    await expect(
      page.getByRole('button', { name: 'Play consent summary for clinician' }),
    ).toBeVisible();
    expect(
      await page.evaluate(() => (window as unknown as { __cancelled: number }).__cancelled),
    ).toBeGreaterThan(0);
  });

  test('shows a graceful unavailable message when speech synthesis is missing', async ({ page }) => {
    await page.addInitScript(() => {
      Object.defineProperty(window, 'speechSynthesis', {
        configurable: true,
        value: undefined,
      });
      Object.defineProperty(window, 'SpeechSynthesisUtterance', {
        configurable: true,
        value: undefined,
      });
    });
    await mockConsentApi(page, { initialConsent: null });
    await page.goto('/consultations/new/consent');

    const play = page.getByRole('button', { name: 'Play consent summary for clinician' });
    await expect(play).toBeVisible();
    await expect(
      page.getByText(
        "Reading aloud isn't available on this browser. You can read the consent summary on screen instead.",
      ),
    ).toBeVisible();

    await play.click();
    await expect(
      page.getByText(
        "Reading aloud isn't available on this browser. You can read the consent summary on screen instead.",
      ),
    ).toBeVisible();
    await expect(
      page.getByText('Audio is kept for 24 hours and the transcript for 14 days.', {
        exact: false,
      }),
    ).toBeVisible();
  });

  test('Back to Welcome returns to the Welcome route', async ({ page }) => {
    await mockConsentApi(page, { initialConsent: null });
    await page.goto('/consultations/new/consent');

    await expect(
      page.getByRole('checkbox', {
        name: 'I agree to record this consultation for my own understanding.',
      }),
    ).toBeVisible();
    await page.getByRole('link', { name: 'Back to Welcome' }).click();
    await expect(page).toHaveURL('/');
    await expect(
      page.getByRole('heading', { level: 1, name: 'Know what your doctor said.' }),
    ).toBeVisible();
  });
});
