/**
 * MedClarity design tokens.
 *
 * Source of truth: docs/MedClarity/branding.md (Design System, Responsive & Device Targets,
 * Accessibility, Asset Style Guide) and the Stitch MedClarity Design System
 * (projects/17458754848807280155) for motion and component aliases.
 *
 * This module is the typed token manifest. `client/theme/tokens.css` carries the CSS custom
 * properties and Tailwind `@theme` wiring; `tokens.test.ts` keeps both in sync with branding.md.
 */

export type ThemeMode = 'light' | 'dark';

export const deviceClasses = [
  {
    id: 'mobile',
    minWidth: 0,
    maxWidth: 439,
    input: 'Touch',
    posture: 'Single column, full width, composer pinned to the bottom',
  },
  {
    id: 'phablet',
    minWidth: 440,
    maxWidth: 767,
    input: 'Touch',
    posture: 'Single column, full width, 16 px side margins, composer pinned to the bottom',
  },
  {
    id: 'tablet',
    minWidth: 768,
    maxWidth: 1023,
    input: 'Touch and pointer',
    posture: 'Single centered column, max 720 px, evidence in a slide-over sheet',
  },
  {
    id: 'desktop',
    minWidth: 1024,
    input: 'Pointer and keyboard',
    posture: 'Two panes: conversation on the left, evidence on the right',
  },
] as const;

export type DeviceClass = (typeof deviceClasses)[number]['id'];

export const breakpoints = {
  mobile: 0,
  phablet: 440,
  tablet: 768,
  desktop: 1024,
} as const;

export const colorPalette = {
  primary: {
    900: { light: '#062B28', dark: '#D9F5F0' },
    700: { light: '#0A4A45', dark: '#9FE3D9' },
    500: { light: '#0F7A72', dark: '#3CC7B8' },
    300: { light: '#86D4CA', dark: '#1E615A' },
    100: { light: '#E4F5F2', dark: '#0B3834' },
  },
  neutral: {
    900: { light: '#182220', dark: '#F3F8F7' },
    700: { light: '#384744', dark: '#CBD8D5' },
    500: { light: '#6C7E7A', dark: '#92A5A1' },
    300: { light: '#D5E2DF', dark: '#354744' },
    100: { light: '#F5FAF9', dark: '#172523' },
  },
  error: {
    900: { light: '#5C1610', dark: '#FFDAD6' },
    700: { light: '#A1261B', dark: '#FFB4AB' },
    500: { light: '#D53F32', dark: '#FF8A7E' },
    300: { light: '#FFB8B0', dark: '#8E2F27' },
    100: { light: '#FFE6E2', dark: '#40100C' },
  },
  warning: {
    900: { light: '#4A2A00', dark: '#FFE2B8' },
    700: { light: '#8A5200', dark: '#FFC46B' },
    500: { light: '#C77C00', dark: '#F0A020' },
    300: { light: '#FFD79A', dark: '#7A4A00' },
    100: { light: '#FFF3DC', dark: '#3A2400' },
  },
} as const;

export type ColorFamily = keyof typeof colorPalette;
export type ColorShade = keyof (typeof colorPalette)['primary'];

export type PaletteReference = `${ColorFamily}-${ColorShade}`;

/** Role aliases from branding.md Color Palette. Values resolve from the palette per mode. */
export const semanticColorRefs = {
  surface: 'neutral-100',
  'surface-secondary': 'neutral-300',
  'text-primary': 'neutral-900',
  'text-secondary': 'neutral-700',
  border: 'neutral-500',
  'theme-color': 'primary-700',
} as const satisfies Record<string, PaletteReference>;

export type SemanticColorRole = keyof typeof semanticColorRefs;

export function splitPaletteReference(reference: PaletteReference): {
  family: ColorFamily;
  shade: ColorShade;
} {
  const [family, shade] = reference.split('-') as [ColorFamily, ColorShade];
  return { family, shade };
}

export function resolvePaletteColor(reference: PaletteReference, mode: ThemeMode): string {
  const { family, shade } = splitPaletteReference(reference);
  return colorPalette[family][shade][mode];
}

export function resolveSemanticColor(role: SemanticColorRole, mode: ThemeMode): string {
  return resolvePaletteColor(semanticColorRefs[role], mode);
}

export const fontFamilies = {
  display: {
    family: 'Noto Sans Display',
    fallback: ['system-ui', 'sans-serif'],
    cssStack: 'var(--font-noto-sans-display, "Noto Sans Display"), "Noto Sans Display", system-ui, sans-serif',
  },
  body: {
    family: 'Noto Sans',
    fallback: ['system-ui', 'sans-serif'],
    cssStack: 'var(--font-noto-sans, "Noto Sans"), "Noto Sans", system-ui, sans-serif',
  },
} as const;

type AdaptiveValue = Record<DeviceClass, string>;

export const typography = {
  display: {
    family: 'display',
    size: { mobile: '28px', phablet: '30px', tablet: '34px', desktop: '40px' },
    weight: 700,
    lineHeight: '1.1',
  },
  'heading-lg': {
    family: 'display',
    size: { mobile: '22px', phablet: '24px', tablet: '26px', desktop: '30px' },
    weight: 700,
    lineHeight: '1.15',
  },
  'heading-md': {
    family: 'display',
    size: { mobile: '18px', phablet: '19px', tablet: '20px', desktop: '22px' },
    weight: 600,
    lineHeight: '1.25',
  },
  'body-lg': {
    family: 'body',
    size: { mobile: '18px', phablet: '18px', tablet: '18px', desktop: '18px' },
    weight: 400,
    lineHeight: '1.5',
  },
  'body-md': {
    family: 'body',
    size: { mobile: '16px', phablet: '16px', tablet: '16px', desktop: '16px' },
    weight: 400,
    lineHeight: '1.5',
  },
  label: {
    family: 'body',
    size: { mobile: '14px', phablet: '14px', tablet: '14px', desktop: '14px' },
    weight: 500,
    lineHeight: '1.3',
  },
  caption: {
    family: 'body',
    size: { mobile: '12px', phablet: '12px', tablet: '12px', desktop: '12px' },
    weight: 400,
    lineHeight: '1.4',
  },
} as const satisfies Record<
  string,
  {
    family: keyof typeof fontFamilies;
    size: AdaptiveValue;
    weight: number;
    lineHeight: string;
  }
>;

export type TypographyToken = keyof typeof typography;

export const spacing = {
  'space-1': '4px',
  'space-2': '8px',
  'space-3': '12px',
  'space-4': '16px',
  'space-5': '24px',
  'space-6': '32px',
  'space-7': '48px',
  'space-8': '64px',
} as const;

export type SpacingToken = keyof typeof spacing;

export const sizing = {
  'control-height': { mobile: '52px', phablet: '52px', tablet: '48px', desktop: '44px' },
  'control-sm': { mobile: '44px', phablet: '44px', tablet: '44px', desktop: '36px' },
  'touch-target': { mobile: '44px', phablet: '44px', tablet: '44px', desktop: '36px' },
  'icon-size': { mobile: '24px', phablet: '24px', tablet: '24px', desktop: '24px' },
} as const satisfies Record<string, AdaptiveValue>;

export type SizingToken = keyof typeof sizing;

export const radii = {
  'radius-sm': '8px',
  'radius-md': '12px',
  'radius-lg': '20px',
  'radius-xl': '28px',
  'radius-full': '999px',
} as const;

export type RadiusToken = keyof typeof radii;

export const borders = {
  'border-1': '1px',
  'border-2': '2px',
} as const;

export type BorderToken = keyof typeof borders;

export const shadows = {
  'shadow-1': {
    light: '0 1px 2px rgba(6, 43, 40, 0.06), 0 1px 3px rgba(6, 43, 40, 0.08)',
    dark: '0 1px 2px rgba(0, 0, 0, 0.5)',
  },
  'shadow-2': {
    light: '0 6px 16px rgba(6, 43, 40, 0.10)',
    dark: '0 6px 16px rgba(0, 0, 0, 0.55)',
  },
  'shadow-3': {
    light: '0 16px 40px rgba(6, 43, 40, 0.14)',
    dark: '0 16px 40px rgba(0, 0, 0, 0.65)',
  },
  'shadow-4': {
    light: '0 28px 72px rgba(6, 43, 40, 0.20)',
    dark: '0 28px 72px rgba(0, 0, 0, 0.75)',
  },
} as const satisfies Record<string, Record<ThemeMode, string>>;

export type ShadowToken = keyof typeof shadows;

/** Motion tokens from the Stitch MedClarity Design System (Motion & Micro-interaction). */
export const motion = {
  'state-change': { duration: '180ms', delay: '0ms', easing: 'ease-out' },
  'surface-enter': { duration: '240ms', delay: '0ms', easing: 'cubic-bezier(0.2, 0, 0, 1)' },
  'surface-exit': { duration: '180ms', delay: '0ms', easing: 'cubic-bezier(0.3, 0, 1, 1)' },
  'ambient-breathe': { duration: '3000ms', delay: '0ms', easing: 'ease-in-out' },
} as const;

export type MotionToken = keyof typeof motion;

/** Layout tokens derived from branding.md Responsive & Device Targets. */
export const layout = {
  screenMargin: {
    mobile: 'var(--mc-space-5)',
    phablet: 'var(--mc-space-4)',
    tablet: 'var(--mc-space-5)',
    desktop: 'var(--mc-space-6)',
  } satisfies AdaptiveValue,
  'tablet-max-width': '720px',
} as const;

/**
 * Component tokens alias the base palette, type, spacing, radius, shadow and motion tokens for
 * the shared component library in docs/MedClarity/screens.md and the Stitch Design System.
 */
export const componentTokens = {
  'focus-ring-color': 'var(--mc-color-primary-500)',
  'focus-ring-width': 'var(--mc-border-2)',
  'focus-ring-offset': '2px',
  'icon-default': 'var(--mc-color-neutral-700)',
  'icon-active': 'var(--mc-color-primary-700)',
  'icon-disabled': 'var(--mc-color-neutral-500)',
  'app-header-background': 'var(--mc-color-surface)',
  'app-header-border': 'var(--mc-color-neutral-300)',
  'app-header-text': 'var(--mc-color-primary-900)',
  'app-header-nav-text': 'var(--mc-color-text-secondary)',
  'app-header-nav-text-hover': 'var(--mc-color-primary-700)',
  'app-header-nav-background-hover': 'var(--mc-color-primary-100)',
  'app-header-mark-size': 'var(--mc-space-6)',
  'button-primary-background': 'var(--mc-color-primary-700)',
  'button-primary-text': 'var(--mc-color-primary-100)',
  'button-primary-background-hover': 'var(--mc-color-primary-900)',
  'button-secondary-background': 'var(--mc-color-primary-100)',
  'button-secondary-text': 'var(--mc-color-primary-900)',
  'button-secondary-border': 'var(--mc-color-primary-300)',
  'button-secondary-background-hover': 'var(--mc-color-primary-300)',
  'button-tertiary-background': 'transparent',
  'button-tertiary-text': 'var(--mc-color-primary-700)',
  'button-tertiary-background-hover': 'var(--mc-color-primary-100)',
  'button-destructive-background': 'var(--mc-color-error-700)',
  'button-destructive-text': 'var(--mc-color-error-100)',
  'button-destructive-background-hover': 'var(--mc-color-error-900)',
  'button-disabled-background': 'var(--mc-color-neutral-300)',
  'button-disabled-text': 'var(--mc-color-neutral-700)',
  'button-radius': 'var(--mc-radius-md)',
  'button-transition-duration': 'var(--mc-motion-state-change-duration)',
  'button-transition-easing': 'var(--mc-motion-state-change-easing)',
  'input-background': 'var(--mc-color-surface)',
  'input-text': 'var(--mc-color-text-primary)',
  'input-placeholder': 'var(--mc-color-neutral-500)',
  'input-border': 'var(--mc-color-border)',
  'input-border-focus': 'var(--mc-color-primary-500)',
  'input-border-error': 'var(--mc-color-error-500)',
  'input-radius': 'var(--mc-radius-sm)',
  'card-background': 'var(--mc-color-surface)',
  'card-border': 'var(--mc-color-border)',
  'card-radius': 'var(--mc-radius-lg)',
  'card-shadow': 'var(--mc-shadow-1)',
  'card-padding': 'var(--mc-space-4)',
  'sheet-background': 'var(--mc-color-surface)',
  'sheet-border': 'var(--mc-color-neutral-300)',
  'sheet-radius': 'var(--mc-radius-lg)',
  'sheet-shadow': 'var(--mc-shadow-3)',
  'sheet-padding': 'var(--mc-space-5)',
  'dialog-background': 'var(--mc-color-surface)',
  'dialog-border': 'var(--mc-color-neutral-300)',
  'dialog-radius': 'var(--mc-radius-lg)',
  'dialog-shadow': 'var(--mc-shadow-3)',
  'dialog-padding': 'var(--mc-space-5)',
  'evidence-quote-background': 'var(--mc-color-primary-100)',
  'evidence-quote-border': 'var(--mc-color-primary-300)',
  'evidence-quote-icon': 'var(--mc-color-primary-700)',
  'audio-player-background': 'var(--mc-color-primary-100)',
  'audio-player-border': 'var(--mc-color-primary-300)',
  'audio-player-play-background': 'var(--mc-color-primary-700)',
  'audio-player-play-text': 'var(--mc-color-primary-100)',
  'audio-player-progress-track': 'var(--mc-color-neutral-300)',
  'audio-player-progress-fill': 'var(--mc-color-primary-500)',
  'badge-confirmed-background': 'var(--mc-color-primary-100)',
  'badge-confirmed-text': 'var(--mc-color-primary-900)',
  'badge-warning-background': 'var(--mc-color-warning-100)',
  'badge-warning-border': 'var(--mc-color-warning-300)',
  'badge-warning-text': 'var(--mc-color-warning-900)',
  'badge-error-background': 'var(--mc-color-error-100)',
  'badge-error-border': 'var(--mc-color-error-300)',
  'badge-error-text': 'var(--mc-color-error-900)',
} as const;

export type ComponentToken = keyof typeof componentTokens;

/** Brand-mark asset tokens from .assets/ASSETS.md brand-mark prompt. */
export const brandTokens = {
  'brand-mark-accent-opacity': '0.45',
} as const;

export type BrandToken = keyof typeof brandTokens;

/** Every `--mc-*` variable name (without the `--mc-` prefix) the theme declares. */
export const tokenNames: readonly string[] = [
  ...Object.entries(colorPalette).flatMap(([family, shades]) =>
    Object.keys(shades).map((shade) => `color-${family}-${shade}`),
  ),
  ...Object.keys(semanticColorRefs).map((role) => `color-${role}`),
  'font-family-display',
  'font-family-body',
  ...Object.keys(typography).flatMap((token) => [
    `font-size-${token}`,
    `font-weight-${token}`,
    `line-height-${token}`,
  ]),
  ...Object.keys(spacing),
  ...Object.keys(sizing),
  ...Object.keys(radii),
  ...Object.keys(borders),
  ...Object.keys(shadows),
  ...Object.keys(motion).flatMap((token) => [
    `motion-${token}-duration`,
    `motion-${token}-delay`,
    `motion-${token}-easing`,
  ]),
  'layout-screen-margin',
  'layout-tablet-max-width',
  ...Object.keys(componentTokens).map((token) => `component-${token}`),
  ...Object.keys(brandTokens),
];

export const tokenNameSet: ReadonlySet<string> = new Set(tokenNames);

/** CSS custom property value for typography sizes per device class. */
export const adaptiveTypographyTokens = Object.entries(typography).map(([name, token]) => ({
  name: `font-size-${name}`,
  values: token.size,
}));

export const adaptiveSizingTokens = Object.entries(sizing).map(([name, values]) => ({
  name,
  values,
}));
