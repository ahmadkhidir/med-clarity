import { access, readFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';

/**
 * Serves the empty-history illustration from `.assets/empty-history-illustration` so the
 * History screen renders the ledger file (ASSETS.md empty-history-illustration, FEAT-011)
 * without copying or editing `.assets/`.
 */
const SLOTS: Record<string, { file: string; contentType: string }> = {
  'master.svg': { file: 'master.svg', contentType: 'image/svg+xml' },
};

async function resolveIllustrationDirectory(): Promise<string> {
  const candidates = [
    resolve(process.cwd(), '..', '.assets', 'empty-history-illustration'),
    resolve(process.cwd(), '.assets', 'empty-history-illustration'),
  ];
  for (const candidate of candidates) {
    try {
      await access(join(candidate, 'master.svg'));
      return candidate;
    } catch {
      // Try the next layout (client working directory or repository root).
    }
  }
  throw new Error('Could not locate .assets/empty-history-illustration');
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
    const directory = await resolveIllustrationDirectory();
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