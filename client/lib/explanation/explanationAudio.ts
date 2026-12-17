import type {
  ExplanationLanguage,
  ExplanationStatementWithCitations,
} from '@/lib/api/types';
import { groupExplanationSections } from './explanationView';

/**
 * Pure sentence and playback-progress logic for the explanation audio player
 * (FEAT-008, C-021, screen 04-consultation-chat).
 *
 * C-021 carries part index, part count, and part duration but no per-sentence
 * timings, and the server chunks whole sentences into parts. The client
 * therefore estimates which part a sentence belongs to from its share of the
 * explanation text and advances the highlight inside that part by playback
 * position, so the text being read stays marked without inventing timings
 * the contract does not send.
 */

export interface ExplanationSentenceRef {
  statementId: string;
  /** Zero-based index of this sentence inside its statement. */
  sentenceIndex: number;
  /** Zero-based index across the whole explanation in display order. */
  globalIndex: number;
  text: string;
  /** Character weight used only to estimate sentence position inside a part. */
  weight: number;
}

const SENTENCE_TERMINATORS = new Set(['.', '!', '?', '\u2026']);

/**
 * Splits statement text at sentence boundaries. A terminator only ends a
 * sentence when it is followed by whitespace or the end of the text, so
 * decimals such as "2.5 mg" stay inside one sentence.
 */
export function splitSentences(text: string): string[] {
  const sentences: string[] = [];
  let start = 0;
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (!char || !SENTENCE_TERMINATORS.has(char)) continue;
    // Consume a run of terminators (for example "?!" or "...") as one boundary.
    let end = index + 1;
    while (end < text.length && text[end] && SENTENCE_TERMINATORS.has(text[end])) {
      end += 1;
    }
    const next = text[end];
    if (next !== undefined && !/\s/.test(next)) continue;
    // Closing quotes or brackets after the terminator belong to the sentence.
    while (
      end < text.length &&
      (text[end] === '"' || text[end] === "'" || text[end] === ')' || text[end] === ']')
    ) {
      end += 1;
    }
    const sentence = text.slice(start, end).trim();
    if (sentence.length > 0) sentences.push(sentence);
    start = end;
    index = end - 1;
  }
  const tail = text.slice(start).trim();
  if (tail.length > 0) sentences.push(tail);
  return sentences;
}

/** Ordered sentence index for a ready explanation in the order it is displayed. */
export function buildExplanationSentences(
  statements: readonly ExplanationStatementWithCitations[],
  language: ExplanationLanguage = 'en-NG',
): ExplanationSentenceRef[] {
  const sentences: ExplanationSentenceRef[] = [];
  for (const section of groupExplanationSections(statements, language)) {
    for (const statement of section.statements) {
      const parts = splitSentences(statement.text);
      parts.forEach((text, sentenceIndex) => {
        sentences.push({
          statementId: statement.id,
          sentenceIndex,
          globalIndex: sentences.length,
          text,
          weight: Math.max(1, text.length),
        });
      });
    }
  }
  return sentences;
}

export function sentenceWeights(
  sentences: readonly ExplanationSentenceRef[],
): readonly number[] {
  return sentences.map((sentence) => sentence.weight);
}

function clamp01(value: number): number {
  if (!Number.isFinite(value) || value < 0) return 0;
  return value > 1 ? 1 : value;
}

/**
 * Estimates the global sentence being read for a playback position. Sentences
 * join the part holding their midpoint, and the position inside the part
 * advances the highlight across that part's sentences by text weight.
 */
export function highlightedSentenceIndex(input: {
  weights: readonly number[];
  partIndex: number;
  partCount: number;
  partDurationSeconds: number;
  currentTimeSeconds: number;
}): number | null {
  const { weights } = input;
  if (weights.length === 0) return null;
  const partCount = Math.max(1, Math.floor(input.partCount) || 1);
  const partIndex = Math.min(partCount - 1, Math.max(0, Math.floor(input.partIndex) || 0));
  const totalWeight = weights.reduce((sum, weight) => sum + weight, 0);
  if (totalWeight <= 0) return null;

  const cumulative: number[] = [];
  let running = 0;
  for (const weight of weights) {
    running += weight;
    cumulative.push(running);
  }

  const partOf = (sentenceIndex: number): number => {
    const startWeight = sentenceIndex === 0 ? 0 : (cumulative[sentenceIndex - 1] ?? 0);
    const midpoint = startWeight + (weights[sentenceIndex] ?? 0) / 2;
    return Math.min(partCount - 1, Math.floor((midpoint / totalWeight) * partCount));
  };

  const inPart: number[] = [];
  for (let index = 0; index < weights.length; index += 1) {
    if (partOf(index) === partIndex) inPart.push(index);
  }
  if (inPart.length === 0) {
    return Math.min(weights.length - 1, Math.floor((partIndex / partCount) * weights.length));
  }

  const fraction = clamp01(
    input.partDurationSeconds > 0 ? input.currentTimeSeconds / input.partDurationSeconds : 0,
  );
  const first = inPart[0] ?? 0;
  const partStartWeight = first === 0 ? 0 : (cumulative[first - 1] ?? 0);
  const partEndWeight = cumulative[inPart[inPart.length - 1] ?? first] ?? totalWeight;
  const target = partStartWeight + fraction * (partEndWeight - partStartWeight);
  for (const sentenceIndex of inPart) {
    if ((cumulative[sentenceIndex] ?? totalWeight) > target) return sentenceIndex;
  }
  return inPart[inPart.length - 1] ?? first;
}

export interface ExplanationPlaybackProgress {
  elapsedSeconds: number;
  /** Estimated jointly from fetched part durations; unknown parts reuse the current part. */
  totalSeconds: number;
  fraction: number;
}

/** Overall progress across ordered parts from the durations fetched so far (C-021). */
export function explanationPlaybackProgress(input: {
  partDurations: readonly (number | null)[];
  partCount: number;
  partIndex: number;
  currentTimeSeconds: number;
}): ExplanationPlaybackProgress {
  const partCount = Math.max(1, Math.floor(input.partCount) || 1);
  const partIndex = Math.min(partCount - 1, Math.max(0, Math.floor(input.partIndex) || 0));
  const known = (index: number): number | null => {
    const value = input.partDurations[index];
    return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null;
  };

  let elapsed = Math.max(0, input.currentTimeSeconds || 0);
  let knownTotal = 0;
  let unknownCount = 0;
  let currentDuration: number | null = null;
  for (let index = 0; index < partCount; index += 1) {
    const duration = known(index);
    if (index === partIndex) currentDuration = duration;
    if (duration === null) {
      unknownCount += 1;
    } else {
      knownTotal += duration;
      if (index < partIndex) elapsed += duration;
    }
  }
  const estimate = currentDuration ?? knownTotal ?? 0;
  const total = knownTotal + unknownCount * estimate;
  return {
    elapsedSeconds: elapsed,
    totalSeconds: total,
    fraction: total > 0 ? clamp01(elapsed / total) : 0,
  };
}

/** Formats a playback position as m:ss (h:mm:ss past an hour), for the player time label. */
export function formatAudioTime(seconds: number): string {
  const safe = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0;
  const hours = Math.floor(safe / 3600);
  const minutes = Math.floor((safe % 3600) / 60);
  const rest = safe % 60;
  const pad = (value: number): string => String(value).padStart(2, '0');
  return hours > 0 ? `${hours}:${pad(minutes)}:${pad(rest)}` : `${minutes}:${pad(rest)}`;
}
