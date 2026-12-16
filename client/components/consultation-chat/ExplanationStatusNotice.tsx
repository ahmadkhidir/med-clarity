'use client';

import {
  EXPLANATION_PENDING_NOTE,
  EXPLANATION_PENDING_STATUS,
  EXPLANATION_PENDING_TITLE,
  EXPLANATION_RETRYING_STATUS,
  EXPLANATION_RETRY_LABEL,
  EXPLANATION_UNAVAILABLE_MESSAGE,
  EXPLANATION_UNAVAILABLE_TITLE,
} from '@/lib/explanation/explanationCopy';
import { AlertTriangleIcon, ClockIcon, RetryIcon } from './ChatIcons';

/**
 * Inline notice above the retained visit summary while explanation generation is pending or
 * failed (FEAT-005, screen 04-consultation-chat, C-018, C-020).
 */

export interface ExplanationPendingNoticeProps {
  status: string;
}

export function ExplanationPendingNotice({ status }: ExplanationPendingNoticeProps) {
  return (
    <section
      role="status"
      aria-live="polite"
      aria-labelledby="explanation-pending-title"
      data-explanation="pending"
      className="flex items-start gap-space-3 rounded-lg border-1 border-primary-300 bg-primary-100 p-space-4 text-primary-900 shadow-1"
    >
      <ClockIcon className="mt-space-1 size-icon shrink-0 text-primary-700" />
      <div className="flex flex-col gap-space-1">
        <h2
          id="explanation-pending-title"
          className="font-display text-heading-md text-primary-900"
        >
          {EXPLANATION_PENDING_TITLE}
        </h2>
        <p className="font-body text-body-md text-text-primary text-pretty">
          {EXPLANATION_PENDING_NOTE}
        </p>
        <p className="font-body text-caption text-text-secondary">{status}</p>
      </div>
    </section>
  );
}

export interface ExplanationFailedNoticeProps {
  retrying: boolean;
  retryFailure: string | null;
  canRetry: boolean;
  onRetry: () => void;
}

export function ExplanationFailedNotice({
  retrying,
  retryFailure,
  canRetry,
  onRetry,
}: ExplanationFailedNoticeProps) {
  return (
    <section
      aria-labelledby="explanation-unavailable-title"
      data-explanation="failed"
      className="flex flex-col gap-space-4 rounded-lg border-1 border-warning-300 bg-warning-100 p-space-5 text-warning-900 shadow-1"
    >
      <div className="flex items-start gap-space-3">
        <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
        <div className="flex flex-col gap-space-2">
          <h2
            id="explanation-unavailable-title"
            className="font-display text-heading-md text-warning-900"
          >
            {EXPLANATION_UNAVAILABLE_TITLE}
          </h2>
          <p className="font-body text-body-md text-pretty">
            {EXPLANATION_UNAVAILABLE_MESSAGE}
          </p>
        </div>
      </div>

      {retryFailure && (
        <p role="alert" className="font-body text-body-md text-error-900">
          {retryFailure}
        </p>
      )}

      <div>
        <button
          type="button"
          onClick={onRetry}
          disabled={retrying || !canRetry}
          className="inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md border-1 border-neutral-500 bg-surface p-space-4 font-body text-label text-text-primary transition-colors hover:bg-primary-100 disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary phablet:w-auto"
        >
          <RetryIcon className="size-icon shrink-0" />
          <span>{retrying ? EXPLANATION_RETRYING_STATUS : EXPLANATION_RETRY_LABEL}</span>
        </button>
      </div>

      {retrying && (
        <p role="status" aria-live="polite" className="font-body text-caption">
          {EXPLANATION_RETRYING_STATUS}
        </p>
      )}
    </section>
  );
}
