import type {
  SummaryFlag,
  SummaryItem,
  SummarySection,
  TranscriptSegment,
  VisitSummaryItem,
} from '@/lib/api/types';
import {
  SUMMARY_FLAG_META,
  SUMMARY_SECTIONS,
  type SummaryFlagMeta,
  type SummarySectionMeta,
} from './summaryCopy';

/**
 * Pure presentation helpers for the visit summary (FEAT-004, C-017, screen
 * 04-consultation-chat). Sections stay in the fixed order Condition, Tests, Medicines,
 * Follow-up, Warning signs and items stay ordered by position inside a section.
 */

export interface SummarySectionView {
  meta: SummarySectionMeta;
  items: VisitSummaryItem[];
}

export interface ResolvedSummarySource {
  sourceId: string;
  segmentId: string;
  quote: string;
  segment: TranscriptSegment | null;
}

/** Groups ready summary items into the fixed section order with position ordering. */
export function groupSummarySections(
  items: readonly VisitSummaryItem[],
): SummarySectionView[] {
  return SUMMARY_SECTIONS.map((meta) => ({
    meta,
    items: items
      .filter((item) => item.section === meta.id)
      .slice()
      .sort((left, right) => left.position - right.position),
  }));
}

/** Returns every applicable flag label and note in the fixed flag order. */
export function summaryFlagDetails(flags: readonly SummaryFlag[]): SummaryFlagMeta[] {
  const selected = new Set(flags);
  return SUMMARY_FLAG_META.filter((meta) => selected.has(meta.flag));
}

/** Normalizes a medicine name for generic-name de-duplication (FEAT-004). */
export function normalizeMedicineName(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '');
}

/**
 * Patient-visible item text. A uniquely matched brand medicine shows
 * "BrandName (generic: GenericName)"; a spoken generic name gets no redundant label.
 */
export function summaryItemDisplayText(item: SummaryItem): string {
  if (item.section !== 'medicines' || !item.genericName) return item.text;
  const genericName = item.genericName.trim();
  if (!genericName) return item.text;
  const normalizedText = normalizeMedicineName(item.text);
  const normalizedGeneric = normalizeMedicineName(genericName);
  if (normalizedGeneric.length === 0) return item.text;
  if (
    normalizedText === normalizedGeneric ||
    normalizedText.includes(normalizedGeneric)
  ) {
    return item.text;
  }
  return `${item.text} (generic: ${genericName})`;
}

/** Resolves each SummarySource quote against the linked TranscriptSegment (C-015). */
export function resolveSummarySources(
  item: Pick<VisitSummaryItem, 'sources'>,
  segmentsById: ReadonlyMap<string, TranscriptSegment>,
): ResolvedSummarySource[] {
  return item.sources.map((source) => ({
    sourceId: source.id,
    segmentId: source.segmentId,
    quote: source.quote,
    segment: segmentsById.get(source.segmentId) ?? null,
  }));
}

export function sectionIsWarning(section: SummarySection): boolean {
  return section === 'warning_signs';
}
