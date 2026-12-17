import type { ExplanationLanguage, ExplanationReferenceField, MessageKind } from '@/lib/api/types';

/**
 * Consultation Chat follow-up copy (FEAT-006, FEAT-009, screen 04-consultation-chat,
 * C-022, C-023). Fixed copy mirrors the settled specification; card headings are derived
 * from the reply kind and rendered in the reply language.
 */

export const FOLLOW_UP_EMPTY_HINT = 'Ask a question about what the clinician said.';
export const FOLLOW_UP_INPUT_LABEL = 'Ask a question about your visit';
export const FOLLOW_UP_PLACEHOLDER = 'Ask about this visit';
export const FOLLOW_UP_SEND_VISIBLE_LABEL = 'Ask';
export const FOLLOW_UP_SEND_LABEL = 'Send question';
export const FOLLOW_UP_SENDING_STATUS = 'Sending…';
export const FOLLOW_UP_RETRY_LABEL = 'Try again';
export const FOLLOW_UP_LOADING_LABEL = 'Loading your questions…';

export const FOLLOW_UP_LOAD_ERROR =
  "We couldn't load your questions. Check your connection and try again.";
export const FOLLOW_UP_PROVIDER_ERROR =
  'We could not get an answer just now. Your question was not sent. Try again.';
export const FOLLOW_UP_RATE_LIMIT_ERROR =
  'Too many questions at once. Wait a moment and try again.';
export const FOLLOW_UP_OFFLINE_ERROR =
  "You're offline. Reconnect to ask a question.";
export const FOLLOW_UP_TOO_LONG_ERROR =
  'A question can be up to 4000 characters. Shorten it and try again.';
export const FOLLOW_UP_VALIDATION_ERROR =
  "We couldn't send that question. Check it and try again.";

export const FOLLOW_UP_BLOCKED_COPY = {
  unauthorized:
    'This consultation session is no longer valid. Open the consultation link again to continue.',
  consent: 'Consent is needed before you can ask questions about this visit.',
  not_found: 'This consultation could not be found.',
  not_ready: 'Questions are available once the explanation is ready.',
} as const;

export const FOLLOW_UP_CARD_HEADINGS: Record<
  ExplanationLanguage,
  Record<'refusal' | 'escalation' | 'emergency', string>
> = {
  'en-NG': {
    refusal: 'Cannot answer that',
    escalation: 'Ask the clinician or pharmacist',
    emergency: 'Emergency help',
  },
  pcm: {
    refusal: 'I no fit answer that',
    escalation: 'Ask the clinician or pharmacist',
    emergency: 'Emergency help',
  },
  ha: {
    refusal: 'Ba zan iya amsa wannan ba',
    escalation: 'Tambayi likita ko ma’aikacin magani',
    emergency: 'Taimakon gaggawa',
  },
  yo: {
    refusal: 'Mi ò lè dá àbá yìí',
    escalation: 'Bèèrè lọ́wọ́ dókítà tàbí agbéṣẹ́ òògùn',
    emergency: 'Ìrànwọ́ ní pájáwà',
  },
  ig: {
    refusal: 'Enweghị m ike ịza nke a',
    escalation: 'Jụọ dọkịta ma ọ bụ onye ọgwụ',
    emergency: 'Enyemaka mberede',
  },
};

export const FOLLOW_UP_CARD_KINDS = ['refusal', 'escalation', 'emergency'] as const;
export type FollowUpCardKind = (typeof FOLLOW_UP_CARD_KINDS)[number];

export function isFollowUpCardKind(kind: MessageKind): kind is FollowUpCardKind {
  return (FOLLOW_UP_CARD_KINDS as readonly string[]).includes(kind);
}

export function followUpCardHeading(
  kind: FollowUpCardKind,
  language: ExplanationLanguage,
): string {
  return FOLLOW_UP_CARD_HEADINGS[language][kind];
}

export const FOLLOW_UP_CALL_LABELS: Record<ExplanationLanguage, string> = {
  'en-NG': 'Call',
  pcm: 'Call',
  ha: 'Kira',
  yo: 'Pe',
  ig: 'Kpọọ',
};

export const FOLLOW_UP_DISMISS_LABELS: Record<ExplanationLanguage, string> = {
  'en-NG': 'Dismiss',
  pcm: 'Dismiss',
  ha: 'Rufe',
  yo: 'Pa á',
  ig: 'Mechie',
};

export const FOLLOW_UP_GENERAL_MEDICINE_LABELS: Record<ExplanationLanguage, string> = {
  'en-NG': 'General medicine information',
  pcm: 'General medicine information',
  ha: 'Bayanin magani na gaba ɗaya',
  yo: 'Ìsọfúnni nípa òògùn lápapọ̀',
  ig: 'Ozi ọgwụ n’ozuzu',
};

export const FOLLOW_UP_TRANSLATION_LABELS: Record<ExplanationLanguage, string> = {
  'en-NG': 'Translation',
  pcm: 'Translation',
  ha: 'Fassara',
  yo: 'Ìtumọ̀',
  ig: 'Nsụgharị',
};

export const FOLLOW_UP_REFERENCE_FIELD_LABELS: Record<ExplanationReferenceField, string> = {
  uses: 'How to use this medicine',
  warnings: 'Warning from the medicine reference',
  dose: 'Dose from the medicine reference',
};

export const FOLLOW_UP_MAX_QUESTION_LENGTH = 4000;

export const FOLLOW_UP_EMERGENCY_DEFAULT_NUMBER = '112';
export const FOLLOW_UP_EMERGENCY_BAR_SEPARATOR = ' — ';

export const FOLLOW_UP_EVIDENCE_CLOSE_LABEL = 'Close';
export const FOLLOW_UP_EVIDENCE_TRANSCRIPT_TITLE = 'Source in transcript';
export const FOLLOW_UP_EVIDENCE_OPEN_PREFIX = 'Open evidence: ';
