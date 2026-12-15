import { CONSENT_INTRO, CONSENT_LOADING_MESSAGE, CONSENT_TITLE } from './consentCopy';

const SKELETON_LINES = [0, 1, 2, 3] as const;

/**
 * Consent screen Loading state: static title plus skeletons for the summary and actions
 * (screen 02-consent). `aria-busy` and a polite status announce the wait.
 */
export function ConsentLoadingSkeleton() {
  return (
    <div role="status" aria-live="polite" className="flex flex-col gap-space-5">
      <span className="sr-only">{CONSENT_LOADING_MESSAGE}</span>

      <section aria-labelledby="consent-title" className="flex flex-col gap-space-4">
        <div className="flex flex-col gap-space-2">
          <h1
            id="consent-title"
            className="text-balance font-display text-heading-lg text-primary-900"
          >
            {CONSENT_TITLE}
          </h1>
          <p className="text-pretty font-body text-body-md text-text-secondary">{CONSENT_INTRO}</p>
        </div>

        <div
          aria-hidden="true"
          className="flex flex-col gap-space-4 rounded-lg border-1 border-neutral-300 bg-surface p-space-5 shadow-1"
        >
          <div className="h-space-5 w-1/2 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
          {SKELETON_LINES.map((line) => (
            <div key={line} className="flex items-start gap-space-3">
              <div className="size-icon shrink-0 rounded-full bg-surface-secondary motion-safe:animate-pulse" />
              <div className="h-space-4 flex-1 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
            </div>
          ))}
          <div className="h-touch-target w-1/2 rounded-md bg-surface-secondary motion-safe:animate-pulse" />
        </div>
      </section>

      <div
        aria-hidden="true"
        className="flex flex-col gap-space-3 rounded-lg border-1 border-primary-300 bg-primary-100 p-space-4"
      >
        <div className="h-space-4 w-1/3 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
        <div className="h-space-4 w-full rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
      </div>

      <div aria-hidden="true" className="flex flex-col gap-space-3">
        <div className="h-control w-full rounded-lg bg-surface-secondary motion-safe:animate-pulse" />
        <div className="h-control w-full rounded-md bg-surface-secondary motion-safe:animate-pulse" />
        <div className="h-control w-full rounded-md bg-surface-secondary motion-safe:animate-pulse" />
      </div>
    </div>
  );
}
