'use client';

import type {
  MessageCitation,
  MessageWithCitations,
  TranscriptSegment,
} from '@/lib/api/types';
import {
  followUpCardHeading,
  FOLLOW_UP_EVIDENCE_OPEN_PREFIX,
  FOLLOW_UP_GENERAL_MEDICINE_LABELS,
  FOLLOW_UP_REFERENCE_FIELD_LABELS,
  FOLLOW_UP_RETRY_LABEL,
  FOLLOW_UP_SENDING_STATUS,
  FOLLOW_UP_TRANSLATION_LABELS,
  isFollowUpCardKind,
  type FollowUpCardKind,
} from '@/lib/follow_up/followUpCopy';
import type { PendingQuestion } from '@/lib/follow_up/followUpState';
import {
  htmlLang,
  resolveMessageCitation,
  type ResolvedMessageCitation,
} from '@/lib/follow_up/followUpView';
import { formatTranscriptTimestamp, speakerLabel } from '@/lib/transcript/transcriptFormat';
import { AlertCircleIcon, AlertTriangleIcon, ClockIcon } from './ChatIcons';
import type { MessageCitationSelection } from './MessageEvidencePanel';

/**
 * Follow-up message list for FEAT-006 and FEAT-009 (screen 04-consultation-chat, C-022,
 * C-023). Patient questions, grounded answers with citations, refusal and escalation cards,
 * and the pending question state render in order; emergency replies are owned by the pinned
 * emergency card above the list.
 */

export interface MessageListProps {
  messages: readonly MessageWithCitations[];
  pending: PendingQuestion | null;
  segmentsById: ReadonlyMap<string, TranscriptSegment>;
  selectedCitationId: string | null;
  pinnedEmergencyId: string | null;
  retryEnabled: boolean;
  retryWaitCopy: string | null;
  onRetryPending: () => void;
  onOpenCitation: (selection: MessageCitationSelection) => void;
}

const PATIENT_BUBBLE_CLASS =
  'flex max-w-full flex-col gap-space-1 rounded-lg border-1 border-primary-300 bg-primary-100 p-space-3 text-text-primary';
const ANSWER_CARD_CLASS =
  'flex w-full flex-col gap-space-3 rounded-lg border-1 border-neutral-300 bg-surface p-space-4 text-text-primary shadow-1';
const CITATION_TRANSCRIPT_CLASS =
  'flex min-h-touch-target w-full flex-col gap-space-1 rounded-md border-1 border-primary-300 bg-primary-100 p-space-3 text-left transition-colors hover:bg-primary-300';
const CITATION_REFERENCE_CLASS =
  'flex min-h-touch-target w-full flex-col gap-space-1 rounded-md border-1 border-neutral-300 bg-neutral-100 p-space-3 text-left transition-colors hover:bg-primary-100';
const ERROR_ACTION_CLASS =
  'inline-flex min-h-touch-target items-center justify-center rounded-md border-1 border-error-500 bg-surface px-space-4 py-space-2 font-body text-label text-error-900 transition-colors hover:bg-error-300 disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary';

function MessageCitationButton({
  messageId,
  messageLanguage,
  resolved,
  selected,
  onOpenCitation,
}: {
  messageId: string;
  messageLanguage: MessageWithCitations['language'];
  resolved: ResolvedMessageCitation;
  selected: boolean;
  onOpenCitation: (selection: MessageCitationSelection) => void;
}) {
  const { citation, isReference, segment, timestampSeconds } = resolved;
  const timestamp =
    timestampSeconds !== null ? formatTranscriptTimestamp(timestampSeconds) : null;
  const speaker = segment ? speakerLabel(segment) : null;
  const generalLabel = FOLLOW_UP_GENERAL_MEDICINE_LABELS[messageLanguage];
  const translationLabel = FOLLOW_UP_TRANSLATION_LABELS[messageLanguage];
  return (
    <button
      type="button"
      data-message-citation={citation.id}
      data-citation-kind={isReference ? 'reference' : 'transcript'}
      onClick={() =>
        onOpenCitation({
          messageId,
          language: messageLanguage,
          citation,
          segment,
        })
      }
      aria-expanded={selected}
      aria-controls={selected ? 'message-evidence' : undefined}
      className={isReference ? CITATION_REFERENCE_CLASS : CITATION_TRANSCRIPT_CLASS}
    >
      <span className="sr-only">{FOLLOW_UP_EVIDENCE_OPEN_PREFIX}</span>
      {isReference ? (
        <span className="flex flex-wrap items-center gap-space-1 font-body text-caption text-primary-700">
          <span>{generalLabel}</span>
          {citation.referenceField && (
            <>
              <span aria-hidden="true">·</span>
              <span>{FOLLOW_UP_REFERENCE_FIELD_LABELS[citation.referenceField]}</span>
            </>
          )}
        </span>
      ) : (
        <span className="flex items-center gap-space-1 font-body text-caption text-primary-700">
          <ClockIcon className="size-icon shrink-0" />
          <span>
            {speaker && timestamp
              ? `${speaker} · ${timestamp}`
              : (timestamp ?? 'Source in transcript')}
          </span>
        </span>
      )}
      <span
        lang={citation.quoteLanguage ?? undefined}
        className="font-body text-body-md text-text-primary text-pretty"
      >
        {citation.quote}
      </span>
      {citation.quoteTranslation && (
        <span className="flex flex-col gap-space-1 border-t-1 border-neutral-300 pt-space-2">
          <span className="font-body text-caption text-text-secondary">{translationLabel}</span>
          <span
            lang={htmlLang(messageLanguage)}
            className="font-body text-body-md text-text-primary text-pretty"
          >
            {citation.quoteTranslation}
          </span>
        </span>
      )}
    </button>
  );
}

function MessageCard({
  message,
  segmentsById,
  selectedCitationId,
  onOpenCitation,
}: {
  message: MessageWithCitations;
  segmentsById: ReadonlyMap<string, TranscriptSegment>;
  selectedCitationId: string | null;
  onOpenCitation: (selection: MessageCitationSelection) => void;
}) {
  if (!isFollowUpCardKind(message.kind)) return null;
  const kind: FollowUpCardKind = message.kind;
  const heading = followUpCardHeading(kind, message.language);
  const isEscalation = kind === 'escalation';
  const cardClass = isEscalation
    ? 'flex w-full flex-col gap-space-3 rounded-lg border-1 border-warning-300 bg-warning-100 p-space-4 text-warning-900'
    : 'flex w-full flex-col gap-space-3 rounded-lg border-1 border-neutral-300 bg-surface p-space-4 text-text-primary shadow-1';
  const iconClass = isEscalation
    ? 'mt-space-1 size-icon shrink-0 text-warning-700'
    : 'mt-space-1 size-icon shrink-0 text-primary-700';
  const headingId = `message-heading-${message.id}`;
  return (
    <article
      aria-labelledby={headingId}
      data-message-kind={kind}
      data-message-classification={message.classification ?? undefined}
      className={cardClass}
    >
      <div className="flex items-start gap-space-3">
        {isEscalation ? (
          <AlertTriangleIcon className={iconClass} />
        ) : (
          <AlertCircleIcon className={iconClass} />
        )}
        <div className="flex min-w-0 flex-1 flex-col gap-space-2">
          <h3 id={headingId} className="font-display text-heading-md">
            {heading}
          </h3>
          <p
            lang={htmlLang(message.language)}
            className="font-body text-body-md text-pretty"
          >
            {message.text}
          </p>
          {message.reason && (
            <p
              lang={htmlLang(message.language)}
              className="font-body text-body-md text-pretty"
            >
              {message.reason}
            </p>
          )}
          {message.nextStep && (
            <p
              lang={htmlLang(message.language)}
              className="font-body text-body-md text-pretty"
            >
              {message.nextStep}
            </p>
          )}
        </div>
      </div>
      {message.citations.length > 0 && (
        <div className="flex flex-col gap-space-2">
          {message.citations.map((citation) => {
            const resolved = resolveMessageCitation(citation, segmentsById);
            return (
              <MessageCitationButton
                key={citation.id}
                messageId={message.id}
                messageLanguage={message.language}
                resolved={resolved}
                selected={selectedCitationId === citation.id}
                onOpenCitation={onOpenCitation}
              />
            );
          })}
        </div>
      )}
    </article>
  );
}

function AnswerMessage({
  message,
  segmentsById,
  selectedCitationId,
  onOpenCitation,
}: {
  message: MessageWithCitations;
  segmentsById: ReadonlyMap<string, TranscriptSegment>;
  selectedCitationId: string | null;
  onOpenCitation: (selection: MessageCitationSelection) => void;
}) {
  return (
    <div className={ANSWER_CARD_CLASS}>
      <span className="sr-only">MedClarity answered</span>
      <p
        lang={htmlLang(message.language)}
        className="font-body text-body-md text-text-primary text-pretty"
      >
        {message.text}
      </p>
      {message.reason && (
        <p
          lang={htmlLang(message.language)}
          className="font-body text-caption text-text-secondary text-pretty"
        >
          {message.reason}
        </p>
      )}
      <div className="flex flex-col gap-space-2">
        {message.citations.map((citation: MessageCitation) => {
          const resolved = resolveMessageCitation(citation, segmentsById);
          return (
            <MessageCitationButton
              key={citation.id}
              messageId={message.id}
              messageLanguage={message.language}
              resolved={resolved}
              selected={selectedCitationId === citation.id}
              onOpenCitation={onOpenCitation}
            />
          );
        })}
      </div>
    </div>
  );
}

function PendingMessage({
  pending,
  retryEnabled,
  retryWaitCopy,
  onRetryPending,
}: {
  pending: PendingQuestion;
  retryEnabled: boolean;
  retryWaitCopy: string | null;
  onRetryPending: () => void;
}) {
  return (
    <li
      data-pending-question="true"
      data-pending-status={pending.status}
      className="flex flex-col gap-space-2"
    >
      <div className="flex justify-end">
        <div className={PATIENT_BUBBLE_CLASS}>
          <span className="sr-only">You asked</span>
          <p
            lang={htmlLang(pending.language)}
            className="font-body text-body-md text-text-primary text-pretty"
          >
            {pending.text}
          </p>
          {pending.status === 'submitting' && (
            <p
              role="status"
              aria-live="polite"
              className="font-body text-caption text-primary-700"
            >
              {FOLLOW_UP_SENDING_STATUS}
            </p>
          )}
        </div>
      </div>
      {pending.status === 'failed' && pending.failure && (
        <div
          role="alert"
          className="flex flex-col gap-space-2 rounded-md border-1 border-error-300 bg-error-100 p-space-3 text-error-900"
        >
          <div className="flex items-start gap-space-2">
            <AlertCircleIcon className="mt-space-1 size-icon shrink-0 text-error-700" />
            <p className="font-body text-body-md text-pretty">{pending.failure.message}</p>
          </div>
          <div className="flex flex-wrap items-center gap-space-2">
            <button
              type="button"
              onClick={onRetryPending}
              disabled={!retryEnabled}
              className={ERROR_ACTION_CLASS}
            >
              {FOLLOW_UP_RETRY_LABEL}
            </button>
            {retryWaitCopy && (
              <p role="status" aria-live="polite" className="font-body text-caption">
                {retryWaitCopy}
              </p>
            )}
          </div>
        </div>
      )}
    </li>
  );
}

export function MessageList({
  messages,
  pending,
  segmentsById,
  selectedCitationId,
  pinnedEmergencyId,
  retryEnabled,
  retryWaitCopy,
  onRetryPending,
  onOpenCitation,
}: MessageListProps) {
  const visibleMessages = messages.filter(
    (message) => !(message.kind === 'emergency' && message.id === pinnedEmergencyId),
  );
  const showList = visibleMessages.length > 0 || pending !== null;
  if (!showList) return null;
  return (
    <ol
      aria-label="Conversation messages"
      aria-live="polite"
      className="flex flex-col gap-space-3"
    >
      {visibleMessages.map((message) => (
        <li
          key={message.id}
          data-message-id={message.id}
          data-message-role={message.role}
          data-message-kind={message.kind}
          data-message-classification={message.classification ?? undefined}
          className={message.role === 'patient' ? 'flex justify-end' : 'flex'}
        >
          {message.role === 'patient' ? (
            <div className={PATIENT_BUBBLE_CLASS}>
              <span className="sr-only">You asked</span>
              <p
                lang={htmlLang(message.language)}
                className="font-body text-body-md text-text-primary text-pretty"
              >
                {message.text}
              </p>
            </div>
          ) : message.kind === 'answer' ? (
            <AnswerMessage
              message={message}
              segmentsById={segmentsById}
              selectedCitationId={selectedCitationId}
              onOpenCitation={onOpenCitation}
            />
          ) : (
            <MessageCard
              message={message}
              segmentsById={segmentsById}
              selectedCitationId={selectedCitationId}
              onOpenCitation={onOpenCitation}
            />
          )}
        </li>
      ))}
      {pending && (
        <PendingMessage
          pending={pending}
          retryEnabled={retryEnabled}
          retryWaitCopy={retryWaitCopy}
          onRetryPending={onRetryPending}
        />
      )}
    </ol>
  );
}
