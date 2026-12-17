'use client';

import { useEffect, useRef } from 'react';
import {
  HISTORY_DELETE_CANCEL_LABEL,
  HISTORY_DELETE_CONFIRM_LABEL,
  HISTORY_DELETE_DIALOG_MESSAGE,
  HISTORY_DELETE_DIALOG_TITLE,
  HISTORY_DELETING_STATUS,
  HISTORY_RETRY_LABEL,
} from '@/lib/history/historyCopy';

/**
 * Delete confirmation for History (screen 05-history, Delete confirmation component
 * library, C-007). Focus starts on Cancel; Escape cancels while not busy. A failed
 * deletion keeps the dialog open with an inline error and a Try again action while the
 * consultation stays in the list (FEAT-011).
 */

export interface HistoryDeleteDialogProps {
  busy: boolean;
  error: string | null;
  onCancel: () => void;
  onConfirm: () => void;
}

const CANCEL_BUTTON_CLASS =
  'inline-flex min-h-touch-target w-full items-center justify-center gap-space-2 rounded-md border-1 border-neutral-500 bg-surface p-space-3 font-body text-label text-text-primary transition-colors hover:bg-primary-100 disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary';
const CONFIRM_BUTTON_CLASS =
  'inline-flex min-h-touch-target w-full items-center justify-center gap-space-2 rounded-md bg-error-700 p-space-3 font-body text-label text-neutral-100 transition-colors hover:bg-error-900 disabled:cursor-not-allowed disabled:bg-surface-secondary disabled:text-text-secondary';
const RETRY_BUTTON_CLASS =
  'inline-flex min-h-touch-target items-center justify-center rounded-md border-1 border-error-500 bg-surface px-space-3 py-space-2 font-body text-label text-error-900 transition-colors hover:bg-error-100 disabled:cursor-not-allowed disabled:text-text-secondary';

export function HistoryDeleteDialog({ busy, error, onCancel, onConfirm }: HistoryDeleteDialogProps) {
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    cancelRef.current?.focus();
  }, []);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent): void => {
      if (event.key === 'Escape' && !busy) {
        event.preventDefault();
        onCancel();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [busy, onCancel]);

  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center bg-neutral-900/50 p-space-4 phablet:items-center">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="history-delete-title"
        aria-describedby="history-delete-message"
        aria-busy={busy}
        className="flex w-full max-w-tablet flex-col gap-space-4 rounded-lg border-1 border-neutral-300 bg-surface p-space-5 shadow-2"
      >
        <div className="flex flex-col gap-space-2">
          <h2
            id="history-delete-title"
            className="font-display text-heading-md text-primary-900"
          >
            {HISTORY_DELETE_DIALOG_TITLE}
          </h2>
          <p id="history-delete-message" className="font-body text-body-md text-text-secondary">
            {HISTORY_DELETE_DIALOG_MESSAGE}
          </p>
        </div>

        {busy && (
          <p role="status" className="font-body text-caption text-text-secondary">
            {HISTORY_DELETING_STATUS}
          </p>
        )}

        {error && (
          <div
            role="alert"
            className="flex flex-col items-start gap-space-3 rounded-md border-1 border-error-500 bg-error-100 p-space-3"
          >
            <p className="font-body text-body-md text-error-900">{error}</p>
            <button
              type="button"
              onClick={onConfirm}
              disabled={busy}
              className={RETRY_BUTTON_CLASS}
            >
              {HISTORY_RETRY_LABEL}
            </button>
          </div>
        )}

        <div className="grid grid-cols-1 gap-space-3 phablet:grid-cols-2">
          <button
            ref={cancelRef}
            type="button"
            onClick={onCancel}
            disabled={busy}
            className={CANCEL_BUTTON_CLASS}
          >
            {HISTORY_DELETE_CANCEL_LABEL}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className={CONFIRM_BUTTON_CLASS}
          >
            {HISTORY_DELETE_CONFIRM_LABEL}
          </button>
        </div>
      </div>
    </div>
  );
}