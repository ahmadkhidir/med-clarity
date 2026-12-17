import type {
  ExplanationLanguage,
  Message,
  MessageCitation,
  MessageWithCitations,
  TranscriptSegment,
} from '@/lib/api/types';
import { FOLLOW_UP_EMERGENCY_DEFAULT_NUMBER } from './followUpCopy';

/**
 * Pure view helpers for follow-up replies, citations, and emergency cards (FEAT-006,
 * FEAT-009, C-022, C-023, screen 04-consultation-chat).
 */

export interface ResolvedMessageCitation {
  citation: MessageCitation;
  isReference: boolean;
  segment: TranscriptSegment | null;
  timestampSeconds: number | null;
}

export function htmlLang(language: ExplanationLanguage): string {
  return language;
}

export function isReferenceMessageCitation(citation: MessageCitation): boolean {
  return citation.medicineReferenceId !== null;
}

export function resolveMessageCitation(
  citation: MessageCitation,
  segmentsById: ReadonlyMap<string, TranscriptSegment>,
): ResolvedMessageCitation {
  if (isReferenceMessageCitation(citation)) {
    return {
      citation,
      isReference: true,
      segment: null,
      timestampSeconds: null,
    };
  }
  const segment = citation.segmentId ? (segmentsById.get(citation.segmentId) ?? null) : null;
  return {
    citation,
    isReference: false,
    segment,
    timestampSeconds: citation.quoteStartSeconds ?? segment?.startSeconds ?? null,
  };
}

export function latestEmergencyMessage(
  messages: readonly MessageWithCitations[],
): MessageWithCitations | null {
  let latest: MessageWithCitations | null = null;
  for (const message of messages) {
    if (message.role === 'agent' && message.kind === 'emergency') latest = message;
  }
  return latest;
}

export function isEmergencyCardExpanded(
  latest: Pick<Message, 'id'> | null,
  dismissedId: string | null,
): boolean {
  if (!latest) return false;
  return dismissedId !== latest.id;
}

function firstPhoneNumber(source: string): string | null {
  const match = source.match(/\+?\d(?:[\d\s-]*\d)?/);
  if (!match) return null;
  const candidate = match[0].trim();
  return candidate.length > 0 ? candidate : null;
}

/** Reads the configured emergency number stored in the emergency reply's next step or text. */
export function emergencyNumberFor(message: Pick<Message, 'text' | 'nextStep'>): string {
  const fromNextStep = message.nextStep ? firstPhoneNumber(message.nextStep) : null;
  if (fromNextStep) return fromNextStep;
  const fromText = firstPhoneNumber(message.text);
  return fromText ?? FOLLOW_UP_EMERGENCY_DEFAULT_NUMBER;
}

export function emergencyCallHref(number: string): string {
  const dialable = number.replace(/[^0-9+]/g, '');
  return `tel:${dialable.length > 0 ? dialable : FOLLOW_UP_EMERGENCY_DEFAULT_NUMBER}`;
}

export function callActionLabel(callLabel: string, number: string): string {
  return `${callLabel} ${number}`;
}

export function emergencyBarLabel(
  heading: string,
  callLabel: string,
  number: string,
  separator: string,
): string {
  return `${heading}${separator}${callActionLabel(callLabel, number)}`;
}
