'use client';

import { useEffect, useRef } from 'react';
import {
  CHAT_DELETE_CANCEL_LABEL,
  CHAT_DELETE_CONFIRM_LABEL,
  CHAT_DELETE_DELETING_STATUS,
  CHAT_DELETE_DIALOG_MESSAGE,
  CHAT_DELETE_DIALOG_TITLE,
} from '@/lib/transcript/transcriptCopy';

/**
 * Delete confirmation dialog for C-007 (screen 04-consultation-chat, Delete confirmation
 * component library). Focus starts on Cancel; Escape cancels while not busy.
 */

export interface DeleteConsultationDialogProps {
  busy: boolean;
  error: string | null;
  onCancel: () => void;
  onConfirm: () => void;
}

const CANCEL_BUTTON_CLASS =
  'inline-flex min-h-touch-target w-full items-center justify-center gap-space-2 rounded-md border-1 border-neutral-500 bg-surface p-space-3 font-body text-label text-text-primary transition-colors hover:bg-primary-100 disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary';
const CONFIRM_BUTTON_CLASS =
  'inline-flex min-h-touch-target w-full items-center justify-center gap-space-2 rounded-md bg-error-700 p-space-3 font-body text-label text-neutral-100 transition-colors hover:bg-error-900 disabled:cursor-not-allowed disabled:bg-surface-secondary disabled:text-text-secondary';

export function DeleteConsultationDialog({
  busy,
  error,
  onCancel,
  onConfirm,
}: DeleteConsultationDialogProps) {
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
        aria-labelledby="delete-consultation-title"
        aria-describedby="delete-consultation-message"
        aria-busy={busy}
        className="flex w-full max-w-tablet flex-col gap-space-4 rounded-lg border-1 border-neutral-300 bg-surface p-space-5 shadow-2"
      >
        <div className="flex flex-col gap-space-2">
          <h2
            id="delete-consultation-title"
            className="font-display text-heading-md text-primary-900"
          >
            {CHAT_DELETE_DIALOG_TITLE}
          </h2>
          <p
            id="delete-consultation-message"
            className="font-body text-body-md text-text-secondary"
          >
            {CHAT_DELETE_DIALOG_MESSAGE}
          </p>
        </div>

        {busy && (
          <p role="status" className="font-body text-caption text-text-secondary">
            {CHAT_DELETE_DELETING_STATUS}
          </p>
        )}

        {error && (
          <p
            role="alert"
            className="rounded-md border-1 border-error-500 bg-error-100 p-space-3 font-body text-body-md text-error-900"
          >
            {error}
          </p>
        )}

        <div className="grid grid-cols-1 gap-space-3 phablet:grid-cols-2">
          <button
            ref={cancelRef}
            type="button"
            onClick={onCancel}
            disabled={busy}
            className={CANCEL_BUTTON_CLASS}
          >
            {CHAT_DELETE_CANCEL_LABEL}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className={CONFIRM_BUTTON_CLASS}
          >
            {CHAT_DELETE_CONFIRM_LABEL}
          </button>
        </div>
      </div>
    </div>
  );
}
