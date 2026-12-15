import { access, readFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';

/**
 * Serves the brand-mark application icons from `.assets/brand-mark` so Next.js metadata can
 * reference the ledger files without copying or editing `.assets/` (ASSETS.md brand-mark).
 */
const SLOTS: Record<string, { file: string; contentType: string }> = {
  'favicon.ico': { file: 'favicon.ico', contentType: 'image/x-icon' },
  'icon-180.png': { file: 'icon-180.png', contentType: 'image/png' },
  'icon-192.png': { file: 'icon-192.png', contentType: 'image/png' },
  'icon-512.png': { file: 'icon-512.png', contentType: 'image/png' },
  'master.svg': { file: 'master.svg', contentType: 'image/svg+xml' },
  'dark.svg': { file: 'dark.svg', contentType: 'image/svg+xml' },
};

async function resolveBrandMarkDirectory(): Promise<string> {
  const candidates = [
    resolve(process.cwd(), '..', '.assets', 'brand-mark'),
    resolve(process.cwd(), '.assets', 'brand-mark'),
  ];
  for (const candidate of candidates) {
    try {
      await access(join(candidate, 'master.svg'));
      return candidate;
    } catch {
      // Try the next layout (client working directory or repository root).
    }
  }
  throw new Error('Could not locate .assets/brand-mark');
}

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ slot: string }> },
): Promise<Response> {
  const { slot } = await params;
  const entry = SLOTS[slot];
  if (!entry) {
    return new Response('Not found', { status: 404 });
  }

  try {
    const directory = await resolveBrandMarkDirectory();
    const target = join(/* turbopackIgnore: true */ directory, entry.file);
    const data = await readFile(/* turbopackIgnore: true */ target);
    return new Response(new Uint8Array(data), {
      status: 200,
      headers: {
        'Content-Type': entry.contentType,
        'Cache-Control': 'public, max-age=31536000, immutable',
        'X-Content-Type-Options': 'nosniff',
      },
    });
  } catch {
    return new Response('Not found', { status: 404 });
  }
}
