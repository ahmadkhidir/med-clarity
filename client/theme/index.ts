import { tokenNameSet } from './tokens';

/**
 * Error raised when code asks for a design token that does not exist.
 * Missing tokens are reported by name and never replaced with an inline fallback (NFR-034).
 */
export class MissingTokenError extends Error {
  readonly token: string;

  constructor(token: string) {
    super(`Missing design token "${token}". Add it to client/theme/tokens.ts and tokens.css; never inline a raw value.`);
    this.name = 'MissingTokenError';
    this.token = token;
  }
}

/**
 * Return the CSS custom-property reference for a registered `--mc-*` token.
 * Accepts a token name without the `--mc-` prefix, e.g. `color-primary-700`.
 */
export function themeToken(name: string): string {
  if (!tokenNameSet.has(name)) {
    throw new MissingTokenError(name);
  }
  return `var(--mc-${name})`;
}

export function hasThemeToken(name: string): boolean {
  return tokenNameSet.has(name);
}
