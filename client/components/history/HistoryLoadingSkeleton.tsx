import { HISTORY_LOADING_MESSAGE } from '@/lib/history/historyCopy';

const SKELETON_ROWS = [0, 1, 2] as const;

/**
 * History screen Loading state: skeleton rows under the title (screen 05-history).
 * A polite status announces the wait while the consultation list loads (C-005).
 */
export function HistoryLoadingSkeleton() {
  return (
    <div role="status" aria-live="polite" className="flex flex-col gap-space-4">
      <span className="sr-only">{HISTORY_LOADING_MESSAGE}</span>
      {SKELETON_ROWS.map((row) => (
        <div
          key={row}
          aria-hidden="true"
          className="flex flex-col gap-space-3 rounded-lg border-1 border-neutral-300 bg-surface p-space-4 shadow-1"
        >
          <div className="h-space-4 w-1/3 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
          <div className="h-space-4 w-full rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
          <div className="h-space-4 w-2/5 rounded-sm bg-surface-secondary motion-safe:animate-pulse" />
          <div className="h-control w-full rounded-md bg-surface-secondary motion-safe:animate-pulse" />
        </div>
      ))}
    </div>
  );
}