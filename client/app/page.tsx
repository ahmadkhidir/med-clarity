import { BrandMark } from '@/components/BrandMark';

/**
 * Phase 0 foundation shell. Product screens (Welcome onward) arrive in their own phases; this
 * page proves the shell, theme tokens and App header render cleanly at every device class.
 */
export default function FoundationShellPage() {
  return (
    <main
      id="main-content"
      className="flex flex-1 items-center justify-center px-screen-margin py-space-7"
    >
      <section className="flex w-full max-w-tablet flex-col items-center gap-space-5 text-center">
        <BrandMark className="size-space-7 shrink-0" />
        <h1 className="font-display text-display text-text-primary">Know what your doctor said.</h1>
      </section>
    </main>
  );
}
