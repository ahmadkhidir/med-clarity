/**
 * Consent screen copy shared by the visible summary and the spoken consent summary
 * (FEAT-001, screen 02-consent). Plain words, short sentences, no jargon.
 */

export const CONSENT_TITLE = 'Consent before recording';
export const CONSENT_INTRO =
  'Both you and your clinician must agree before MedClarity records anything.';
export const CONSENT_SUMMARY_TITLE = 'What happens with this recording';

export interface ConsentSummaryItem {
  id: 'recorded' | 'access' | 'retention' | 'decline';
  label: string;
  text: string;
}

export const CONSENT_SUMMARY_ITEMS: readonly ConsentSummaryItem[] = [
  {
    id: 'recorded',
    label: 'What is recorded:',
    text: 'Only the spoken consultation (up to 10 minutes) to create your transcript and plain-language summary.',
  },
  {
    id: 'access',
    label: 'Who can see it:',
    text: 'Only you (and any caregiver you share this device with). Clinicians and clinics do not receive a copy.',
  },
  {
    id: 'retention',
    label: 'Retention & deletion:',
    text: 'Audio is kept for 24 hours and the transcript for 14 days. You can delete them anytime; deletion finishes within 24 hours.',
  },
  {
    id: 'decline',
    label: 'Right to decline:',
    text: 'Your clinician can say no at any time, and no recording will start.',
  },
] as const;

export const CONSENT_SCRIPT_TITLE = 'What you can say to your doctor';
export const CONSENT_SCRIPT =
  '"Doctor, may I record our visit with MedClarity so I can listen to your instructions again in plain language? Only I can see it, I can delete it anytime, and you can say no."';

export const CONSENT_CHECKBOX_LABEL =
  'I agree to record this consultation for my own understanding.';
export const CONSENT_METHOD_LEGEND = 'How did your clinician approve?';
export const CONSENT_METHOD_SCREEN_LABEL = 'They approved on this screen';
export const CONSENT_METHOD_SPOKEN_LABEL = 'They said it out loud';

export const CONSENT_APPROVE_LABEL = 'Clinician approves recording';
export const CONSENT_DECLINE_LABEL = 'Clinician declines';
export const CONSENT_BACK_LABEL = 'Back to Welcome';

export const CONSENT_APPROVED_MESSAGE = 'Both parties approved. Opening the recorder…';
export const CONSENT_DECLINED_MESSAGE =
  'Recording is blocked because the clinician declined. No audio was recorded.';
export const CONSENT_RETURN_LABEL = 'Return to Welcome';

export const CONSENT_PLAY_LABEL = 'Play consent summary for clinician';
export const CONSENT_PAUSE_LABEL = 'Pause consent summary';
export const CONSENT_SPEECH_UNAVAILABLE_MESSAGE =
  "Reading aloud isn't available on this browser. You can read the consent summary on screen instead.";
export const CONSENT_SPEECH_ERROR_MESSAGE =
  "Reading aloud stopped unexpectedly. You can read the consent summary on screen instead.";

export const CONSENT_LOADING_MESSAGE = 'Loading consent';
export const CONSENT_SAVING_PATIENT_MESSAGE = 'Saving your consent…';
export const CONSENT_SAVING_APPROVAL_MESSAGE = 'Saving clinician approval…';
export const CONSENT_SAVING_DECLINE_MESSAGE = 'Saving clinician decline…';

export const CONSENT_ERROR_MESSAGE =
  "We couldn't save your consent. Nothing was recorded. Try again.";
export const CONSENT_OFFLINE_MESSAGE =
  "You're offline. Consent can't be saved until you're back online. Nothing is recording.";
export const CONSENT_EXPIRED_MESSAGE =
  'This consultation has expired. Return to Welcome to start a new one.';
export const CONSENT_CONFLICT_MESSAGE =
  "This consent can no longer be saved. It was already declined or revoked, or a recording has already started.";
export const CONSENT_RETRY_LABEL = 'Try again';

/** Spoken script built from the same summary the screen shows (no autoplay, FEAT-001). */
export function buildConsentSpeechText(): string {
  const items = CONSENT_SUMMARY_ITEMS.map((item) => `${item.label} ${item.text}`).join(' ');
  return `${CONSENT_TITLE}. ${CONSENT_INTRO} ${CONSENT_SUMMARY_TITLE}. ${items}`;
}
