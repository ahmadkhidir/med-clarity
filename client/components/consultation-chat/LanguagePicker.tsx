'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import type { ExplanationLanguage } from '@/lib/api/types';
import {
  EXPLANATION_LANGUAGE_LABELS,
  EXPLANATION_LANGUAGE_OPTIONS,
  LANGUAGE_APPLY_LABEL,
  LANGUAGE_CURRENT_LABEL,
  LANGUAGE_PICKER_CLOSE_LABEL,
  LANGUAGE_PICKER_TITLE,
  languageAudioNote,
  languagePickerTriggerLabel,
} from '@/lib/explanation/translationCopy';
import {
  canApplyExplanationLanguage,
  hasExplanationAudioVoice,
} from '@/lib/explanation/translationState';
import { ChevronDownIcon } from './ChatIcons';
import styles from './ConsultationChat.module.css';

/**
 * Language picker for the ready explanation (FEAT-007, C-018, C-019, screen
 * 04-consultation-chat, Stitch Consultation Chat design). A bottom sheet lists the five
 * supported languages as radio options with the current language selected and disabled,
 * an audio note for the chosen option, and Apply/Close actions. Applying the current
 * language is disabled and makes no request; the parent loads the chosen version while
 * the current explanation stays visible.
 */

const PRIMARY_BUTTON_CLASS =
  'inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md bg-primary-700 p-space-4 font-body text-label text-primary-100 transition-colors hover:bg-primary-900 disabled:cursor-not-allowed disabled:bg-surface-secondary disabled:text-text-secondary';

export interface LanguagePickerTriggerProps {
  language: ExplanationLanguage;
  onOpen: () => void;
}

export function LanguagePickerTrigger({ language, onOpen }: LanguagePickerTriggerProps) {
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-label={languagePickerTriggerLabel(language)}
      aria-haspopup="dialog"
      className="inline-flex min-h-touch-target items-center justify-center gap-space-2 rounded-md border-1 border-neutral-300 bg-surface px-space-3 py-space-2 font-body text-label text-primary-900 transition-colors hover:bg-primary-100"
    >
      <span>{EXPLANATION_LANGUAGE_LABELS[language]}</span>
      <ChevronDownIcon className="size-icon shrink-0" />
    </button>
  );
}

export interface LanguagePickerProps {
  currentLanguage: ExplanationLanguage;
  onApply: (language: ExplanationLanguage) => void;
  onClose: () => void;
}

export function LanguagePicker({ currentLanguage, onApply, onClose }: LanguagePickerProps) {
  const [selected, setSelected] = useState<ExplanationLanguage>(currentLanguage);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    const previousFocus =
      typeof document !== 'undefined' ? (document.activeElement as HTMLElement | null) : null;
    closeButtonRef.current?.focus();
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== 'Tab') return;
      const panel = panelRef.current;
      if (!panel) return;
      const focusable = Array.from(
        panel.querySelectorAll<HTMLElement>('button:not([disabled]), [href], input:not([disabled]), select, textarea'),
      ).filter((element) => element.getAttribute('aria-hidden') !== 'true');
      if (focusable.length === 0) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;
      if (event.shiftKey && (active === first || !panel.contains(active))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (active === last || !panel.contains(active))) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
      if (previousFocus && typeof previousFocus.focus === 'function') {
        previousFocus.focus();
      }
    };
  }, []);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (canApplyExplanationLanguage(currentLanguage, selected)) {
      onApply(selected);
    }
  };

  const selectedHasVoice = hasExplanationAudioVoice(selected);

  return (
    <div
      className="fixed inset-0 z-30 flex items-end justify-center bg-neutral-900/40 p-space-4"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        ref={panelRef}
        id="language-picker"
        role="dialog"
        aria-modal="true"
        aria-labelledby="language-picker-title"
        className={`flex max-h-full w-full max-w-tablet flex-col gap-space-4 overflow-y-auto rounded-t-xl border-1 border-neutral-300 bg-surface p-space-5 text-text-primary shadow-3 ${styles.evidencePanelEnter}`}
      >
        <header className="flex items-center justify-between gap-space-3">
          <h2
            id="language-picker-title"
            className="font-display text-heading-md text-primary-900"
          >
            {LANGUAGE_PICKER_TITLE}
          </h2>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            className="inline-flex min-h-touch-target items-center justify-center rounded-md px-space-3 py-space-1 font-body text-label text-primary-700 transition-colors hover:bg-primary-100"
          >
            {LANGUAGE_PICKER_CLOSE_LABEL}
          </button>
        </header>

        <form onSubmit={handleSubmit} className="flex flex-col gap-space-4">
          <fieldset className="flex flex-col gap-space-2">
            <legend className="sr-only">{LANGUAGE_PICKER_TITLE}</legend>
            {EXPLANATION_LANGUAGE_OPTIONS.map((language) => {
              const isCurrent = language === currentLanguage;
              const isSelected = selected === language;
              return (
                <label
                  key={language}
                  className={`flex min-h-touch-target cursor-pointer items-center gap-space-3 rounded-md border-1 p-space-3 transition-colors ${
                    isSelected
                      ? 'border-primary-500 bg-primary-100'
                      : 'border-neutral-300 bg-surface hover:bg-primary-100'
                  } ${isCurrent ? 'cursor-not-allowed' : ''}`}
                >
                  <input
                    type="radio"
                    name="explanation-language"
                    value={language}
                    checked={isSelected}
                    disabled={isCurrent}
                    onChange={() => setSelected(language)}
                    className="size-icon shrink-0 accent-primary-700"
                  />
                  <span className="font-body text-body-md text-text-primary">
                    {EXPLANATION_LANGUAGE_LABELS[language]}
                  </span>
                  {isCurrent && (
                    <span
                      aria-hidden="true"
                      className="ml-auto font-body text-caption text-text-secondary"
                    >
                      {LANGUAGE_CURRENT_LABEL}
                    </span>
                  )}
                </label>
              );
            })}
          </fieldset>

          <p
            className={`rounded-md border-1 p-space-3 font-body text-body-md text-pretty ${
              selectedHasVoice
                ? 'border-neutral-300 bg-neutral-100 text-text-secondary'
                : 'border-warning-300 bg-warning-100 text-warning-900'
            }`}
          >
            {languageAudioNote(selected)}
          </p>

          <button
            type="submit"
            disabled={!canApplyExplanationLanguage(currentLanguage, selected)}
            className={PRIMARY_BUTTON_CLASS}
          >
            {LANGUAGE_APPLY_LABEL}
          </button>
        </form>
      </section>
    </div>
  );
}