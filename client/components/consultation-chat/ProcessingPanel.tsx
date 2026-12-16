'use client';

import {
  CHAT_PROCESSING_STEPS,
  CHAT_STEP_IN_PROGRESS_LABEL,
  CHAT_STEP_WAITING_LABEL,
} from '@/lib/transcript/transcriptCopy';
import { SUMMARY_STEP_DONE_LABEL } from '@/lib/summary/summaryCopy';
import { ProcessingMotion } from './ProcessingMotion';
import styles from './ConsultationChat.module.css';

/**
 * Processing status card shared by the transcription Processing state and the FEAT-004
 * Extraction pending state (screen 04-consultation-chat, C-006, C-017). Shows the three
 * ordered steps with the current step marked, the Processing motion asset, and its settled
 * static frame under reduced motion.
 */

export interface ProcessingPanelProps {
  title: string;
  note: string;
  status: string;
  activeStepIndex: number;
}

export function ProcessingPanel({
  title,
  note,
  status,
  activeStepIndex,
}: ProcessingPanelProps) {
  return (
    <section
      aria-labelledby="processing-title"
      className="flex flex-col gap-space-5 rounded-xl border-1 border-neutral-300 bg-surface p-space-5 shadow-1"
    >
      <div className="flex flex-col items-center gap-space-3 text-center">
        <ProcessingMotion className={`${styles.motionFrame} mx-auto`} />
        <div className="flex flex-col gap-space-2">
          <h2 id="processing-title" className="font-display text-heading-md text-primary-900">
            {title}
          </h2>
          <p className="text-pretty font-body text-body-md text-text-secondary">{note}</p>
        </div>
        <p role="status" aria-live="polite" className="font-body text-label text-primary-700">
          {status}
        </p>
      </div>

      <ol aria-label="Processing steps" className="flex w-full flex-col gap-space-3">
        {CHAT_PROCESSING_STEPS.map((step, index) => {
          const active = index === activeStepIndex;
          const complete = index < activeStepIndex;
          const stepStatusLabel = active
            ? CHAT_STEP_IN_PROGRESS_LABEL
            : complete
              ? SUMMARY_STEP_DONE_LABEL
              : CHAT_STEP_WAITING_LABEL;
          return (
            <li
              key={step.id}
              aria-current={active ? 'step' : undefined}
              className="flex items-start gap-space-3"
            >
              <span
                aria-hidden="true"
                className={`mt-space-2 size-space-3 shrink-0 rounded-full ${
                  active
                    ? `bg-primary-700 ${styles.processingPulse}`
                    : complete
                      ? 'border-1 border-primary-500 bg-primary-300'
                      : 'border-1 border-neutral-500 bg-surface'
                }`}
              />
              <div className="flex flex-col gap-space-1">
                <p className="font-body text-label text-primary-900">
                  {step.label}{' '}
                  <span className="font-body text-caption text-text-secondary">
                    — {stepStatusLabel}
                  </span>
                </p>
                <p className="font-body text-caption text-text-secondary">
                  {step.description}
                </p>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
