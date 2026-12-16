import { CHAT_LOADING_MESSAGE, CHAT_TITLE } from '@/lib/transcript/transcriptCopy';

const SKELETON_LINES = [0, 1, 2] as const;

/**
 * Consultation Chat Loading state: title placeholder and transcript skeleton (screen
 * 04-consultation-chat). `aria-busy` and a polite status announce the wait; no explanation
 * appears before it is grounded.
 */
export function ChatLoadingSkeleton() {
  return (
    <div role="status" aria-live="polite" className="flex flex-col gap-space-5">
      <span className="sr-only">{CHAT_LOADING_MESSAGE}</span>

      <section aria-labelledby="consultation-title" className="flex flex-col gap-space-2">
        <h1
          id="consultation-title"
          className="font-display text-heading-lg text-primary-900"
        >
          {CHAT_TITLE}
        </h1>
        <div
          aria-hidden="true"
          className="h-space-4 w-1/3 rounded-sm bg-surface-secondary motion-safe:animate-pulse"
        />
      </section>

      <div
        aria-hidden="true"
        className="flex flex-col gap-space-4 rounded-lg border-1 border-neutral-300 bg-surface p-space-4 shadow-1"
      >
        {SKELETON_LINES.map((line) => (
          <div key={line} className="flex flex-col gap-space-2">
            <div className="flex items-center justify-between gap-space-3">
              <div className="h-space-4 w-1/4 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
              <div className="h-space-4 w-1/6 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
            </div>
            <div className="h-space-4 w-full rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
            {line === 1 && (
              <div className="h-space-4 w-2/3 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
