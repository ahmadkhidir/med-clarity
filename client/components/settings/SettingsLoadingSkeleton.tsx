import { SETTINGS_LOADING_MESSAGE } from './settingsCopy';

/**
 * Settings Loading state: skeleton controls with the live preview below
 * (screen 06-settings). A polite status announces the wait (C-002).
 */
export function SettingsLoadingSkeleton() {
  return (
    <div role="status" aria-live="polite" className="flex flex-col gap-space-5">
      <span className="sr-only">{SETTINGS_LOADING_MESSAGE}</span>

      <div aria-hidden="true" className="flex flex-col gap-space-3">
        <div className="h-space-5 w-2/3 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
        <div className="h-space-4 w-full rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
      </div>

      <div aria-hidden="true" className="grid grid-cols-1 items-start gap-space-6 tablet:grid-cols-2">
        <div className="flex flex-col gap-space-5">
          <div className="flex flex-col gap-space-2">
            <div className="h-space-4 w-1/3 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
            <div className="h-control w-full rounded-md bg-surface-secondary motion-safe:animate-pulse" />
          </div>
          <div className="flex flex-col gap-space-2">
            <div className="h-space-4 w-1/4 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
            <div className="grid grid-cols-3 gap-space-2">
              <div className="h-control rounded-md bg-surface-secondary motion-safe:animate-pulse" />
              <div className="h-control rounded-md bg-surface-secondary motion-safe:animate-pulse" />
              <div className="h-control rounded-md bg-surface-secondary motion-safe:animate-pulse" />
            </div>
          </div>
          <div className="flex flex-col gap-space-3">
            <div className="h-control w-full rounded-lg bg-surface-secondary motion-safe:animate-pulse" />
            <div className="h-control w-full rounded-lg bg-surface-secondary motion-safe:animate-pulse" />
            <div className="h-control w-full rounded-lg bg-surface-secondary motion-safe:animate-pulse" />
          </div>
        </div>

        <div className="flex flex-col gap-space-4 rounded-lg border-1 border-neutral-300 bg-surface p-space-5">
          <div className="h-space-5 w-1/2 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
          <div className="h-space-4 w-full rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
          <div className="h-space-4 w-5/6 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
          <div className="h-control w-full rounded-md bg-surface-secondary motion-safe:animate-pulse" />
          <div className="h-control w-full rounded-md bg-surface-secondary motion-safe:animate-pulse" />
        </div>
      </div>
    </div>
  );
}