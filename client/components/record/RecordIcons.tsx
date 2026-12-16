/**
 * Lucide outline icons for the Record screen (ISC licence, 24 grid, 2 stroke).
 * Iconography direction: branding.md Asset Style Guide.
 */

export interface RecordIconProps {
  className?: string;
}

function baseProps(className?: string) {
  return {
    xmlns: 'http://www.w3.org/2000/svg',
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 2,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    className,
    'aria-hidden': true,
    focusable: false,
  };
}

export function MicrophoneIcon({ className }: RecordIconProps) {
  return (
    <svg {...baseProps(className)}>
      <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
      <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
      <line x1="12" x2="12" y1="19" y2="22" />
    </svg>
  );
}

export function PauseIcon({ className }: RecordIconProps) {
  return (
    <svg {...baseProps(className)}>
      <rect x="14" y="4" width="4" height="16" rx="1" />
      <rect x="6" y="4" width="4" height="16" rx="1" />
    </svg>
  );
}

export function PlayIcon({ className }: RecordIconProps) {
  return (
    <svg {...baseProps(className)}>
      <polygon points="6 3 20 12 6 21 6 3" />
    </svg>
  );
}

export function StopIcon({ className }: RecordIconProps) {
  return (
    <svg {...baseProps(className)}>
      <rect width="14" height="14" x="5" y="5" rx="2" />
    </svg>
  );
}

export function UploadIcon({ className }: RecordIconProps) {
  return (
    <svg {...baseProps(className)}>
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="17 8 12 3 7 8" />
      <line x1="12" x2="12" y1="3" y2="15" />
    </svg>
  );
}

export function CheckIcon({ className }: RecordIconProps) {
  return (
    <svg {...baseProps(className)}>
      <path d="M20 6 9 17l-5-5" />
    </svg>
  );
}

export function WifiOffIcon({ className }: RecordIconProps) {
  return (
    <svg {...baseProps(className)}>
      <path d="M12 20h.01" />
      <path d="M8.5 16.429a5 5 0 0 1 7 0" />
      <path d="M5 12.859a10 10 0 0 1 5.17-2.69" />
      <path d="M19 12.859a10 10 0 0 0-2.007-1.523" />
      <path d="M2 8.82a15 15 0 0 1 4.177-2.643" />
      <path d="M22 8.82a15 15 0 0 0-11.288-3.764" />
      <path d="m2 2 20 20" />
    </svg>
  );
}

export function AlertCircleIcon({ className }: RecordIconProps) {
  return (
    <svg {...baseProps(className)}>
      <circle cx="12" cy="12" r="10" />
      <path d="M12 8v4" />
      <path d="M12 16h.01" />
    </svg>
  );
}

export function AlertTriangleIcon({ className }: RecordIconProps) {
  return (
    <svg {...baseProps(className)}>
      <path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z" />
      <path d="M12 9v4" />
      <path d="M12 17h.01" />
    </svg>
  );
}

export function LoaderCircleIcon({ className }: RecordIconProps) {
  return (
    <svg {...baseProps(className)}>
      <path d="M21 12a9 9 0 1 1-6.219-8.56" />
    </svg>
  );
}
