'use client';

import type { FormEvent } from 'react';
import {
  FOLLOW_UP_INPUT_LABEL,
  FOLLOW_UP_OFFLINE_ERROR,
  FOLLOW_UP_PLACEHOLDER,
  FOLLOW_UP_SEND_LABEL,
  FOLLOW_UP_SEND_VISIBLE_LABEL,
} from '@/lib/follow_up/followUpCopy';

/**
 * Follow-up question composer docked to the bottom of the conversation (FEAT-006, screen
 * 04-consultation-chat). Draft text stays in memory only; while offline the composer is
 * disabled and shows the reconnect copy, and the Send control blocks empty or pending sends.
 */

export interface FollowUpComposerProps {
  draft: string;
  onDraftChange: (value: string) => void;
  onSubmit: () => void;
  inputDisabled: boolean;
  sendDisabled: boolean;
  offline: boolean;
  errorMessage: string | null;
}

export function FollowUpComposer({
  draft,
  onDraftChange,
  onSubmit,
  inputDisabled,
  sendDisabled,
  offline,
  errorMessage,
}: FollowUpComposerProps) {
  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (sendDisabled) return;
    onSubmit();
  };
  const describedById = offline
    ? 'follow-up-offline-copy'
    : errorMessage
      ? 'follow-up-composer-error'
      : undefined;
  return (
    <div
      data-follow-up-composer="true"
      className="fixed inset-x-0 bottom-0 z-20 border-t-1 border-neutral-300 bg-surface px-screen-margin py-space-3"
    >
      <form
        onSubmit={handleSubmit}
        className="mx-auto flex w-full max-w-tablet flex-col gap-space-2"
      >
        {offline && (
          <p
            id="follow-up-offline-copy"
            role="alert"
            className="font-body text-body-md text-warning-900"
          >
            {FOLLOW_UP_OFFLINE_ERROR}
          </p>
        )}
        <div className="flex items-center gap-space-2">
          <div className="flex min-w-0 flex-1 flex-col">
            <label htmlFor="follow-up-input" className="sr-only">
              {FOLLOW_UP_INPUT_LABEL}
            </label>
            <input
              id="follow-up-input"
              type="text"
              value={draft}
              onChange={(event) => onDraftChange(event.target.value)}
              placeholder={FOLLOW_UP_PLACEHOLDER}
              disabled={inputDisabled}
              autoComplete="off"
              aria-invalid={Boolean(errorMessage)}
              aria-describedby={describedById}
              className="min-h-control w-full rounded-md border-1 border-neutral-500 bg-surface px-space-4 py-space-2 font-body text-body-md text-text-primary placeholder:text-text-secondary focus:border-primary-500 disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary"
            />
          </div>
          <button
            type="submit"
            aria-label={FOLLOW_UP_SEND_LABEL}
            disabled={sendDisabled}
            className="inline-flex min-h-control min-w-touch-target shrink-0 items-center justify-center rounded-md bg-primary-700 px-space-4 py-space-2 font-body text-label text-primary-100 transition-colors hover:bg-primary-900 disabled:cursor-not-allowed disabled:bg-surface-secondary disabled:text-text-secondary"
          >
            {FOLLOW_UP_SEND_VISIBLE_LABEL}
          </button>
        </div>
        {!offline && errorMessage && (
          <p
            id="follow-up-composer-error"
            role="alert"
            className="font-body text-body-md text-error-900"
          >
            {errorMessage}
          </p>
        )}
      </form>
    </div>
  );
}
