import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { auditFoundationShell, formatTokenAuditViolations } from './token-audit';

const clientRoot = process.cwd();

describe('foundation shell token audit (NFR-034)', () => {
  it('finds no inline design values or missing token references in the foundation shell', () => {
    const violations = auditFoundationShell(clientRoot);
    expect(formatTokenAuditViolations(violations)).toBe('');
  });

  it('reports every kind of inline design value and missing token with file and line', () => {
    const fixtureRoot = mkdtempSync(join(tmpdir(), 'medclarity-token-audit-'));
    try {
      mkdirSync(join(fixtureRoot, 'app'), { recursive: true });
      writeFileSync(
        join(fixtureRoot, 'app', 'Bad.tsx'),
        [
          'export function Bad() {',
          '  return (',
          '    <div',
          '      className="min-h-[44px] gap-[12px]"',
          '      style={{ color: "red" }}',
          '    >',
          '      <p className="text-[#A1261B] p-[16px]">Bad</p>',
          '      <span style={{ color: "rgb(1, 2, 3)", margin: "12px" }}>Bad</span>',
          '      <i style={{ color: "var(--mc-color-does-not-exist)" }} />',
          '    </div>',
          '  );',
          '}',
          '',
        ].join('\n'),
      );

      const violations = auditFoundationShell(fixtureRoot);
      const rules = new Set(violations.map((violation) => violation.rule));
      expect(rules).toEqual(
        new Set(['inline-color', 'inline-length', 'arbitrary-utility', 'inline-style', 'missing-token']),
      );

      const missing = violations.find((violation) => violation.rule === 'missing-token');
      expect(missing).toMatchObject({ file: 'app/Bad.tsx', line: 9 });
      expect(missing?.detail).toContain('--mc-color-does-not-exist');
      expect(missing?.excerpt).toContain('var(--mc-color-does-not-exist)');

      for (const violation of violations) {
        expect(violation.file).toBe('app/Bad.tsx');
        expect(violation.line).toBeGreaterThan(0);
        expect(violation.excerpt.length).toBeGreaterThan(0);
      }
    } finally {
      rmSync(fixtureRoot, { recursive: true, force: true });
    }
  });
});
