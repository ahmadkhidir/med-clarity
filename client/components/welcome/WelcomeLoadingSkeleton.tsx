import { WELCOME_LOADING_MESSAGE } from './welcomeCopy';

/**
 * Welcome screen Loading state: a skeleton for the title and actions behind the App
 * header (screen 01-welcome). A polite status announces the wait.
 */
export function WelcomeLoadingSkeleton() {
  return (
    <div role="status" aria-live="polite" className="flex flex-col gap-space-5">
      <span className="sr-only">{WELCOME_LOADING_MESSAGE}</span>

      <div aria-hidden="true" className="flex flex-col gap-space-3">
        <div className="h-space-7 w-3/4 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
        <div className="h-space-4 w-full rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
        <div className="h-space-4 w-5/6 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
      </div>

      <div
        aria-hidden="true"
        className="flex flex-col gap-space-3 rounded-lg border-1 border-primary-300 bg-primary-100 p-space-4"
      >
        <div className="h-space-4 w-full rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
        <div className="h-space-4 w-2/3 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
      </div>

      <div aria-hidden="true" className="flex flex-col gap-space-4">
        <div className="h-control w-full rounded-md bg-surface-secondary motion-safe:animate-pulse" />
        <div className="flex flex-col gap-space-2">
          <div className="h-space-4 w-1/3 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
          <div className="h-control w-full rounded-md bg-surface-secondary motion-safe:animate-pulse" />
        </div>
        <div className="h-control w-full rounded-md bg-surface-secondary motion-safe:animate-pulse" />
      </div>
    </div>
  );
}
