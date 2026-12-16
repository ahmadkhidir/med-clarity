'use client';

import type { TranscriptSegment, VisitSummaryItem } from '@/lib/api/types';
import {
  SUMMARY_EVIDENCE_TITLE,
  SUMMARY_HEADING,
  SUMMARY_RETRY_LABEL,
  SUMMARY_RETRYING_STATUS,
  SUMMARY_UNAVAILABLE_MESSAGE,
  SUMMARY_UNAVAILABLE_TITLE,
} from '@/lib/summary/summaryCopy';
import {
  groupSummarySections,
  resolveSummarySources,
  sectionIsWarning,
  summaryFlagDetails,
  summaryItemDisplayText,
} from '@/lib/summary/summaryView';
import { formatTranscriptTimestamp, speakerLabel } from '@/lib/transcript/transcriptFormat';
import { AlertTriangleIcon, ClockIcon, RetryIcon } from './ChatIcons';

/**
 * Visit summary display and extraction-failure/notice views for the Explanation tab
 * (FEAT-004, screen 04-consultation-chat, C-017, C-028).
 */

export interface SummarySourceSelection {
  itemId: string;
  sourceId: string;
  quote: string;
  segment: TranscriptSegment | null;
}

export interface VisitSummaryViewProps {
  items: readonly VisitSummaryItem[];
  segmentsById: ReadonlyMap<string, TranscriptSegment>;
  selectedSourceId: string | null;
  onOpenSource: (selection: SummarySourceSelection) => void;
}

const SECTION_CARD_CLASS =
  'flex flex-col gap-space-3 rounded-lg border-1 border-neutral-300 bg-surface p-space-4 shadow-1';
const WARNING_SECTION_CARD_CLASS =
  'flex flex-col gap-space-3 rounded-lg border-1 border-warning-300 bg-warning-100 p-space-4';
const SOURCE_BUTTON_CLASS =
  'flex min-h-touch-target w-full flex-col gap-space-1 rounded-md border-1 border-primary-300 bg-primary-100 p-space-3 text-left transition-colors hover:bg-primary-300';

export function VisitSummaryView({
  items,
  segmentsById,
  selectedSourceId,
  onOpenSource,
}: VisitSummaryViewProps) {
  const sections = groupSummarySections(items);

  return (
    <section
      aria-labelledby="visit-summary-heading"
      className="flex flex-col gap-space-4"
      data-summary="ready"
    >
      <h2
        id="visit-summary-heading"
        className="font-display text-heading-md text-primary-900"
      >
        {SUMMARY_HEADING}
      </h2>

      {sections.map(({ meta, items: sectionItems }) => {
        const warning = sectionIsWarning(meta.id);
        return (
          <article
            key={meta.id}
            aria-labelledby={`summary-section-${meta.id}`}
            data-summary-section={meta.id}
            className={warning ? WARNING_SECTION_CARD_CLASS : SECTION_CARD_CLASS}
          >
            <div className="flex items-center gap-space-2">
              {warning && (
                <AlertTriangleIcon className="size-icon shrink-0 text-warning-700" />
              )}
              <h3
                id={`summary-section-${meta.id}`}
                className={`font-display text-heading-md ${
                  warning ? 'text-warning-900' : 'text-primary-900'
                }`}
              >
                {meta.label}
              </h3>
            </div>

            {sectionItems.length === 0 ? (
              <p
                className={`font-body text-body-md text-pretty ${
                  warning ? 'text-warning-900' : 'text-text-secondary'
                }`}
              >
                {meta.emptyText}
              </p>
            ) : (
              <ul aria-label={`${meta.label} items`} className="flex flex-col gap-space-4">
                {sectionItems.map((item, index) => {
                  const flagDetails = summaryFlagDetails(item.flags);
                  const sources = resolveSummarySources(item, segmentsById);
                  return (
                    <li
                      key={item.id}
                      data-summary-item={item.id}
                      className={
                        index === 0
                          ? 'flex flex-col gap-space-2'
                          : 'flex flex-col gap-space-2 border-t-1 border-neutral-300 pt-space-4'
                      }
                    >
                      <p
                        className={`font-body text-body-md text-pretty ${
                          warning ? 'text-warning-900' : 'text-text-primary'
                        }`}
                      >
                        {summaryItemDisplayText(item)}
                      </p>

                      {flagDetails.map((flag) => (
                        <div
                          key={flag.flag}
                          data-summary-flag={flag.flag}
                          className="flex flex-col gap-space-1"
                        >
                          <span className="inline-flex w-fit items-center gap-space-1 rounded-full border-1 border-warning-300 bg-warning-100 px-space-2 py-space-1 font-body text-caption text-warning-900">
                            <AlertTriangleIcon className="size-icon shrink-0 text-warning-700" />
                            {flag.label}
                          </span>
                          {flag.note && (
                            <p className="font-body text-caption text-text-secondary">
                              {flag.note}
                            </p>
                          )}
                        </div>
                      ))}

                      {sources.map((source) => {
                        const timestamp = source.segment
                          ? formatTranscriptTimestamp(source.segment.startSeconds)
                          : null;
                        const speaker = source.segment ? speakerLabel(source.segment) : null;
                        const expanded = selectedSourceId === source.sourceId;
                        return (
                          <button
                            key={source.sourceId}
                            type="button"
                            onClick={() =>
                              onOpenSource({
                                itemId: item.id,
                                sourceId: source.sourceId,
                                quote: source.quote,
                                segment: source.segment,
                              })
                            }
                            aria-expanded={expanded}
                            aria-controls={expanded ? 'summary-evidence' : undefined}
                            className={SOURCE_BUTTON_CLASS}
                          >
                            <span className="sr-only">{`Open ${SUMMARY_EVIDENCE_TITLE}: `}</span>
                            <span className="flex items-center gap-space-1 font-body text-caption text-primary-700">
                              <ClockIcon className="size-icon shrink-0" />
                              {speaker && timestamp
                                ? `${speaker} · ${timestamp}`
                                : (timestamp ?? 'Source')}
                            </span>
                            <span className="font-body text-caption text-text-primary text-pretty">
                              {source.quote}
                            </span>
                          </button>
                        );
                      })}
                    </li>
                  );
                })}
              </ul>
            )}
          </article>
        );
      })}
    </section>
  );
}

export interface ExtractionFailedViewProps {
  retrying: boolean;
  retryFailure: string | null;
  canRetry: boolean;
  onRetry: () => void;
}

export function ExtractionFailedView({
  retrying,
  retryFailure,
  canRetry,
  onRetry,
}: ExtractionFailedViewProps) {
  return (
    <section
      aria-labelledby="summary-unavailable-title"
      data-summary="failed"
      className="flex flex-col gap-space-4 rounded-lg border-1 border-warning-300 bg-warning-100 p-space-5 text-warning-900 shadow-1"
    >
      <div className="flex items-start gap-space-3">
        <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
        <div className="flex flex-col gap-space-2">
          <h2
            id="summary-unavailable-title"
            className="font-display text-heading-md text-warning-900"
          >
            {SUMMARY_UNAVAILABLE_TITLE}
          </h2>
          <p className="font-body text-body-md">{SUMMARY_UNAVAILABLE_MESSAGE}</p>
        </div>
      </div>

      {retryFailure && (
        <p role="alert" className="font-body text-body-md text-error-900">
          {retryFailure}
        </p>
      )}

      <div>
        <button
          type="button"
          onClick={onRetry}
          disabled={retrying || !canRetry}
          className="inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md border-1 border-neutral-500 bg-surface p-space-4 font-body text-label text-text-primary transition-colors hover:bg-primary-100 disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary phablet:w-auto"
        >
          <RetryIcon className="size-icon shrink-0" />
          <span>{retrying ? SUMMARY_RETRYING_STATUS : SUMMARY_RETRY_LABEL}</span>
        </button>
      </div>

      {retrying && (
        <p role="status" aria-live="polite" className="font-body text-caption">
          {SUMMARY_RETRYING_STATUS}
        </p>
      )}
    </section>
  );
}

export function NoInstructionsNotice({ message }: { message: string }) {
  return (
    <section
      data-summary="no-instructions"
      className="flex items-start gap-space-3 rounded-lg border-1 border-neutral-300 bg-surface p-space-5 shadow-1"
    >
      <ClockIcon className="mt-space-1 size-icon shrink-0 text-primary-700" />
      <p className="font-body text-body-md text-text-primary text-pretty">{message}</p>
    </section>
  );
}
