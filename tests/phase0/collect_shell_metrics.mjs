// Renders the Phase 0 foundation shell at every declared device class and prints the measured
// layout, typography, accessibility, and design-token result as JSON for the gate test (NFR-034).
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(here, '..', '..');
const clientRequire = createRequire(resolve(repoRoot, 'client', 'package.json'));
const { chromium } = clientRequire('@playwright/test');

const baseUrl = process.argv[2];
const screenshotDir = process.argv[3];
if (!baseUrl) {
  console.error('Usage: node collect_shell_metrics.mjs <base-url> [screenshot-dir]');
  process.exit(2);
}
if (screenshotDir) {
  mkdirSync(screenshotDir, { recursive: true });
}

const targets = [
  { name: 'mobile', width: 390, height: 844, hasTouch: true },
  { name: 'phablet', width: 440, height: 900, hasTouch: true },
  { name: 'tablet', width: 768, height: 1024, hasTouch: true },
  { name: 'desktop', width: 1280, height: 900, hasTouch: false },
];

const browser = await chromium.launch();
const results = [];
try {
  for (const target of targets) {
    const context = await browser.newContext({
      viewport: { width: target.width, height: target.height },
      hasTouch: target.hasTouch,
      deviceScaleFactor: 1,
    });
    const page = await context.newPage();
    const consoleErrors = [];
    const pageErrors = [];
    const failedResponses = [];
    page.on('console', (message) => {
      if (message.type() === 'error') consoleErrors.push(message.text());
    });
    page.on('pageerror', (error) => pageErrors.push(error.message));
    page.on('response', (failedResponse) => {
      if (failedResponse.status() >= 400) {
        const url = new URL(failedResponse.url());
        failedResponses.push({ status: failedResponse.status(), path: url.pathname });
      }
    });

    const response = await page.goto(baseUrl, { waitUntil: 'load' });
    await page.waitForSelector('h1');

    if (screenshotDir) {
      await page.screenshot({
        path: resolve(screenshotDir, `${target.name}.png`),
        fullPage: true,
      });
    }

    const beforeFocus = await page.evaluate(() => {
      const rect = (element) => {
        if (!element) return null;
        const box = element.getBoundingClientRect();
        return { x: box.x, y: box.y, width: box.width, height: box.height };
      };
      const header = document.querySelector('header');
      const headerInner = header?.firstElementChild;
      const headerInnerStyle = headerInner ? getComputedStyle(headerInner) : null;
      const headerStyle = header ? getComputedStyle(header) : null;
      const homeLink = header?.querySelector('a[aria-label="MedClarity home"]');
      const navLinks = [...(header?.querySelectorAll('nav a') ?? [])].map((link) => {
        const label = link.querySelector('span');
        const linkStyle = getComputedStyle(link);
        return {
          href: link.getAttribute('href'),
          ariaLabel: link.getAttribute('aria-label'),
          rect: rect(link),
          labelDisplay: label ? getComputedStyle(label).display : null,
          color: linkStyle.color,
        };
      });
      const h1 = document.querySelector('h1');
      const h1Style = h1 ? getComputedStyle(h1) : null;
      const main = document.querySelector('main');
      const mainStyle = main ? getComputedStyle(main) : null;
      const mark = main?.querySelector('svg');
      const banner = header;
      const bannerStyle = banner ? getComputedStyle(banner) : null;
      const themeColors = [...document.querySelectorAll('meta[name="theme-color"]')].map(
        (meta) => ({ content: meta.getAttribute('content'), media: meta.getAttribute('media') }),
      );
      const iconLinks = [...document.querySelectorAll('link[rel="icon"], link[rel="apple-touch-icon"]')].map(
        (link) => ({
          pathname: new URL(link.href).pathname,
          type: link.getAttribute('type'),
          sizes: link.getAttribute('sizes'),
        }),
      );
      return {
        htmlLang: document.documentElement.lang,
        htmlDir: document.documentElement.dir,
        title: document.title,
        innerWidth: window.innerWidth,
        scrollWidth: document.documentElement.scrollWidth,
        bannerVisible:
          Boolean(banner) &&
          Boolean(bannerStyle) &&
          bannerStyle.display !== 'none' &&
          bannerStyle.visibility !== 'hidden' &&
          rect(banner).height > 0,
        bannerBorder: bannerStyle?.borderBottomColor ?? null,
        bannerBorderWidth: bannerStyle?.borderBottomWidth ?? null,
        headerInner: headerInner ? { rect: rect(headerInner), maxWidth: headerInnerStyle.maxWidth } : null,
        homeLink: homeLink
          ? { href: homeLink.getAttribute('href'), ariaLabel: homeLink.getAttribute('aria-label'), rect: rect(homeLink) }
          : null,
        navLinks,
        h1: h1
          ? {
              text: h1.textContent?.trim() ?? '',
              rect: rect(h1),
              fontSize: h1Style.fontSize,
              fontFamily: h1Style.fontFamily,
              color: h1Style.color,
            }
          : null,
        bodyBackground: getComputedStyle(document.body).backgroundColor,
        bodyColor: getComputedStyle(document.body).color,
        bodyFontFamily: getComputedStyle(document.body).fontFamily,
        mainPaddingLeft: mainStyle?.paddingLeft ?? null,
        mainPaddingRight: mainStyle?.paddingRight ?? null,
        markRect: rect(mark),
        themeColors,
        iconLinks,
        skipLinkHref: document.querySelector('a[href="#main-content"]')?.getAttribute('href') ?? null,
      };
    });

    // Keyboard focus: the first Tab exposes the skip link; the second focuses the home link.
    await page.keyboard.press('Tab');
    const skipLinkFocus = await page.evaluate(() => {
      const element = document.activeElement;
      if (!element) return null;
      const style = getComputedStyle(element);
      const box = element.getBoundingClientRect();
      return {
        tag: element.tagName,
        href: element.getAttribute('href'),
        width: box.width,
        height: box.height,
        outlineStyle: style.outlineStyle,
        outlineWidth: style.outlineWidth,
        outlineColor: style.outlineColor,
        outlineOffset: style.outlineOffset,
      };
    });
    await page.keyboard.press('Tab');
    const homeFocus = await page.evaluate(() => {
      const element = document.activeElement;
      if (!element) return null;
      const style = getComputedStyle(element);
      return {
        tag: element.tagName,
        href: element.getAttribute('href'),
        ariaLabel: element.getAttribute('aria-label'),
        outlineStyle: style.outlineStyle,
        outlineWidth: style.outlineWidth,
        outlineColor: style.outlineColor,
        outlineOffset: style.outlineOffset,
      };
    });

    results.push({
      target: target.name,
      viewport: { width: target.width, height: target.height, hasTouch: target.hasTouch },
      status: response?.status() ?? null,
      consoleErrors,
      pageErrors,
      failedResponses,
      ...beforeFocus,
      skipLinkFocus,
      homeFocus,
    });
    await context.close();
  }
} finally {
  await browser.close();
}

process.stdout.write(`${JSON.stringify({ targets: results })}\n`);
