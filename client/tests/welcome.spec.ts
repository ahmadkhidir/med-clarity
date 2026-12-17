import { expect, test, type Page, type Route } from '@playwright/test';

/**
 * Welcome screen journeys and states (screen 01-welcome, FEAT-001, FEAT-012, C-002, C-003).
 * Every preferences response is mocked deterministically; no live network request is made.
 * The four Playwright projects render the screen at Mobile, Phablet, Tablet, and Desktop.
 */

const API_PATTERN = /^http:\/\/(localhost|127\.0\.0\.1):8000\//;

interface PreferenceBody {
  language: string;
  textSize: string;
  highContrast: boolean;
  autoplay: boolean;
  reduceMotion: boolean;
}

interface RecordedCall {
  method: string;
  path: string;
  body: PreferenceBody | null;
}

interface WelcomeMockOptions {
  initialPreference?: PreferenceBody | null;
  getFailures?: number;
  saveFailures?: number;
  getDelayMs?: number;
}

async function mockPreferencesApi(page: Page, options: WelcomeMockOptions = {}) {
  const state = {
    preference: options.initialPreference ?? null,
    getFailures: options.getFailures ?? 0,
    saveFailures: options.saveFailures ?? 0,
    calls: [] as RecordedCall[],
  };

  await page.route(/^https?:\/\/(?!localhost|127\.0\.0\.1)/, (route) => route.abort());

  await page.route(API_PATTERN, async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const corsHeaders = {
      'access-control-allow-origin': '*',
      'access-control-allow-methods': 'GET, PUT, OPTIONS',
      'access-control-allow-headers': 'content-type, x-correlation-id, x-session-key',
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

    const errorBody = {
      error: { code: 'server_error', message: 'Preferences failed.', correlationId: 'corr-welcome' },
    };

    if (url.pathname === '/preferences' && request.method() === 'GET') {
      state.calls.push({ method: 'GET', path: url.pathname, body: null });
      if (options.getDelayMs) {
        await new Promise((resolve) => setTimeout(resolve, options.getDelayMs));
      }
      if (state.getFailures > 0) {
        state.getFailures -= 1;
        await fulfillJson(500, errorBody);
        return;
      }
      const preference = state.preference
        ? {
            id: 'pref-playwright',
            sessionKey: 'session-key-playwright',
            ...state.preference,
            updatedAt: '2026-12-15T10:00:00Z',
          }
        : null;
      await fulfillJson(200, { preference });
      return;
    }

    if (url.pathname === '/preferences/current' && request.method() === 'PUT') {
      const body = JSON.parse(request.postData() ?? '{}') as PreferenceBody;
      state.calls.push({ method: 'PUT', path: url.pathname, body });
      if (state.saveFailures > 0) {
        state.saveFailures -= 1;
        await fulfillJson(500, errorBody);
        return;
      }
      state.preference = body;
      await fulfillJson(200, {
        id: 'pref-playwright',
        sessionKey: 'session-key-playwright',
        ...body,
        updatedAt: '2026-12-15T10:00:00Z',
      });
      return;
    }

    await fulfillJson(404, errorBody);
  });

  return state;
}

const returningPreference: PreferenceBody = {
  language: 'yo',
  textSize: 'large',
  highContrast: true,
  autoplay: false,
  reduceMotion: false,
};

test.describe('Welcome screen (screen 01-welcome)', () => {
  test('first visit shows the illustration, promise, boundary, language, and Start', async ({
    page,
  }) => {
    const state = await mockPreferencesApi(page);

    await page.goto('/');

    await expect(
      page.getByRole('heading', { level: 1, name: 'Know what your doctor said.' }),
    ).toBeVisible();
    await expect(
      page.getByText(
        'MedClarity only explains what was said in your visit. It does not diagnose or change your treatment.',
      ),
    ).toBeVisible();
    await expect(
      page.getByAltText('A recorded consultation turning into a clear, plain-language explanation'),
    ).toBeVisible();
    await expect(page.getByRole('link', { name: 'Past consultations' })).toHaveCount(0);

    const start = page.getByRole('link', { name: 'Start a consultation' });
    await expect(start).toBeVisible();
    await expect(start).toHaveAttribute('href', '/consultations/new/consent');

    const select = page.getByLabel('Explanation language');
    await expect(select).toHaveValue('en-NG');
    await expect(
      page.getByText('Audio playback is available in English and Hausa.'),
    ).toBeVisible();

    const hasHorizontalOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(hasHorizontalOverflow).toBe(false);

    await select.selectOption('ha');
    await expect(page.getByText('Saved', { exact: true })).toBeVisible();
    await expect(select).toHaveValue('ha');
    expect(state.calls.some((call) => call.method === 'PUT' && call.body?.language === 'ha')).toBe(
      true,
    );
  });

  test('returning visit adds Past consultations without the illustration', async ({ page }) => {
    await mockPreferencesApi(page, { initialPreference: returningPreference });

    await page.goto('/');

    await expect(page.getByLabel('Explanation language')).toHaveValue('yo');
    await expect(page.getByAltText(/recorded consultation turning/)).toHaveCount(0);

    const past = page.getByRole('link', { name: 'Past consultations' });
    await expect(past).toBeVisible();
    await expect(past).toHaveAttribute('href', '/consultations');
    await expect(
      page.getByRole('link', { name: 'Reading & audio settings' }),
    ).toHaveAttribute('href', '/settings');
  });

  test('load error keeps the default language and Start, then retry loads the preference', async ({
    page,
  }) => {
    await mockPreferencesApi(page, { initialPreference: returningPreference, getFailures: 1 });

    await page.goto('/');

    const alert = page.locator('[data-failure-kind]');
    await expect(alert).toContainText("We couldn't load your saved preferences.");
    await expect(page.getByLabel('Explanation language')).toHaveValue('en-NG');

    const start = page.getByRole('link', { name: 'Start a consultation' });
    await expect(start).toBeVisible();
    await expect(start).not.toHaveAttribute('aria-disabled', 'true');

    await alert.getByRole('button', { name: 'Try again' }).click();

    await expect(page.getByLabel('Explanation language')).toHaveValue('yo');
    await expect(page.locator('[data-failure-kind]')).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Past consultations' })).toBeVisible();
  });

  test('save error keeps the chosen language selected and retry saves it', async ({ page }) => {
    const state = await mockPreferencesApi(page, {
      initialPreference: returningPreference,
      saveFailures: 1,
    });

    await page.goto('/');

    const select = page.getByLabel('Explanation language');
    await expect(select).toHaveValue('yo');
    await select.selectOption('ha');

    const alert = page.locator('[data-failure-kind]');
    await expect(alert).toContainText("We couldn't save your language.");
    await expect(select).toHaveValue('ha');

    await alert.getByRole('button', { name: 'Try again' }).click();

    await expect(page.locator('[data-failure-kind]')).toHaveCount(0);
    await expect(page.getByText('Saved', { exact: true })).toBeVisible();
    expect(state.calls.filter((call) => call.method === 'PUT')).toHaveLength(2);
  });

  test('offline disables Start and Past consultations until the connection returns', async ({
    page,
    context,
  }) => {
    await mockPreferencesApi(page, { initialPreference: returningPreference });

    await page.goto('/');
    await expect(page.getByLabel('Explanation language')).toHaveValue('yo');

    await context.setOffline(true);

    const banner = page.locator('[data-failure-kind]');
    await expect(banner).toContainText("You're offline.");
    const start = page.getByRole('link', { name: 'Start a consultation' });
    const past = page.getByRole('link', { name: 'Past consultations' });
    await expect(start).toHaveAttribute('aria-disabled', 'true');
    await expect(past).toHaveAttribute('aria-disabled', 'true');
    await expect(page.getByLabel('Explanation language')).toBeDisabled();

    // A disabled link is not clickable through Playwright actionability; dispatch the
    // click directly and confirm the handler keeps the user on Welcome.
    await start.evaluate((element) => (element as HTMLElement).click());
    await expect(page).toHaveURL(/\/$/);

    await context.setOffline(false);

    await expect(page.locator('[data-failure-kind]')).toHaveCount(0);
    await expect(start).not.toHaveAttribute('aria-disabled', 'true');
  });

  test('shows the loading skeleton while preferences are being read', async ({ page }) => {
    await mockPreferencesApi(page, { getDelayMs: 3000 });

    await page.goto('/', { waitUntil: 'domcontentloaded' });

    await expect(page.getByText('Loading welcome')).toBeVisible();
    await expect(page.getByRole('link', { name: 'Start a consultation' })).toHaveCount(0);
  });
});