import { expect, test, type Page, type Route } from '@playwright/test';

/**
 * Settings screen journeys and states (screen 06-settings, FEAT-012, C-002,
 * C-003, C-011). Every preferences and revoke response is mocked
 * deterministically; no live network request is made. The four Playwright
 * projects render the screen at Mobile, Phablet, Tablet, and Desktop.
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

interface SettingsMockOptions {
  initialPreference?: PreferenceBody | null;
  getFailures?: number;
  saveFailures?: number;
  revokeFailures?: number;
}

async function mockSettingsApi(page: Page, options: SettingsMockOptions = {}) {
  const state = {
    preference: options.initialPreference ?? null,
    getFailures: options.getFailures ?? 0,
    saveFailures: options.saveFailures ?? 0,
    revokeFailures: options.revokeFailures ?? 0,
    calls: [] as RecordedCall[],
    revokeCalls: 0,
  };

  await page.route(/^https?:\/\/(?!localhost|127\.0\.0\.1)/, (route) => route.abort());

  await page.route(API_PATTERN, async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const corsHeaders = {
      'access-control-allow-origin': '*',
      'access-control-allow-methods': 'GET, PUT, POST, OPTIONS',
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
      error: { code: 'server_error', message: 'Settings request failed.', correlationId: 'corr-settings' },
    };

    if (url.pathname === '/preferences' && request.method() === 'GET') {
      state.calls.push({ method: 'GET', path: url.pathname, body: null });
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

    if (/^\/consultations\/[^/]+\/consent\/revoke$/.test(url.pathname) && request.method() === 'POST') {
      state.revokeCalls += 1;
      if (state.revokeFailures > 0) {
        state.revokeFailures -= 1;
        await fulfillJson(500, errorBody);
        return;
      }
      await fulfillJson(200, {
        id: 'consent-playwright',
        consultationId: 'cons-1',
        patientConsented: true,
        clinicianConsented: true,
        patientConsentedAt: '2026-12-15T09:00:00Z',
        clinicianConsentedAt: '2026-12-15T09:00:00Z',
        consentMethod: 'screen',
        declinedAt: null,
        revokedAt: '2026-12-15T11:00:00Z',
        createdAt: '2026-12-15T09:00:00Z',
      });
      return;
    }

    await fulfillJson(404, errorBody);
  });

  return state;
}

const savedPreference: PreferenceBody = {
  language: 'yo',
  textSize: 'large',
  highContrast: false,
  autoplay: false,
  reduceMotion: false,
};

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  const hasHorizontalOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(hasHorizontalOverflow).toBe(false);
}

test.describe('Settings screen (screen 06-settings)', () => {
  test('saved values drive controls and live preview; language change previews and saves', async ({
    page,
  }, testInfo) => {
    const state = await mockSettingsApi(page, { initialPreference: savedPreference });

    await page.goto('/settings');

    await expect(page.getByLabel('Explanation language')).toHaveValue('yo');
    await expect(page.getByRole('radio', { name: 'Large', exact: true })).toBeChecked();
    await expect(page.getByText('Live preview')).toBeVisible();
    await expect(
      page.getByText('Audio: Not available in Yoruba. You can listen in English instead.'),
    ).toBeVisible();
    await expect(page.getByRole('link', { name: 'Back to welcome' })).toHaveAttribute('href', '/');
    await expect(page.getByRole('button', { name: 'Revoke consent & delete' })).toHaveCount(0);

    // Preview sits below the controls under tablet width and beside them from
    // Tablet up (screen 06-settings design note).
    const controls = page.getByLabel('Preference controls');
    const preview = page.locator('[data-preview-text-size]');
    const controlsBox = await controls.boundingBox();
    const previewBox = await preview.boundingBox();
    expect(controlsBox).not.toBeNull();
    expect(previewBox).not.toBeNull();
    const viewportWidth = page.viewportSize()?.width ?? 0;
    if (viewportWidth >= 768) {
      expect(previewBox!.x).toBeGreaterThan(controlsBox!.x);
    } else {
      expect(previewBox!.y).toBeGreaterThan(controlsBox!.y);
    }

    await page.getByLabel('Explanation language').selectOption('ha');
    await expect(page.getByText('Audio: Tap Play to listen in Hausa.')).toBeVisible();
    expect(
      state.calls.some((call) => call.method === 'PUT' && call.body?.language === 'ha'),
    ).toBe(true);
    await expectNoHorizontalOverflow(page);

    await page.screenshot({
      path: `test-results/gate-settings-${testInfo.project.name}.png`,
      fullPage: true,
    });
  });

  test('extra-large text and reduced motion reflow the preview without clipping', async ({ page }) => {
    await mockSettingsApi(page, { initialPreference: savedPreference });

    await page.goto('/settings');
    await expect(page.getByLabel('Explanation language')).toHaveValue('yo');

    await page.getByRole('radio', { name: 'Extra large', exact: true }).click();
    await expect(page.locator('[data-preview-text-size]')).toHaveAttribute(
      'data-preview-text-size',
      'xlarge',
    );
    await expect
      .poll(() =>
        page.evaluate(() => document.documentElement.dataset.textSize ?? ''),
      )
      .toBe('xlarge');
    await expectNoHorizontalOverflow(page);

    const extraLarge = page.getByRole('radio', { name: 'Extra large', exact: true });
    await expect(extraLarge).toBeVisible();
    await extraLarge.scrollIntoViewIfNeeded();
    await expect(extraLarge).toBeVisible();

    await page.getByRole('switch', { name: /Reduce motion/ }).click();
    await expect(page.getByText('Motion: Reduced — loops paused and transitions off.')).toBeVisible();
    await expect
      .poll(() =>
        page.evaluate(() => document.documentElement.dataset.reduceMotion ?? ''),
      )
      .toBe('true');

    await page.getByRole('switch', { name: /High contrast/ }).click();
    await expect(page.locator('[data-preview-text-size]')).toHaveAttribute(
      'data-high-contrast',
      'true',
    );
    await expect
      .poll(() =>
        page.evaluate(() => document.documentElement.dataset.highContrast ?? ''),
      )
      .toBe('true');
    await expectNoHorizontalOverflow(page);
  });

  test('load error keeps shown values with retry, then loads the saved preference', async ({
    page,
  }) => {
    await mockSettingsApi(page, { initialPreference: savedPreference, getFailures: 1 });

    await page.goto('/settings');

    const alert = page.locator('[data-failure-kind="error"]').first();
    await expect(alert).toContainText("We couldn't load your saved settings.");
    await expect(page.getByLabel('Explanation language')).toHaveValue('en-NG');
    await expect(page.getByLabel('Explanation language')).toBeDisabled();

    await alert.getByRole('button', { name: 'Try again' }).click();

    await expect(page.getByLabel('Explanation language')).toHaveValue('yo');
    await expect(page.getByLabel('Explanation language')).toBeEnabled();
  });

  test('save error keeps the previous preference with an inline retry', async ({ page }) => {
    await mockSettingsApi(page, { initialPreference: savedPreference, saveFailures: 1 });

    await page.goto('/settings');
    await expect(page.getByLabel('Explanation language')).toHaveValue('yo');

    await page.getByRole('switch', { name: /High contrast/ }).click();

    const alert = page.locator('[data-failure-kind="error"]').first();
    await expect(alert).toContainText("We couldn't save your settings.");
    await expect(page.getByRole('switch', { name: /High contrast/ })).toBeChecked();
    await expect
      .poll(() =>
        page.evaluate(() => document.documentElement.dataset.highContrast ?? ''),
      )
      .not.toBe('true');

    await alert.getByRole('button', { name: 'Try again' }).click();

    await expect
      .poll(() =>
        page.evaluate(() => document.documentElement.dataset.highContrast ?? ''),
      )
      .toBe('true');
    await expect(page.locator('[data-failure-kind="error"]')).toHaveCount(0);
  });

  test('offline banner leaves changes unsavable', async ({ page }) => {
    await mockSettingsApi(page, { initialPreference: savedPreference });

    await page.goto('/settings');
    await expect(page.getByLabel('Explanation language')).toHaveValue('yo');

    await page.evaluate(() => {
      Object.defineProperty(window.navigator, 'onLine', { configurable: true, get: () => false });
      window.dispatchEvent(new Event('offline'));
    });

    await expect(page.getByText('Changes cannot be saved while you are offline.')).toBeVisible();
    await expect(page.getByLabel('Explanation language')).toBeDisabled();
    await expect(page.getByRole('switch', { name: /Autoplay audio/ })).toBeDisabled();
  });

  test('revoke with consultation context deletes through the confirmation to Welcome', async ({
    page,
  }) => {
    const state = await mockSettingsApi(page, { initialPreference: savedPreference });

    await page.goto('/settings?consultationId=cons-1');

    await expect(page.getByRole('link', { name: 'Back to consultation' })).toHaveAttribute(
      'href',
      '/consultations/cons-1?from=history',
    );
    const revoke = page.getByRole('button', { name: 'Revoke consent & delete' });
    await expect(revoke).toBeVisible();

    await revoke.click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toContainText('Revoke consent and delete consultation?');

    await dialog.getByRole('button', { name: 'Delete' }).click();

    await expect(page.getByRole('heading', { level: 1, name: 'Know what your doctor said.' })).toBeVisible();
    expect(state.revokeCalls).toBe(1);
  });

  test('revoke failure keeps the dialog and consultation, then retry succeeds', async ({ page }) => {
    const state = await mockSettingsApi(page, {
      initialPreference: savedPreference,
      revokeFailures: 1,
    });

    await page.goto('/settings?consultationId=cons-1');
    await page.getByRole('button', { name: 'Revoke consent & delete' }).click();

    const dialog = page.getByRole('dialog');
    await dialog.getByRole('button', { name: 'Delete' }).click();

    await expect(dialog.getByRole('alert')).toContainText("We couldn't revoke consent.");
    await expect(page).toHaveURL(/\/settings/);

    await dialog.getByRole('button', { name: 'Try again' }).click();

    await expect(page.getByRole('heading', { level: 1, name: 'Know what your doctor said.' })).toBeVisible();
    expect(state.revokeCalls).toBe(2);
  });
});