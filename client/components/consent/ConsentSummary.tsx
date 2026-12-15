import {
  CONSENT_INTRO,
  CONSENT_PAUSE_LABEL,
  CONSENT_PLAY_LABEL,
  CONSENT_SCRIPT,
  CONSENT_SCRIPT_TITLE,
  CONSENT_SUMMARY_ITEMS,
  CONSENT_SUMMARY_TITLE,
  CONSENT_TITLE,
} from './consentCopy';
import {
  ClockIcon,
  DeclineIcon,
  LockIcon,
  MicrophoneIcon,
  PauseIcon,
  VolumeIcon,
} from './ConsentIcons';

const SUMMARY_ICONS = {
  recorded: MicrophoneIcon,
  access: LockIcon,
  retention: ClockIcon,
  decline: DeclineIcon,
} as const;

export interface ConsentSummaryProps {
  isSpeaking: boolean;
  onToggleSpeech: () => void;
  speechNotice?: string | null;
}

/**
 * Consent summary, consent script, and spoken-summary control.
 * Visual focus of screen 02-consent: the summary owns the first view; actions follow in one column.
 */
export function ConsentSummary({
  isSpeaking,
  onToggleSpeech,
  speechNotice = null,
}: ConsentSummaryProps) {
  return (
    <>
      <section aria-labelledby="consent-title" className="flex flex-col gap-space-4">
        <div className="flex flex-col gap-space-2">
          <h1
            id="consent-title"
            className="text-balance font-display text-heading-lg text-primary-900"
          >
            {CONSENT_TITLE}
          </h1>
          <p className="text-pretty font-body text-body-md text-text-secondary">{CONSENT_INTRO}</p>
        </div>

        <div className="flex flex-col gap-space-4 rounded-lg border-1 border-neutral-300 bg-surface p-space-5 shadow-1">
          <h2 className="font-display text-heading-md text-text-primary">
            {CONSENT_SUMMARY_TITLE}
          </h2>

          <ul className="flex flex-col gap-space-3 font-body text-body-md text-text-secondary">
            {CONSENT_SUMMARY_ITEMS.map((item) => {
              const Icon = SUMMARY_ICONS[item.id];
              return (
                <li key={item.id} className="flex items-start gap-space-3">
                  <Icon className="mt-space-1 size-icon shrink-0 text-primary-700" />
                  <span>
                    <strong className="text-text-primary">{item.label}</strong>{' '}
                    {item.text}
                  </span>
                </li>
              );
            })}
          </ul>

          <div className="flex flex-col gap-space-2 pt-space-1">
            <button
              type="button"
              onClick={onToggleSpeech}
              aria-pressed={isSpeaking}
              className="inline-flex min-h-touch-target items-center justify-center gap-space-2 self-start rounded-md p-space-3 font-body text-label text-primary-700 transition-colors hover:bg-primary-100"
            >
              {isSpeaking ? (
                <PauseIcon className="size-icon shrink-0" />
              ) : (
                <VolumeIcon className="size-icon shrink-0" />
              )}
              <span>{isSpeaking ? CONSENT_PAUSE_LABEL : CONSENT_PLAY_LABEL}</span>
            </button>
            <p
              role="status"
              aria-live="polite"
              className={
                speechNotice
                  ? 'font-body text-caption text-text-secondary'
                  : 'sr-only'
              }
            >
              {speechNotice ?? ''}
            </p>
          </div>
        </div>
      </section>

      <section
        aria-labelledby="consent-script-title"
        className="flex flex-col gap-space-2 rounded-lg border-1 border-primary-300 bg-primary-100 p-space-4"
      >
        <h2
          id="consent-script-title"
          className="font-body text-label text-primary-900"
        >
          {CONSENT_SCRIPT_TITLE}
        </h2>
        <blockquote className="text-pretty font-body text-body-md text-text-primary">
          {CONSENT_SCRIPT}
        </blockquote>
      </section>
    </>
  );
}
