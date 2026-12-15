import type { NextConfig } from 'next';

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
