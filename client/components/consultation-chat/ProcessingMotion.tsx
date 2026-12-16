'use client';

import { useEffect, useState } from 'react';
import { RuntimeLoader, useRive } from '@rive-app/react-canvas';
import { CHAT_PROCESSING_STATUS } from '@/lib/transcript/transcriptCopy';

const processingMotionUrl = new URL(
  '../../../.assets/processing-motion/master.riv',
  import.meta.url,
).toString();
// Resolved from the pnpm store path pinned in pnpm-lock.yaml (@rive-app/canvas 2.60.0),
// mirroring the browser build's bundled Rive asset (NFR-018).
const riveWasmUrl = new URL(
  '../../../node_modules/.pnpm/@rive-app+canvas@2.60.0/node_modules/@rive-app/canvas/rive.wasm',
  import.meta.url,
).toString();

if (typeof window !== 'undefined') {
  // Load the Rive runtime from the bundled package instead of an external CDN
  // (NFR-018/NFR-032: no third-party runtime fetches from patient browsers).
  RuntimeLoader.setWasmUrl(riveWasmUrl);
  RuntimeLoader.setWasmFallbackUrl(null);
}

/**
 * Processing motion asset from `.assets/processing-motion/master.riv` (screen
 * 04-consultation-chat, branding.md Motion Direction).
 *
 * Under `prefers-reduced-motion: reduce` or the in-app `data-reduce-motion="true"` toggle the
 * loop is replaced by its settled static card frame instead of playing.
 */

export interface ProcessingMotionProps {
  className?: string;
}

export function useReducedMotionPreference(): boolean {
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const media = window.matchMedia?.('(prefers-reduced-motion: reduce)') ?? null;
    const sync = () => {
      const systemReduced = media?.matches ?? false;
      const appReduced = document.documentElement.dataset.reduceMotion === 'true';
      setReduced(systemReduced || appReduced);
    };
    sync();
    if (media) {
      if (typeof media.addEventListener === 'function') {
        media.addEventListener('change', sync);
        return () => media.removeEventListener('change', sync);
      }
      media.addListener?.(sync);
      return () => media.removeListener?.(sync);
    }
    const observer =
      typeof MutationObserver === 'function'
        ? new MutationObserver(sync)
        : null;
    observer?.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-reduce-motion'],
    });
    return () => observer?.disconnect();
  }, []);

  return reduced;
}

/** Settled card pose from `.assets/processing-motion/rive/scene.rml` using theme tokens. */
export function StaticProcessingFrame({ className }: ProcessingMotionProps) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 512 512"
      className={className}
      role="img"
      aria-label="Recording turning into a finished explanation card"
      focusable="false"
    >
      <rect
        x="76"
        y="142"
        width="360"
        height="228"
        rx="36"
        className="fill-surface stroke-primary-700"
        strokeWidth="6"
      />
      <rect x="124" y="187" width="44" height="10" rx="5" className="fill-primary-300" />
      <rect x="360" y="187" width="28" height="10" rx="5" className="fill-neutral-300" />
      <rect x="124" y="227" width="264" height="14" rx="7" className="fill-primary-700" />
      <rect x="124" y="269" width="216" height="14" rx="7" className="fill-primary-500" />
      <rect x="124" y="311" width="168" height="14" rx="7" className="fill-primary-700" />
    </svg>
  );
}

function RiveProcessingMotion({ className }: ProcessingMotionProps) {
  const { RiveComponent } = useRive({
    src: processingMotionUrl,
    stateMachine: 'State Machine 1',
    autoplay: true,
  });

  return (
    <div
      className={className}
      role="img"
      aria-label="Recording turning into a finished explanation card"
      data-processing-motion="rive"
    >
      <RiveComponent className="h-full w-full" />
    </div>
  );
}

export function ProcessingMotion({ className }: ProcessingMotionProps) {
  const reducedMotion = useReducedMotionPreference();
  if (reducedMotion) {
    return (
      <div className={className} data-processing-motion="static">
        <StaticProcessingFrame className="h-full w-full" />
      </div>
    );
  }
  return <RiveProcessingMotion className={className} />;
}

export function processingMotionLabel(): string {
  return CHAT_PROCESSING_STATUS;
}
