import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { MissingTokenError, hasThemeToken, themeToken } from './index';
import {
  borders,
  brandTokens,
  breakpoints,
  colorPalette,
  componentTokens,
  deviceClasses,
  fontFamilies,
  layout,
  motion,
  radii,
  semanticColorRefs,
  shadows,
  sizing,
  spacing,
  tokenNameSet,
  tokenNames,
  typography,
} from './tokens';

const brandingPath = resolve(process.cwd(), '../docs/MedClarity/branding.md');
const tokensCssPath = resolve(process.cwd(), 'theme/tokens.css');
const branding = readFileSync(brandingPath, 'utf8');
const tokensCss = readFileSync(tokensCssPath, 'utf8');

function section(markdown: string, heading: string): string {
  const start = markdown.indexOf(heading);
  expect(start, `heading ${heading} exists`).toBeGreaterThanOrEqual(0);
  const rest = markdown.slice(start + heading.length);
  const nextHeading = rest.search(/\n#{1,3} /);
  return nextHeading === -1 ? rest : rest.slice(0, nextHeading);
}

function markdownTables(text: string): string[][][] {
  const tables: string[][][] = [];
  let current: string[] = [];
  const flush = () => {
    if (current.length === 0) return;
    const rows = current
      .filter((line) => !line.includes('---'))
      .map((line) =>
        line
          .slice(1, -1)
          .split('|')
          .map((cell) => cell.trim()),
      );
    tables.push(rows);
    current = [];
  };
  for (const line of text.split('\n')) {
    if (line.trim().startsWith('|')) {
      current.push(line.trim());
    } else {
      flush();
    }
  }
  flush();
  return tables;
}

function blockAfter(source: string, marker: string): string {
  const markerIndex = source.indexOf(marker);
  expect(markerIndex, `marker ${marker} exists`).toBeGreaterThanOrEqual(0);
  const open = source.indexOf('{', markerIndex + marker.length - 1);
  let depth = 0;
  for (let index = open; index < source.length; index += 1) {
    if (source[index] === '{') depth += 1;
    if (source[index] === '}') {
      depth -= 1;
      if (depth === 0) return source.slice(open + 1, index);
    }
  }
  throw new Error(`Unclosed block for ${marker}`);
}

function declarations(block: string): Map<string, string> {
  const result = new Map<string, string>();
  for (const line of block.split('\n')) {
    const match = line.trim().match(/^(--mc-[\w-]+)\s*:\s*(.+?);$/);
    if (match) {
      result.set(match[1], match[2].trim());
    }
  }
  return result;
}

describe('design tokens match docs/MedClarity/branding.md', () => {
  it('implements every colour family shade and semantic role in light and dark modes', () => {
    const paletteTables = markdownTables(section(branding, '### Color Palette'));
    const paletteRows = paletteTables[0].slice(1);
    expect(paletteRows).toHaveLength(20);

    const declaredPalette: Record<string, { light: string; dark: string }> = {};
    for (const [name, light, dark] of paletteRows) {
      declaredPalette[name] = { light, dark };
      const [family, shade] = name.split('-') as [keyof typeof colorPalette, keyof (typeof colorPalette)['primary']];
      expect(colorPalette[family][shade]).toEqual({ light, dark });
    }
    expect(Object.keys(colorPalette).flatMap((family) => Object.keys(colorPalette[family as keyof typeof colorPalette]).map((shade) => `${family}-${shade}`))).toEqual(
      expect.arrayContaining(Object.keys(declaredPalette)),
    );

    const roleRows = paletteTables[1].slice(1);
    expect(Object.keys(semanticColorRefs)).toHaveLength(roleRows.length);
    for (const [role, reference] of roleRows) {
      expect(semanticColorRefs[role as keyof typeof semanticColorRefs]).toBe(reference);
    }
  });

  it('implements font families, weights, line heights and per-device type scale', () => {
    const typographyTables = markdownTables(section(branding, '### Typography'));
    const fontRows = typographyTables[0].slice(1);
    for (const [role, family, fallback] of fontRows) {
      const key = role.startsWith('Display') ? 'display' : 'body';
      expect(fontFamilies[key].family).toBe(family);
      expect(fontFamilies[key].fallback.join(', ')).toBe(fallback);
    }

    const adaptiveRows = typographyTables[1].slice(1);
    for (const [token, mobile, phablet, tablet, desktop, weight, lineHeight] of adaptiveRows) {
      const entry = typography[token as keyof typeof typography];
      expect(entry.size).toEqual({ mobile, phablet, tablet, desktop });
      expect(entry.weight).toBe(Number(weight));
      expect(entry.lineHeight).toBe(lineHeight);
    }

    const fixedRows = typographyTables[2].slice(1);
    for (const [token, value, weight, lineHeight] of fixedRows) {
      const entry = typography[token as keyof typeof typography];
      expect(entry.size).toEqual({ mobile: value, phablet: value, tablet: value, desktop: value });
      expect(entry.weight).toBe(Number(weight));
      expect(entry.lineHeight).toBe(lineHeight);
    }

    expect(Object.keys(typography)).toHaveLength(adaptiveRows.length + fixedRows.length);
  });

  it('implements spacing, sizing, radii and borders including per-device control sizes', () => {
    const tables = markdownTables(section(branding, '### Spacing & Sizing'));
    const declaredSpacing: Record<string, string> = {};
    const declaredSizing: Record<string, Record<string, string>> = {};
    const declaredRadii: Record<string, string> = {};
    const declaredBorders: Record<string, string> = {};

    for (const table of tables) {
      const header = table[0];
      const rows = table.slice(1);
      if (header.includes('Mobile')) {
        for (const [token, mobile, phablet, tablet, desktop] of rows) {
          declaredSizing[token] = { mobile, phablet, tablet, desktop };
        }
        continue;
      }
      for (const [token, value] of rows) {
        if (token.startsWith('space-')) declaredSpacing[token] = value;
        else if (token === 'icon-size') {
          declaredSizing[token] = { mobile: value, phablet: value, tablet: value, desktop: value };
        } else if (token.startsWith('radius-')) declaredRadii[token] = value;
        else if (token.startsWith('border-')) declaredBorders[token] = value;
      }
    }

    expect(spacing).toEqual(declaredSpacing);
    expect(sizing).toEqual(declaredSizing);
    expect(radii).toEqual(declaredRadii);
    expect(borders).toEqual(declaredBorders);
  });

  it('implements shadows for both modes and the responsive device classes', () => {
    const shadowRows = markdownTables(section(branding, '### Shadows & Elevation'))[0].slice(1);
    for (const [token, light, dark] of shadowRows) {
      expect(shadows[token as keyof typeof shadows]).toEqual({ light, dark });
    }
    expect(Object.keys(shadows)).toHaveLength(shadowRows.length);

    const deviceRows = markdownTables(section(branding, '### Responsive & Device Targets'))[0].slice(1);
    expect(deviceRows).toHaveLength(deviceClasses.length);
    for (const [index, row] of deviceRows.entries()) {
      const [name, breakpointText, input, posture] = row;
      const expectedClass = deviceClasses[index];
      expect(name.toLowerCase()).toBe(expectedClass.id);
      expect(input).toBe(expectedClass.input);
      expect(posture).toBe(expectedClass.posture);

      const breakpoint = breakpointText.match(/^(\d+)(?:-(\d+))?\s*px/);
      expect(breakpoint, `breakpoint for ${name}`).not.toBeNull();
      expect(expectedClass.minWidth).toBe(Number(breakpoint?.[1]));
      expect(breakpoints[expectedClass.id]).toBe(Number(breakpoint?.[1]));
      if (breakpoint?.[2]) {
        expect((expectedClass as { maxWidth?: number }).maxWidth).toBe(Number(breakpoint[2]));
      } else {
        expect('maxWidth' in expectedClass).toBe(false);
      }
    }
  });

  it('implements accessibility focus-ring and brand-mark tokens from the branding rules', () => {
    expect(branding).toContain('visible 2px primary-500 ring at 2px offset');
    expect(componentTokens['focus-ring-width']).toBe('var(--mc-border-2)');
    expect(componentTokens['focus-ring-color']).toBe('var(--mc-color-primary-500)');
    expect(componentTokens['focus-ring-offset']).toBe('2px');
    expect(borders['border-2']).toBe('2px');
    expect(brandTokens['brand-mark-accent-opacity']).toBe('0.45');
  });

  it('keeps tokens.css in sync with the typed token manifest', () => {
    expect(tokensCss).toContain('@theme inline');

    const root = declarations(blockAfter(tokensCss, ':root {'));
    const expectedRoot = new Map<string, string>();

    for (const [family, shades] of Object.entries(colorPalette)) {
      for (const [shade, values] of Object.entries(shades)) {
        expectedRoot.set(`--mc-color-${family}-${shade}`, values.light);
      }
    }
    for (const [role, reference] of Object.entries(semanticColorRefs)) {
      expectedRoot.set(`--mc-color-${role}`, `var(--mc-color-${reference})`);
    }
    expectedRoot.set('--mc-font-family-display', fontFamilies.display.cssStack);
    expectedRoot.set('--mc-font-family-body', fontFamilies.body.cssStack);
    for (const [name, token] of Object.entries(typography)) {
      expectedRoot.set(`--mc-font-size-${name}`, token.size.mobile);
      expectedRoot.set(`--mc-font-weight-${name}`, String(token.weight));
      expectedRoot.set(`--mc-line-height-${name}`, token.lineHeight);
    }
    for (const [name, value] of Object.entries(spacing)) expectedRoot.set(`--mc-${name}`, value);
    for (const [name, values] of Object.entries(sizing)) expectedRoot.set(`--mc-${name}`, values.mobile);
    for (const [name, value] of Object.entries(radii)) expectedRoot.set(`--mc-${name}`, value);
    for (const [name, value] of Object.entries(borders)) expectedRoot.set(`--mc-${name}`, value);
    for (const [name, values] of Object.entries(shadows)) expectedRoot.set(`--mc-${name}`, values.light);
    for (const [name, token] of Object.entries(motion)) {
      expectedRoot.set(`--mc-motion-${name}-duration`, token.duration);
      expectedRoot.set(`--mc-motion-${name}-delay`, token.delay);
      expectedRoot.set(`--mc-motion-${name}-easing`, token.easing);
    }
    expectedRoot.set('--mc-layout-screen-margin', layout.screenMargin.mobile);
    expectedRoot.set('--mc-layout-tablet-max-width', layout['tablet-max-width']);
    for (const [name, value] of Object.entries(componentTokens)) {
      expectedRoot.set(`--mc-component-${name}`, value);
    }
    for (const [name, value] of Object.entries(brandTokens)) {
      expectedRoot.set(`--mc-${name}`, value);
    }

    expect(new Set(root.keys())).toEqual(new Set(expectedRoot.keys()));
    for (const [name, value] of expectedRoot) {
      expect(root.get(name), name).toBe(value);
    }
    for (const name of expectedRoot.keys()) {
      expect(tokensCss, `tokens.css declares ${name}`).toContain(`${name}:`);
    }
    for (const name of tokenNames) {
      expect(tokenNameSet.has(name)).toBe(true);
      expect(tokensCss, `tokens.css declares --mc-${name}`).toContain(`--mc-${name}:`);
    }

    const expectedDark = new Map<string, string>();
    for (const [family, shades] of Object.entries(colorPalette)) {
      for (const [shade, values] of Object.entries(shades)) {
        expectedDark.set(`--mc-color-${family}-${shade}`, values.dark);
      }
    }
    for (const [name, values] of Object.entries(shadows)) {
      expectedDark.set(`--mc-${name}`, values.dark);
    }
    const darkBlocks = [
      blockAfter(tokensCss, ':root:not([data-theme="light"]) {'),
      blockAfter(tokensCss, ':root[data-theme="dark"] {'),
    ];
    for (const block of darkBlocks) {
      const dark = declarations(block);
      expect(new Set(dark.keys())).toEqual(new Set(expectedDark.keys()));
      for (const [name, value] of expectedDark) {
        expect(dark.get(name), name).toBe(value);
      }
    }

    for (const device of ['phablet', 'tablet', 'desktop'] as const) {
      const media = blockAfter(tokensCss, `@media (min-width: ${breakpoints[device]}px)`);
      const adaptive = declarations(blockAfter(media, ':root {'));
      const expectedAdaptive = new Map<string, string>();
      for (const [name, token] of Object.entries(typography)) {
        expectedAdaptive.set(`--mc-font-size-${name}`, token.size[device]);
      }
      for (const [name, values] of Object.entries(sizing)) {
        expectedAdaptive.set(`--mc-${name}`, values[device]);
      }
      expectedAdaptive.set('--mc-layout-screen-margin', layout.screenMargin[device]);
      expect(new Set(adaptive.keys())).toEqual(new Set(expectedAdaptive.keys()));
      for (const [name, value] of expectedAdaptive) {
        expect(adaptive.get(name), `${device} ${name}`).toBe(value);
      }
    }

    // Every token reference in tokens.css must resolve to a registered token.
    const referenced = tokensCss.matchAll(/var\(\s*--mc-([a-z0-9-]+)/g);
    for (const match of referenced) {
      expect(tokenNameSet.has(match[1]), `unknown token reference --mc-${match[1]}`).toBe(true);
    }

    // Component tokens may only reference registered tokens (or the transparent keyword).
    for (const [name, value] of Object.entries(componentTokens)) {
      for (const match of value.matchAll(/var\(\s*--mc-([a-z0-9-]+)\s*\)/g)) {
        expect(tokenNameSet.has(match[1]), `${name} references --mc-${match[1]}`).toBe(true);
      }
    }
  });
});

describe('theme token resolver', () => {
  it('returns the custom-property reference for a registered token', () => {
    expect(themeToken('color-primary-700')).toBe('var(--mc-color-primary-700)');
    expect(themeToken('component-focus-ring-color')).toBe('var(--mc-component-focus-ring-color)');
    expect(hasThemeToken('space-4')).toBe(true);
  });

  it('reports a missing token by name instead of returning an inline fallback', () => {
    expect(hasThemeToken('color-does-not-exist')).toBe(false);
    expect(() => themeToken('color-does-not-exist')).toThrowError(MissingTokenError);
    expect(() => themeToken('color-does-not-exist')).toThrowError(
      /Missing design token "color-does-not-exist"/,
    );
  });
});
