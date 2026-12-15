import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { tokenNameSet } from './tokens';

export type TokenAuditRule =
  | 'inline-color'
  | 'inline-length'
  | 'arbitrary-utility'
  | 'inline-style'
  | 'missing-token';

export interface TokenAuditViolation {
  file: string;
  line: number;
  rule: TokenAuditRule;
  detail: string;
  excerpt: string;
}

const SCANNED_DIRECTORIES = ['app', 'components', 'lib'] as const;
const SCANNED_FILES = ['theme/globals.css'] as const;
const SCANNED_EXTENSIONS = ['.ts', '.tsx', '.css'] as const;

const HEX_COLOR = /#[0-9a-fA-F]{3,8}\b/g;
const COLOR_FUNCTION = /\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\s*\(/gi;
const RAW_LENGTH = /\b\d*\.?\d+(?:px|rem|em|pt|pc|cm|mm|in|ms|s)\b/gi;
const ARBITRARY_UTILITY = /[\w-]+-\[[^\]\s]+\]/g;
const INLINE_STYLE = /\bstyle\s*=/g;
const TOKEN_REFERENCE = /var\(\s*--mc-([a-z0-9-]+)\s*(?:,[^)]*)?\)/gi;

function stripComments(source: string): string {
  // Preserve line breaks so reported line numbers match the source file.
  const withoutBlockComments = source.replace(/\/\*[\s\S]*?\*\//g, (match) =>
    match.replace(/[^\n]/g, ' '),
  );
  return withoutBlockComments.replace(/(^|[^:])\/\/[^\n]*/g, (match, prefix: string) =>
    prefix + ' '.repeat(match.length - prefix.length),
  );
}

function collectFiles(rootDir: string): string[] {
  const files: string[] = [];

  function walk(directory: string): void {
    let entries: import('node:fs').Dirent<string>[];
    try {
      entries = readdirSync(directory, { withFileTypes: true, encoding: 'utf8' });
    } catch {
      return;
    }
    for (const entry of entries) {
      const name = entry.name;
      const fullPath = join(directory, name);
      if (entry.isDirectory()) {
        if (name === 'node_modules' || name === '.next') continue;
        walk(fullPath);
      } else if (
        entry.isFile() &&
        SCANNED_EXTENSIONS.some((extension) => name.endsWith(extension)) &&
        !/\.test\.[cm]?[jt]sx?$/.test(name)
      ) {
        files.push(fullPath);
      }
    }
  }

  for (const directory of SCANNED_DIRECTORIES) {
    walk(join(rootDir, directory));
  }
  for (const file of SCANNED_FILES) {
    const fullPath = join(rootDir, file);
    if (existsSync(fullPath)) {
      files.push(fullPath);
    }
  }

  return files;
}

function lineNumberAt(source: string, index: number): number {
  return source.slice(0, index).split('\n').length;
}

function addMatches(
  violations: TokenAuditViolation[],
  file: string,
  source: string,
  pattern: RegExp,
  rule: TokenAuditRule,
  detail: string,
): void {
  pattern.lastIndex = 0;
  for (const match of source.matchAll(pattern)) {
    const index = match.index ?? 0;
    const line = lineNumberAt(source, index);
    const excerpt = source.split('\n')[line - 1]?.trim() ?? '';
    violations.push({
      file,
      line,
      rule,
      detail: `${detail}: ${match[0].trim()}`,
      excerpt,
    });
  }
}

/**
 * Audit the Phase 0 foundation shell for inline design values. Raw colors, lengths, arbitrary
 * Tailwind values and inline styles are defects; every `var(--mc-*)` reference must resolve to a
 * token declared in client/theme/tokens.ts. Missing tokens are reported, never inlined.
 */
export function auditFoundationShell(rootDir: string): TokenAuditViolation[] {
  const violations: TokenAuditViolation[] = [];

  for (const fullPath of collectFiles(rootDir)) {
    const rawSource = readFileSync(fullPath, 'utf8');
    const source = stripComments(rawSource);
    const file = relative(rootDir, fullPath).split(sep).join('/');

    addMatches(violations, file, source, HEX_COLOR, 'inline-color', 'Inline hex color');
    addMatches(violations, file, source, COLOR_FUNCTION, 'inline-color', 'Inline color function');
    addMatches(violations, file, source, RAW_LENGTH, 'inline-length', 'Inline dimension');
    addMatches(violations, file, source, ARBITRARY_UTILITY, 'arbitrary-utility', 'Arbitrary utility value');
    addMatches(violations, file, source, INLINE_STYLE, 'inline-style', 'Inline style attribute');

    TOKEN_REFERENCE.lastIndex = 0;
    for (const match of source.matchAll(TOKEN_REFERENCE)) {
      const token = match[1];
      if (!tokenNameSet.has(token)) {
        const index = match.index ?? 0;
        const line = lineNumberAt(source, index);
        violations.push({
          file,
          line,
          rule: 'missing-token',
          detail: `Missing design token --mc-${token}; report it and add it to client/theme instead of inlining a value`,
          excerpt: source.split('\n')[line - 1]?.trim() ?? '',
        });
      }
    }
  }

  return violations;
}

export function formatTokenAuditViolations(violations: readonly TokenAuditViolation[]): string {
  return violations
    .map((violation) => `${violation.file}:${violation.line} [${violation.rule}] ${violation.detail} — ${violation.excerpt}`)
    .join('\n');
}
