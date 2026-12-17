'use client';

import type { ReactNode } from 'react';
import type {
  ExplanationCitation,
  ExplanationLanguage,
  ExplanationStatementWithCitations,
  TranscriptSegment,
} from '@/lib/api/types';
import {
  EXPLANATION_EVIDENCE_OPEN_PREFIX,
  EXPLANATION_GENERAL_MEDICINE_LABEL,
  EXPLANATION_HEADING,
  EXPLANATION_REFERENCE_FIELD_LABELS,
} from '@/lib/explanation/explanationCopy';
import {
  explanationSectionIsWarning,
  groupExplanationSections,
  resolveStatementCitations,
} from '@/lib/explanation/explanationView';
import { formatTranscriptTimestamp, speakerLabel } from '@/lib/transcript/transcriptFormat';
import { splitSentences } from '@/lib/explanation/explanationAudio';
import { htmlLang } from '@/lib/follow_up/followUpView';
import { EXPLANATION_TRANSLATION_LABELS } from '@/lib/explanation/translationCopy';
import { AlertTriangleIcon, ClockIcon } from './ChatIcons';
import type { ExplanationCitationSelection } from './ExplanationEvidencePanel';

/**
 * Ready explanation sections, statements, and citations for the Explanation tab (FEAT-005,
 * C-018, screen 04-consultation-chat). Citation taps open evidence; reference citations are
 * labelled general medicine information without a timestamp.
 */

export interface ExplanationViewProps {
  statements: readonly ExplanationStatementWithCitations[];
  segmentsById: ReadonlyMap<string, TranscriptSegment>;
  selectedCitationId: string | null;
  onOpenCitation: (selection: ExplanationCitationSelection) => void;
  /** Language of the displayed explanation version; headings and quote translations follow it (FEAT-007). */
  language?: ExplanationLanguage;
  /** Language picker trigger shown beside the explanation heading (FEAT-007). */
  headerAction?: ReactNode;
  /** Sentence currently being read aloud (FEAT-008); null when not playing or paused. */
  highlightedSentence?: { statementId: string; sentenceIndex: number } | null;
}

const SECTION_CARD_CLASS =
  'flex flex-col gap-space-3 rounded-lg border-1 border-neutral-300 bg-surface p-space-4 shadow-1';
const WARNING_SECTION_CARD_CLASS =
  'flex flex-col gap-space-3 rounded-lg border-1 border-warning-300 bg-warning-100 p-space-4';
const TRANSCRIPT_CITATION_CLASS =
  'flex min-h-touch-target w-full flex-col gap-space-1 rounded-md border-1 border-primary-300 bg-primary-100 p-space-3 text-left transition-colors hover:bg-primary-300';
const REFERENCE_CITATION_CLASS =
  'flex min-h-touch-target w-full flex-col gap-space-1 rounded-md border-1 border-neutral-300 bg-neutral-100 p-space-3 text-left transition-colors hover:bg-primary-100';

function CitationButton({
  statementId,
  citation,
  resolved,
  selected,
  language,
  onOpenCitation,
}: {
  statementId: string;
  citation: ExplanationCitation;
  resolved: ReturnType<typeof resolveStatementCitations>[number];
  selected: boolean;
  language: ExplanationLanguage;
  onOpenCitation: (selection: ExplanationCitationSelection) => void;
}) {
  const timestamp =
    resolved.timestampSeconds !== null
      ? formatTranscriptTimestamp(resolved.timestampSeconds)
      : null;
  const speaker = resolved.segment ? speakerLabel(resolved.segment) : null;
  const referenceField = citation.referenceField;
  return (
    <button
      type="button"
      data-explanation-citation={citation.id}
      data-citation-kind={resolved.isReference ? 'reference' : 'transcript'}
      onClick={() =>
        onOpenCitation({
          statementId,
          citation,
          segment: resolved.segment,
        })
      }
      aria-expanded={selected}
      aria-controls={selected ? 'explanation-evidence' : undefined}
      className={resolved.isReference ? REFERENCE_CITATION_CLASS : TRANSCRIPT_CITATION_CLASS}
    >
      <span className="sr-only">{EXPLANATION_EVIDENCE_OPEN_PREFIX}</span>
      {resolved.isReference ? (
        <span className="flex flex-wrap items-center gap-space-1 font-body text-caption text-primary-700">
          <span>{EXPLANATION_GENERAL_MEDICINE_LABEL}</span>
          {referenceField && (
            <>
              <span aria-hidden="true">·</span>
              <span>{EXPLANATION_REFERENCE_FIELD_LABELS[referenceField]}</span>
            </>
          )}
        </span>
      ) : (
        <span className="flex items-center gap-space-1 font-body text-caption text-primary-700">
          <ClockIcon className="size-icon shrink-0" />
          {speaker && timestamp ? `${speaker} · ${timestamp}` : (timestamp ?? 'Source')}
        </span>
      )}
      <span
        lang={citation.quoteLanguage ?? undefined}
        className="font-body text-caption text-text-primary text-pretty"
      >
        {citation.quote}
      </span>
      {citation.quoteTranslation && (
        <span className="flex flex-col gap-space-1 border-t-1 border-neutral-300 pt-space-2">
          <span className="font-body text-caption text-text-secondary">
            {EXPLANATION_TRANSLATION_LABELS[language]}
          </span>
          <span
            lang={htmlLang(language)}
            className="font-body text-caption text-text-primary text-pretty"
          >
            {citation.quoteTranslation}
          </span>
        </span>
      )}
    </button>
  );
}

/**
 * Statement text with the sentence being read aloud marked (FEAT-008, C-021).
 * Only the highlighted statement is split into sentences; every other
 * statement keeps its plain text.
 */
function HighlightedStatementText({
  text,
  sentenceIndex,
}: {
  text: string;
  sentenceIndex: number;
}) {
  const sentences = splitSentences(text);
  if (sentenceIndex < 0 || sentenceIndex >= sentences.length) return <>{text}</>;
  return (
    <>
      {sentences.map((sentence, index) => (
        <span key={index}>
          {index === sentenceIndex ? (
            <mark
              data-highlighted-sentence={index}
              className="rounded-sm bg-primary-100 text-inherit"
            >
              {sentence}
            </mark>
          ) : (
            sentence
          )}
          {index < sentences.length - 1 ? ' ' : ''}
        </span>
      ))}
    </>
  );
}

export function ExplanationView({
  statements,
  segmentsById,
  selectedCitationId,
  onOpenCitation,
  language = 'en-NG',
  headerAction,
  highlightedSentence = null,
}: ExplanationViewProps) {
  const sections = groupExplanationSections(statements, language);

  return (
    <section
      aria-labelledby="explanation-heading"
      data-explanation="ready"
      className="flex flex-col gap-space-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-space-3">
        <h2 id="explanation-heading" className="font-display text-heading-md text-primary-900">
          {EXPLANATION_HEADING}
        </h2>
        {headerAction}
      </div>

      {sections.map(({ meta, statements: sectionStatements }) => {
        const warning = explanationSectionIsWarning(meta.id);
        return (
          <article
            key={meta.id}
            aria-labelledby={`explanation-section-${meta.id}`}
            data-explanation-section={meta.id}
            className={warning ? WARNING_SECTION_CARD_CLASS : SECTION_CARD_CLASS}
          >
            <div className="flex items-center gap-space-2">
              {warning && (
                <AlertTriangleIcon className="size-icon shrink-0 text-warning-700" />
              )}
              <h3
                id={`explanation-section-${meta.id}`}
                className={`font-display text-heading-md ${
                  warning ? 'text-warning-900' : 'text-primary-900'
                }`}
              >
                {meta.label}
              </h3>
            </div>

            {sectionStatements.length === 0 ? (
              <p
                className={`font-body text-body-md text-pretty ${
                  warning ? 'text-warning-900' : 'text-text-secondary'
                }`}
              >
                {meta.emptyText}
              </p>
            ) : (
              <ul
                aria-label={`${meta.label} statements`}
                className="flex flex-col gap-space-4"
              >
                {sectionStatements.map((statement, index) => {
                  const citations = resolveStatementCitations(statement, segmentsById);
                  return (
                    <li
                      key={statement.id}
                      data-explanation-statement={statement.id}
                      className={
                        index === 0
                          ? 'flex flex-col gap-space-3'
                          : 'flex flex-col gap-space-3 border-t-1 border-neutral-300 pt-space-4'
                      }
                    >
                      <p
                        className={`font-body text-body-lg text-pretty ${
                          warning ? 'text-warning-900' : 'text-text-primary'
                        }`}
                      >
                        {highlightedSentence?.statementId === statement.id ? (
                          <HighlightedStatementText
                            text={statement.text}
                            sentenceIndex={highlightedSentence.sentenceIndex}
                          />
                        ) : (
                          statement.text
                        )}
                      </p>
                      <div className="flex flex-col gap-space-2">
                        {citations.map((resolved) => (
                          <CitationButton
                            key={resolved.citation.id}
                            statementId={statement.id}
                            citation={resolved.citation}
                            resolved={resolved}
                            selected={selectedCitationId === resolved.citation.id}
                            language={language}
                            onOpenCitation={onOpenCitation}
                          />
                        ))}
                      </div>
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
