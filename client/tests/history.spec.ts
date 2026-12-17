import { expect, test, type Page, type Route } from '@playwright/test';

/**
 * History screen journeys and states (screen 05-history, FEAT-011, C-005, C-006, C-007).
 * Every API response is mocked deterministically; no live network request is made. The four
 * Playwright projects render the screen at Mobile, Phablet, Tablet, and Desktop.
 */

const API_PATTERN = /^http:\/\/(localhost|127\.0\.0\.1):8000\//;
const SESSION_KEY = 'session-key-playwright';
const CONSULTATION_ID = 'consult-history';

interface ListRowBody {
  id: string;
  status: string;
  createdAt: string;
  followUpDate: string | null;
  retentionExpiresAt: string;
  medicines: string[];
}

interface RecordedCall {
  method: string;
  path: string;
  headers: Record<string, string>;
}

interface HistoryMockOptions {
  consultations?: ListRowBody[];
  listFailures?: number;
  listDelayMs?: number;
  deleteFailures?: number;
}

function errorBody(code: string, message: string) {
  return { error: { code, message, correlationId: 'corr-history' } };
}

async function mockHistoryApi(page: Page, options: HistoryMockOptions = {}) {
  const state = {
    consultations: options.consultations ?? [],
    listFailures: options.listFailures ?? 0,
    deleteFailures: options.deleteFailures ?? 0,
    calls: [] as RecordedCall[],
  };

  await page.route(/^https?:\/\/(?!localhost|127\.0\.0\.1)/, (route) => route.abort());

  await page.route(API_PATTERN, async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const corsHeaders = {
      'access-control-allow-origin': '*',
      'access-control-allow-methods': 'GET, DELETE, OPTIONS',
      'access-control-allow-headers':
        'authorization, content-type, x-correlation-id, x-session-key',
      'access-control-expose-headers': 'content-type',
    };

    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: corsHeaders });
      return;
    }

    state.calls.push({ method: request.method(), path: url.pathname, headers: request.headers() });

    const fulfillJson = async (status: number, payload: unknown) => {
      await route.fulfill({
        status,
        headers: { ...corsHeaders, 'content-type': 'application/json' },
        body: JSON.stringify(payload),
      });
    };

    // C-005 list consultations for the session key.
    if (url.pathname === '/consultations' && request.method() === 'GET') {
      if (options.listDelayMs) {
        await new Promise((resolve) => setTimeout(resolve, options.listDelayMs));
      }
      if (state.listFailures > 0) {
        state.listFailures -= 1;
        await fulfillJson(500, errorBody('server_error', 'List failed.'));
        return;
      }
      await fulfillJson(200, { consultations: state.consultations });
      return;
    }

    // C-007 delete consultation content (session authorization from History).
    const deleteMatch = url.pathname.match(/^\/consultations\/([^/]+)\/content$/);
    if (deleteMatch && request.method() === 'DELETE') {
      if (state.deleteFailures > 0) {
        state.deleteFailures -= 1;
        await fulfillJson(500, errorBody('server_error', 'Delete failed.'));
        return;
      }
      const row = state.consultations.find((entry) => entry.id === deleteMatch[1]);
      state.consultations = state.consultations.filter((entry) => entry.id !== deleteMatch[1]);
      await fulfillJson(200, {
        id: row?.id ?? deleteMatch[1],
        status: 'deleted',
        createdAt: row?.createdAt ?? '2026-12-14T10:00:00Z',
        updatedAt: '2026-12-15T10:00:00Z',
        followUpDate: row?.followUpDate ?? null,
        retentionExpiresAt: row?.retentionExpiresAt ?? '2026-12-28T10:00:00Z',
      });
      return;
    }

    // Minimal Consultation Chat reads for the restore journey (C-006, C-013, C-015, C-017).
    if (url.pathname === `/consultations/${CONSULTATION_ID}` && request.method() === 'GET') {
      await fulfillJson(200, {
        id: CONSULTATION_ID,
        status: 'ready',
        createdAt: '2026-12-14T10:00:00Z',
        updatedAt: '2026-12-14T10:05:00Z',
        followUpDate: '2026-12-28',
        retentionExpiresAt: '2026-12-28T10:00:00Z',
      });
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/recording/status` &&
      request.method() === 'GET'
    ) {
      await fulfillJson(200, {
        recording: {
          id: 'recording-history',
          status: 'transcribed',
          durationSeconds: 372,
          mimeType: 'audio/webm',
          sizeBytes: 2048,
          rejectionReason: null,
          uploadedAt: '2026-12-14T10:00:00Z',
          expiresAt: '2026-12-15T10:00:00Z',
        },
      });
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/transcript` &&
      request.method() === 'GET'
    ) {
      await fulfillJson(200, {
        segments: [
          {
            id: 'seg-1',
            consultationId: CONSULTATION_ID,
            recordingId: 'recording-history',
            speaker: 'clinician',
            startSeconds: 42,
            endSeconds: 55,
            text: 'Take one tablet after breakfast.',
            confidence: 0.91,
            unclear: false,
            createdAt: '2026-12-14T10:05:00Z',
          },
        ],
      });
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/summary` &&
      request.method() === 'GET'
    ) {
      await fulfillJson(200, {
        summary: {
          id: 'summary-history',
          consultationId: CONSULTATION_ID,
          status: 'ready',
          createdAt: '2026-12-14T10:06:00Z',
          updatedAt: '2026-12-14T10:06:00Z',
        },
        items: [],
      });
      return;
    }
    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/conversation` &&
      request.method() === 'GET'
    ) {
      await fulfillJson(200, { messages: [] });
      return;
    }

    await fulfillJson(404, errorBody('not_found', 'Not mocked.'));
  });

  return state;
}

async function seedSessionKey(page: Page): Promise<void> {
  await page.addInitScript((sessionKey) => {
    localStorage.setItem('medclarity.sessionKey', sessionKey);
  }, SESSION_KEY);
}

const readyRow: ListRowBody = {
  id: CONSULTATION_ID,
  status: 'ready',
  createdAt: '2026-12-14T10:00:00Z',
  followUpDate: '2026-12-28',
  retentionExpiresAt: '2026-12-28T10:00:00Z',
  medicines: ['Amlodipine 5 mg', 'Metformin 500 mg'],
};

const processingRow: ListRowBody = {
  id: 'consult-processing',
  status: 'processing',
  createdAt: '2026-12-15T10:00:00Z',
  followUpDate: null,
  retentionExpiresAt: '2026-12-29T10:00:00Z',
  medicines: [],
};

test.describe('History screen (screen 05-history)', () => {
  test('lists consultations newest-first with medicines, follow-up, processing, retention, and Back', async ({
    page,
  }) => {
    await seedSessionKey(page);
    const state = await mockHistoryApi(page, { consultations: [processingRow, readyRow] });

    await page.goto('/consultations');

    await expect(page.getByRole('heading', { level: 1, name: 'Past consultations' })).toBeVisible();
    await expect(page.getByText('Processing')).toBeVisible();
    await expect(page.getByText('No medicine was mentioned.')).toBeVisible();

    const headings = page.getByRole('heading', { level: 2 });
    await expect(headings.nth(0)).toHaveText('15 Dec 2026');
    await expect(headings.nth(1)).toHaveText('14 Dec 2026');

    await expect(page.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeVisible();
    await expect(page.getByText('Follow-up: 28 Dec 2026')).toBeVisible();
    await expect(page.getByText('No follow-up date')).toBeVisible();
    await expect(
      page.getByText(
        'Consultations are automatically deleted after 14 days. Audio recordings are removed after 24 hours.',
      ),
    ).toBeVisible();

    const openLinks = page.getByRole('link', { name: 'Open consultation' });
    await expect(openLinks.nth(1)).toHaveAttribute(
      'href',
      `/consultations/${CONSULTATION_ID}?from=history`,
    );
    await expect(page.getByRole('link', { name: 'Back to Welcome' })).toHaveAttribute('href', '/');

    const listCall = state.calls.find((call) => call.path === '/consultations');
    expect(listCall?.headers['x-session-key']).toBe(SESSION_KEY);
  });

  test('shows skeleton rows while the list loads', async ({ page }) => {
    await seedSessionKey(page);
    await mockHistoryApi(page, { consultations: [readyRow], listDelayMs: 800 });

    await page.goto('/consultations');
    await expect(page.locator('main')).toHaveAttribute('data-history-state', 'loading');
    await expect(
      page.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg'),
    ).toBeVisible();
  });

  test('shows the empty state with illustration, headline, and Start a consultation', async ({
    page,
  }) => {
    await seedSessionKey(page);
    await mockHistoryApi(page, { consultations: [] });

    await page.goto('/consultations');

    await expect(page.getByAltText('No saved consultations yet')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'No saved consultations' })).toBeVisible();
    await expect(
      page.getByText(
        'When you record a consultation, your summary and transcript will appear here.',
      ),
    ).toBeVisible();
    await expect(page.getByRole('link', { name: 'Start a consultation' })).toHaveAttribute(
      'href',
      '/',
    );
  });

  test('shows an inline error with retry and loads on retry', async ({ page }) => {
    await seedSessionKey(page);
    await mockHistoryApi(page, { consultations: [readyRow], listFailures: 1 });

    await page.goto('/consultations');

    await expect(page.getByText("We couldn't load your past consultations")).toBeVisible();
    await expect(page.getByRole('link', { name: 'Open consultation' })).toHaveCount(0);

    await page.getByRole('button', { name: 'Try again' }).click();
    await expect(page.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeVisible();
  });

  test('shows the offline banner with no rows and retry, then reloads on reconnect', async ({
    page,
  }) => {
    await seedSessionKey(page);
    await mockHistoryApi(page, { consultations: [readyRow] });

    await page.goto('/consultations');
    await expect(page.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeVisible();

    // Connectivity events drive the offline state, as in the Consultation Chat specs;
    // blocking the network outright would also block the dev server navigation itself.
    await page.evaluate(() => {
      Object.defineProperty(window.navigator, 'onLine', { configurable: true, get: () => false });
      window.dispatchEvent(new Event('offline'));
    });
    await expect(page.getByText("You're offline")).toBeVisible();
    await expect(page.getByRole('button', { name: 'Try again' })).toBeDisabled();
    await expect(page.getByRole('link', { name: 'Open consultation' })).toHaveCount(0);

    await page.evaluate(() => {
      Object.defineProperty(window.navigator, 'onLine', { configurable: true, get: () => true });
      window.dispatchEvent(new Event('online'));
    });
    await expect(page.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeVisible();
  });

  test('cancelling deletion keeps the consultation', async ({ page }) => {
    await seedSessionKey(page);
    const state = await mockHistoryApi(page, { consultations: [readyRow] });

    await page.goto('/consultations');
    await page.getByRole('button', { name: /Delete consultation/ }).click();

    await expect(page.getByRole('heading', { name: 'Delete this consultation?' })).toBeVisible();
    await page.getByRole('button', { name: 'Cancel' }).click();

    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeVisible();
    expect(state.calls.some((call) => call.method === 'DELETE')).toBe(false);
  });

  test('confirmed deletion removes the row and shows the deleted notice', async ({ page }) => {
    await seedSessionKey(page);
    const state = await mockHistoryApi(page, { consultations: [processingRow, readyRow] });

    await page.goto('/consultations');
    await page.getByRole('button', { name: /Delete consultation 14 Dec 2026/ }).click();
    await page.getByRole('button', { name: 'Delete', exact: true }).click();

    await expect(page.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toHaveCount(0);
    await expect(
      page.getByText('Consultation deleted. Audio and transcript are removed within 24 hours.'),
    ).toBeVisible();

    const deleteCall = state.calls.find((call) => call.method === 'DELETE');
    expect(deleteCall?.path).toBe(`/consultations/${CONSULTATION_ID}/content`);
    expect(deleteCall?.headers['x-session-key']).toBe(SESSION_KEY);
    expect(deleteCall?.headers.authorization).toBeUndefined();
  });

  test('failed deletion keeps the row with an inline error and retry', async ({ page }) => {
    await seedSessionKey(page);
    await mockHistoryApi(page, { consultations: [readyRow], deleteFailures: 1 });

    await page.goto('/consultations');
    await page.getByRole('button', { name: /Delete consultation/ }).click();
    await page.getByRole('button', { name: 'Delete', exact: true }).click();

    await expect(
      page.getByText("We couldn't delete this consultation. Check your connection and try again."),
    ).toBeVisible();
    await expect(page.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeVisible();

    await page.getByRole('button', { name: 'Try again' }).click();
    await expect(page.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toHaveCount(0);
    await expect(
      page.getByText('Consultation deleted. Audio and transcript are removed within 24 hours.'),
    ).toBeVisible();
  });

  test('opening a row restores the consultation chat through same-session authorization', async ({
    page,
  }) => {
    await seedSessionKey(page);
    // No consultation flow is seeded in sessionStorage: restore must not need the tab token.
    const state = await mockHistoryApi(page, { consultations: [readyRow] });

    await page.goto('/consultations');
    await page.getByRole('link', { name: 'Open consultation' }).click();

    await expect(page).toHaveURL(new RegExp(`/consultations/${CONSULTATION_ID}\\?from=history$`));
    await expect(
      page.getByText('No clinician instructions were found in this recording.'),
    ).toBeVisible();

    const chatCall = state.calls.find(
      (call) => call.method === 'GET' && call.path === `/consultations/${CONSULTATION_ID}`,
    );
    expect(chatCall?.headers['x-session-key']).toBe(SESSION_KEY);
    expect(chatCall?.headers.authorization).toBeUndefined();
  });
});