'use client';

import type { MessageWithCitations } from '@/lib/api/types';
import {
  followUpCardHeading,
  FOLLOW_UP_CALL_LABELS,
  FOLLOW_UP_DISMISS_LABELS,
  FOLLOW_UP_EMERGENCY_BAR_SEPARATOR,
} from '@/lib/follow_up/followUpCopy';
import {
  callActionLabel,
  emergencyBarLabel,
  emergencyCallHref,
  emergencyNumberFor,
  htmlLang,
} from '@/lib/follow_up/followUpView';
import { AlertTriangleIcon, PhoneIcon } from './ChatIcons';

/**
 * Pinned emergency card and compact reopen bar for FEAT-009 (screen 04-consultation-chat).
 * The card reads the configured emergency number stored in the emergency reply so history
 * survives reload; dismissing collapses it to a compact bar that can reopen it.
 */

export interface EmergencyCardProps {
  message: MessageWithCitations;
  expanded: boolean;
  onDismiss: () => void;
  onReopen: () => void;
}

export function EmergencyCard({
  message,
  expanded,
  onDismiss,
  onReopen,
}: EmergencyCardProps) {
  const heading = followUpCardHeading('emergency', message.language);
  const number = emergencyNumberFor(message);
  const callLabel = FOLLOW_UP_CALL_LABELS[message.language];
  const dismissLabel = FOLLOW_UP_DISMISS_LABELS[message.language];
  const callText = callActionLabel(callLabel, number);

  if (!expanded) {
    const barLabel = emergencyBarLabel(
      heading,
      callLabel,
      number,
      FOLLOW_UP_EMERGENCY_BAR_SEPARATOR,
    );
    return (
      <div data-emergency-card="collapsed" className="flex">
        <button
          type="button"
          onClick={onReopen}
          aria-expanded="false"
          className="flex min-h-touch-target w-full items-center gap-space-2 rounded-md border-1 border-error-500 bg-error-100 px-space-4 py-space-2 text-left font-body text-label text-error-900 shadow-1 transition-colors hover:bg-error-300"
        >
          <AlertTriangleIcon className="size-icon shrink-0 text-error-700" />
          <span>{barLabel}</span>
        </button>
      </div>
    );
  }

  return (
    <section
      role="alert"
      aria-labelledby="emergency-card-heading"
      data-emergency-card="expanded"
      className="flex flex-col gap-space-3 rounded-lg border-2 border-error-500 bg-error-100 p-space-4 text-error-900 shadow-2"
    >
      <div className="flex items-start gap-space-3">
        <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-error-700" />
        <div className="flex min-w-0 flex-1 flex-col gap-space-2">
          <h3
            id="emergency-card-heading"
            className="font-display text-heading-md text-error-900"
          >
            {heading}
          </h3>
          <p
            lang={htmlLang(message.language)}
            className="font-body text-body-md text-error-900 text-pretty"
          >
            {message.text}
          </p>
          {message.reason && (
            <p
              lang={htmlLang(message.language)}
              className="font-body text-body-md text-error-900 text-pretty"
            >
              {message.reason}
            </p>
          )}
          {message.nextStep && (
            <p
              lang={htmlLang(message.language)}
              className="font-body text-body-md text-error-900 text-pretty"
            >
              {message.nextStep}
            </p>
          )}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-space-2">
        <a
          href={emergencyCallHref(number)}
          className="inline-flex min-h-control items-center justify-center gap-space-2 rounded-md bg-error-700 px-space-4 py-space-2 font-body text-label text-error-100 transition-colors hover:bg-error-900"
        >
          <PhoneIcon className="size-icon shrink-0" />
          <span>{callText}</span>
        </a>
        <button
          type="button"
          onClick={onDismiss}
          className="inline-flex min-h-control items-center justify-center rounded-md border-1 border-error-500 bg-surface px-space-4 py-space-2 font-body text-label text-error-900 transition-colors hover:bg-error-300"
        >
          {dismissLabel}
        </button>
      </div>
    </section>
  );
}
