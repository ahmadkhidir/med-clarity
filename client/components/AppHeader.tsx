import Link from 'next/link';
import { BrandMark } from '@/components/BrandMark';
import { HistoryIcon, SettingsIcon } from '@/components/HeaderIcons';

/**
 * Shared App header from docs/MedClarity/screens.md Component Library and the Stitch
 * MedClarity App Header design: product name, History link, Settings link.
 * On Mobile and Phablet the link labels are visually hidden to protect the
 * narrow targets (including at the extra-large text size, FEAT-012) while the
 * accessible names stay intact; labels appear from Tablet upward.
 */
export function AppHeader() {
  return (
    <header className="sticky top-0 z-20 border-b-1 border-app-header-border bg-app-header-background">
      <div className="mx-auto flex w-full max-w-tablet items-center justify-between gap-space-3 px-screen-margin py-space-3">
        <Link
          href="/"
          aria-label="MedClarity home"
          className="inline-flex min-h-touch-target items-center gap-space-2 rounded-md pr-space-2 text-app-header-text"
        >
          <BrandMark decorative className="size-app-header-mark shrink-0" />
          <span className="font-display text-heading-md">MedClarity</span>
        </Link>

        <nav aria-label="Primary navigation" className="flex items-center gap-space-2">
          <Link
            href="/consultations"
            aria-label="History"
            className="inline-flex min-h-touch-target min-w-touch-target items-center justify-center gap-space-2 rounded-md px-space-3 text-label text-app-header-nav-text transition-colors hover:bg-app-header-nav-background-hover hover:text-app-header-nav-text-hover"
          >
            <HistoryIcon className="size-icon shrink-0" />
            <span className="hidden tablet:inline" aria-hidden="true">
              History
            </span>
          </Link>
          <Link
            href="/settings"
            aria-label="Settings"
            className="inline-flex min-h-touch-target min-w-touch-target items-center justify-center gap-space-2 rounded-md px-space-3 text-label text-app-header-nav-text transition-colors hover:bg-app-header-nav-background-hover hover:text-app-header-nav-text-hover"
          >
            <SettingsIcon className="size-icon shrink-0" />
            <span className="hidden tablet:inline" aria-hidden="true">
              Settings
            </span>
          </Link>
        </nav>
      </div>
    </header>
  );
}
