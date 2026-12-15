import js from '@eslint/js';
import nextPlugin from '@next/eslint-plugin-next';

/**
 * Lint config for the repository's pinned toolchain.
 *
 * ADR-002 pins TypeScript 7.0. eslint-config-next 16.5 (via typescript-eslint 8.76) rejects
 * TypeScript 7, so TypeScript/TSX files cannot be parsed by ESLint until typescript-eslint adds
 * TS 7 support. Type checking is covered by `next build`; Vitest covers logic. ESLint still
 * checks the JavaScript/MJS configuration files in this area.
 */
const nodeGlobals = {
  console: 'readonly',
  process: 'readonly',
  URL: 'readonly',
};

export default [
  {
    ignores: [
      '.next/**',
      'node_modules/**',
      'coverage/**',
      'playwright-report/**',
      'test-results/**',
      'next-env.d.ts',
      '**/*.ts',
      '**/*.tsx',
    ],
  },
  js.configs.recommended,
  {
    files: ['**/*.{js,mjs,cjs}'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: nodeGlobals,
    },
    plugins: {
      '@next/next': nextPlugin,
    },
    rules: {
      ...nextPlugin.configs.recommended.rules,
      ...nextPlugin.configs['core-web-vitals'].rules,
    },
  },
];
