/**
 * Lucide outline icon for the History deleted notice (ISC licence, 24 grid, 2 stroke).
 * Iconography direction: branding.md Asset Style Guide.
 */

export interface HistoryIconProps {
  className?: string;
}

export function CheckCircleIcon({ className }: HistoryIconProps) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
      focusable="false"
    >
      <circle cx="12" cy="12" r="10" />
      <path d="m9 12 2 2 4-4" />
    </svg>
  );
}