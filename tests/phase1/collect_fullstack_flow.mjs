// Drives the shipped production Consent screen against the live Phase 1 API for the three
// FEAT-001 clinician decisions: spoken approval (mixed), screen approval (screen), and decline
// (blocked recording). It reports the observed states, calls, and failures as JSON for the gate.
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(here, '..', '..');
const clientRequire = createRequire(resolve(repoRoot, 'client', 'package.json'));
const { chromium } = clientRequire('@playwright/test');

const [clientUrl, screenshotDir] = process.argv.slice(2);
if (!clientUrl) {
  console.error('Usage: node collect_fullstack_flow.mjs <client-url> [screenshot-dir]');
  process.exit(2);
}
if (screenshotDir) {
  mkdirSync(screenshotDir, { recursive: true });
}

const scenarios = [
  { name: 'spoken', decision: 'approve', methodLabel: 'They said it out loud' },
  { name: 'screen', decision: 'approve', methodLabel: null },
  { name: 'decline', decision: 'decline', methodLabel: null },
];

const browser = await chromium.launch();
const results = [];
try {
  for (const scenario of scenarios) {
    const context = await browser.newContext({
      viewport: { width: 390, height: 844 },
      hasTouch: true,
      deviceScaleFactor: 1,
    });
    const page = await context.newPage();
    const consoleErrors = [];
    const pageErrors = [];
    const failedRequests = [];
    const failedResponses = [];
    const requests = [];
    page.on('request', (request) => {
      const url = new URL(request.url());
      if (url.pathname.startsWith('/consultations/')) {
        requests.push({ method: request.method(), path: url.pathname });
      }
    });
    page.on('console', (message) => {
      if (message.type() === 'error') consoleErrors.push(message.text());
    });
    page.on('pageerror', (error) => pageErrors.push(error.message));
    page.on('requestfailed', (request) => {
      failedRequests.push({
        method: request.method(),
        url: request.url(),
        failure: request.failure()?.errorText ?? null,
      });
    });
    page.on('response', (response) => {
      if (response.status() >= 400) {
        failedResponses.push({
          status: response.status(),
          path: new URL(response.url()).pathname,
        });
      }
    });

    const result = {
      scenario: scenario.name,
      reachedEmpty: false,
      reachedAwaitingClinician: false,
      reachedFinalState: false,
      stateHistory: [],
      finalState: null,
      confirmationText: null,
      declinedText: null,
      returnLinkHref: null,
      approveButtonCount: null,
      initialControls: null,
      flow: null,
      sessionKey: null,
      openedRecordRoute: false,
      finalUrl: null,
      requests,
      consoleErrors,
      pageErrors,
      failedRequests,
      failedResponses,
    };

    const waitForState = async (expected, timeout = 5000) => {
      try {
        await page.waitForSelector(`main[data-consent-state="${expected}"]`, { timeout });
        result.stateHistory.push(expected);
        return true;
      } catch {
        return false;
      }
    };

    await page.goto(`${clientUrl}/consultations/new/consent`, { waitUntil: 'load' });
    result.reachedEmpty = await waitForState('empty');
    if (!result.reachedEmpty) {
      result.finalState = await page.locator('main').getAttribute('data-consent-state');
      result.declinedText = (
        await page.locator('main [role="alert"]').allInnerTexts()
      ).filter(Boolean);
      if (screenshotDir) {
        await page.screenshot({
          path: resolve(screenshotDir, `${scenario.name}-failed-initial.png`),
          fullPage: true,
        });
      }
      results.push(result);
      await context.close();
      continue;
    }

    result.initialControls = await page.evaluate(() => {
      const checkbox = document.querySelector('input[type="checkbox"]');
      const buttons = [...document.querySelectorAll('main button')];
      const approve = buttons.find((button) =>
        button.innerText.includes('Clinician approves recording'),
      );
      const decline = buttons.find((button) =>
        button.innerText.includes('Clinician declines'),
      );
      return {
        checkboxEnabled: Boolean(checkbox && !checkbox.disabled),
        approveDisabled: approve ? Boolean(approve.disabled) : null,
        declineDisabled: decline ? Boolean(decline.disabled) : null,
        summaryText: document.querySelector('section[aria-labelledby="consent-title"]')?.innerText ?? '',
      };
    });
    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, `${scenario.name}-empty.png`),
        fullPage: true,
      });
    }

    await page.getByRole('checkbox').click();
    result.reachedAwaitingClinician = await waitForState('awaiting_clinician');
    if (!result.reachedAwaitingClinician) {
      result.finalState = await page.locator('main').getAttribute('data-consent-state');
      results.push(result);
      await context.close();
      continue;
    }

    if (scenario.methodLabel) {
      await page.getByRole('radio', { name: scenario.methodLabel }).check();
    }

    if (scenario.decision === 'approve') {
      await page.getByRole('button', { name: 'Clinician approves recording' }).click();
      result.reachedFinalState = await waitForState('approved');
      if (result.reachedFinalState) {
        result.confirmationText = await page
          .getByText('Both parties approved. Opening the recorder…')
          .innerText();
        const stored = await page.evaluate(() => ({
          flow: sessionStorage.getItem('medclarity.consultationFlow'),
          sessionKey: localStorage.getItem('medclarity.sessionKey'),
        }));
        result.flow = stored.flow ? JSON.parse(stored.flow) : null;
        result.sessionKey = stored.sessionKey;
        if (screenshotDir) {
          await page.screenshot({
            path: resolve(screenshotDir, `${scenario.name}-approved.png`),
            fullPage: true,
          });
        }
        try {
          await page.waitForURL('**/consultations/new/record', { timeout: 4000 });
          result.openedRecordRoute = new URL(page.url()).pathname === '/consultations/new/record';
        } catch {
          result.openedRecordRoute = false;
        }
      }
    } else {
      await page.getByRole('button', { name: 'Clinician declines' }).click();
      result.reachedFinalState = await waitForState('declined');
      if (result.reachedFinalState) {
        result.declinedText = await page.locator('main [role="alert"]').innerText();
        result.returnLinkHref = await page.getByRole('link', { name: 'Return to Welcome' }).getAttribute('href');
        result.approveButtonCount = await page
          .getByRole('button', { name: 'Clinician approves recording' })
          .count();
        const stored = await page.evaluate(() => ({
          flow: sessionStorage.getItem('medclarity.consultationFlow'),
          sessionKey: localStorage.getItem('medclarity.sessionKey'),
        }));
        result.flow = stored.flow ? JSON.parse(stored.flow) : null;
        result.sessionKey = stored.sessionKey;
        if (screenshotDir) {
          await page.screenshot({
            path: resolve(screenshotDir, `${scenario.name}-declined.png`),
            fullPage: true,
          });
        }
        await page.waitForTimeout(300);
      }
    }

    result.finalState = await page.locator('main').getAttribute('data-consent-state').catch(() => null);
    result.finalUrl = page.url();
    results.push(result);
    await context.close();
  }
} finally {
  await browser.close();
}

process.stdout.write(`${JSON.stringify({ scenarios: results })}\n`);
