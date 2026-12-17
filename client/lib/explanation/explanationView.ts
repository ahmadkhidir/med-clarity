import type {
  ExplanationCitation,
  ExplanationLanguage,
  ExplanationStatementWithCitations,
  SummarySection,
  TranscriptSegment,
} from '@/lib/api/types';
import {
  SUMMARY_SECTIONS,
  type SummarySectionMeta,
} from '@/lib/summary/summaryCopy';
import { EXPLANATION_SECTION_LABELS } from './translationCopy';

/**
 * Pure presentation helpers for the ready explanation (FEAT-005, C-018, screen
 * 04-consultation-chat). Sections stay in the fixed order Condition, Tests, Medicines,
 * Follow-up, Warning signs and statements stay ordered by position inside a section.
 */

export interface ExplanationSectionView {
  meta: SummarySectionMeta;
  statements: ExplanationStatementWithCitations[];
}

export interface ResolvedExplanationCitation {
  citation: ExplanationCitation;
  isReference: boolean;
  segment: TranscriptSegment | null;
  /** Transcript start offset, or null for medicine-reference citations. */
  timestampSeconds: number | null;
}

/**
 * Groups statements into the fixed section order with position ordering. Section headings
 * follow the explanation language (FEAT-007); empty-section copy stays the shared fixed
 * copy from FEAT-005.
 */
export function groupExplanationSections(
  statements: readonly ExplanationStatementWithCitations[],
  language: ExplanationLanguage = 'en-NG',
): ExplanationSectionView[] {
  return SUMMARY_SECTIONS.map((meta) => ({
    meta: { ...meta, label: EXPLANATION_SECTION_LABELS[language][meta.id] },
    statements: statements
      .filter((statement) => statement.section === meta.id)
      .slice()
      .sort((left, right) => left.position - right.position),
  }));
}

export function isReferenceCitation(citation: ExplanationCitation): boolean {
  return citation.medicineReferenceId !== null;
}

/** Resolves a citation against the consultation's loaded transcript segments. */
export function resolveExplanationCitation(
  citation: ExplanationCitation,
  segmentsById: ReadonlyMap<string, TranscriptSegment>,
): ResolvedExplanationCitation {
  const isReference = isReferenceCitation(citation);
  if (isReference) {
    return {
      citation,
      isReference: true,
      segment: null,
      timestampSeconds: null,
    };
  }
  return {
    citation,
    isReference: false,
    segment: citation.segmentId ? (segmentsById.get(citation.segmentId) ?? null) : null,
    timestampSeconds: citation.quoteStartSeconds,
  };
}

/** Groups citations for a statement, keeping reference and transcript sources distinct. */
export function resolveStatementCitations(
  statement: Pick<ExplanationStatementWithCitations, 'citations'>,
  segmentsById: ReadonlyMap<string, TranscriptSegment>,
): ResolvedExplanationCitation[] {
  return statement.citations.map((citation) =>
    resolveExplanationCitation(citation, segmentsById),
  );
}

/** Section order fallback for an empty statement list (all five sections stay visible). */
export function emptyExplanationSections(): ExplanationSectionView[] {
  return groupExplanationSections([]);
}

export function explanationSectionIsWarning(section: SummarySection): boolean {
  return section === 'warning_signs';
}
