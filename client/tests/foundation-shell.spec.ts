import { expect, test, type Page } from '@playwright/test';

/** Welcome (route `/`) reads preferences through C-002; answer with a first visit. */
async function mockFirstVisitPreferences(page: Page): Promise<void> {
  await page.route(/^https?:\/\/(localhost|127\.0\.0\.1):8000\/preferences/, async (route) => {
    await route.fulfill({
      status: 200,
      headers: {
        'access-control-allow-origin': '*',
        'access-control-allow-methods': 'GET, PUT, OPTIONS',
        'access-control-allow-headers': 'content-type, x-correlation-id, x-session-key',
        'content-type': 'application/json',
      },
      body: JSON.stringify({ preference: null }),
    });
  });
}

test.describe('Phase 0 foundation shell', () => {
  test('renders the shell without console errors or horizontal overflow', async ({ page }) => {
    const errors: string[] = [];
    page.on('console', (message) => {
      if (message.type() === 'error') errors.push(message.text());
    });
    page.on('pageerror', (error) => errors.push(error.message));

    await mockFirstVisitPreferences(page);
    const response = await page.goto('/');
    expect(response?.status()).toBe(200);

    await expect(page.locator('html')).toHaveAttribute('lang', 'en-NG');
    await expect(page.getByRole('banner')).toBeVisible();
    await expect(
      page.getByRole('heading', { level: 1, name: 'Know what your doctor said.' }),
    ).toBeVisible();
    await expect(page.getByRole('link', { name: 'MedClarity home' })).toHaveAttribute('href', '/');
    await expect(page.getByRole('link', { name: 'History' })).toHaveAttribute('href', '/consultations');
    await expect(page.getByRole('link', { name: 'Settings', exact: true })).toHaveAttribute('href', '/settings');

    const hasHorizontalOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(hasHorizontalOverflow).toBe(false);
    expect(errors).toEqual([]);
  });

  test('references brand-mark icons through metadata and serves them from .assets', async ({
    page,
    request,
  }) => {
    await mockFirstVisitPreferences(page);
    await page.goto('/');
    const iconPaths = await page
      .locator('link[rel="icon"], link[rel="apple-touch-icon"]')
      .evaluateAll((links) =>
        links.map((link) => new URL((link as HTMLLinkElement).href).pathname),
      );

    for (const expected of [
      '/brand-mark/favicon.ico',
      '/brand-mark/icon-180.png',
      '/brand-mark/icon-192.png',
      '/brand-mark/icon-512.png',
      '/brand-mark/master.svg',
    ]) {
      expect(iconPaths).toContain(expected);
    }

    const ico = await request.get('/brand-mark/favicon.ico');
    expect(ico.status()).toBe(200);
    expect(ico.headers()['content-type']).toContain('image/x-icon');

    const icon = await request.get('/brand-mark/icon-512.png');
    expect(icon.status()).toBe(200);
    expect(icon.headers()['content-type']).toContain('image/png');

    const unknown = await request.get('/brand-mark/not-a-slot.png');
    expect(unknown.status()).toBe(404);
  });
});