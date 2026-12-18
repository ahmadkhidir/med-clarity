import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import type { NextConfig } from 'next';

const PUBLIC_API_BASE_URL_KEY = 'NEXT_PUBLIC_API_BASE_URL';

// The repository root `.env` is the single local config file (`.env.example`):
// the server loads `../.env` (server/app/core/config.py), but Next.js only loads
// env files from `client/`, which has none. Expose that one public value to the
// client at config time so `next dev`, `next build`, and `next start` agree.
// Only this key is read: server-only values in the root file (DATABASE_URL,
// API keys, signing keys) never enter this process or the browser bundle.
// An explicit value already in the environment always wins, and a missing
// root `.env` leaves the client's localhost fallback untouched.
function loadPublicApiBaseUrlFromRootEnv(): void {
  if (process.env[PUBLIC_API_BASE_URL_KEY] !== undefined) {
    return;
  }

  let configDir: string;
  try {
    configDir = dirname(fileURLToPath(import.meta.url));
  } catch {
    configDir = __dirname;
  }
  const rootEnvPath = join(configDir, '..', '.env');
  if (!existsSync(rootEnvPath)) {
    return;
  }

  let contents: string;
  try {
    contents = readFileSync(rootEnvPath, 'utf8');
  } catch {
    return;
  }

  for (const rawLine of contents.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) {
      continue;
    }
    const assignment = line.startsWith('export ') ? line.slice('export '.length).trimStart() : line;
    const separator = assignment.indexOf('=');
    if (separator <= 0 || assignment.slice(0, separator).trim() !== PUBLIC_API_BASE_URL_KEY) {
      continue;
    }
    let value = assignment.slice(separator + 1).trim();
    if (
      (value.startsWith('"') && value.endsWith('"') && value.length >= 2) ||
      (value.startsWith("'") && value.endsWith("'") && value.length >= 2)
    ) {
      value = value.slice(1, -1);
    } else {
      value = value.split(/\s+#/)[0]?.trim() ?? '';
    }
    if (value) {
      process.env[PUBLIC_API_BASE_URL_KEY] = value;
    }
    return;
  }
}

loadPublicApiBaseUrlFromRootEnv();

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  // client/AGENTS.md is owned by the repository coordinator, not by Next.js CLI runs.
  agentRules: false,
  experimental: {
    agentUpgrade: false,
  },
  // Include the brand-mark ledger files in the traced server output for the icon route handler.
  outputFileTracingIncludes: {
    '/brand-mark/**': ['../.assets/brand-mark/**/*'],
  },
};

export default nextConfig;
