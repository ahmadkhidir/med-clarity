import { describe, expect, it } from 'vitest';
import type {
  ExplanationCitation,
  ExplanationStatementWithCitations,
} from '@/lib/api/types';
import {
  buildExplanationSentences,
  explanationPlaybackProgress,
  formatAudioTime,
  highlightedSentenceIndex,
  splitSentences,
} from './explanationAudio';

/**
 * Sentence and progress estimation for explanation audio (FEAT-008, C-021).
 * C-021 sends no per-sentence timings, so these tests pin the documented
 * estimation: sentences join the part holding their midpoint and advance by
 * playback position inside the part.
 */

function statement(
  id: string,
  section: ExplanationStatementWithCitations['section'],
  text: string,
  position = 0,
): ExplanationStatementWithCitations {
  const citation: ExplanationCitation = {
    id: `citation-${id}`,
    statementId: id,
    segmentId: 'seg-1',
    medicineReferenceId: null,
    referenceField: null,
    quote: text,
    quoteTranslation: null,
    quoteLanguage: 'en-NG',
    createdAt: '2026-12-16T10:07:30Z',
    quoteStartSeconds: 42,
  };
  return {
    id,
    explanationId: 'explanation-1',
    section,
    text,
    position,
    createdAt: '2026-12-16T10:07:30Z',
    citations: [citation],
  };
}

describe('splitSentences (FEAT-008)', () => {
  it('splits at sentence terminators and keeps decimals inside a sentence', () => {
    expect(splitSentences('Take 2.5 mg now. Rest after! Are you dizzy?')).toEqual([
      'Take 2.5 mg now.',
      'Rest after!',
      'Are you dizzy?',
    ]);
  });

  it('keeps unterminated text as one sentence and drops empty pieces', () => {
    expect(splitSentences('  Take one tablet after breakfast  ')).toEqual([
      'Take one tablet after breakfast',
    ]);
    expect(splitSentences('')).toEqual([]);
    expect(splitSentences('First.  Second one')).toEqual(['First.', 'Second one']);
  });
});

describe('buildExplanationSentences (FEAT-008)', () => {
  it('orders sentences by section then position with statement-local indexes', () => {
    const sentences = buildExplanationSentences([
      statement('med', 'medicines', 'Take one tablet. Take it with food.', 0),
      statement('cond', 'condition', 'Your blood pressure is high.', 0),
    ]);
    expect(sentences.map((sentence) => sentence.text)).toEqual([
      'Your blood pressure is high.',
      'Take one tablet.',
      'Take it with food.',
    ]);
    expect(sentences[2]).toMatchObject({ statementId: 'med', sentenceIndex: 1, globalIndex: 2 });
  });
});

describe('highlightedSentenceIndex (FEAT-008, C-021)', () => {
  const weights = [10, 10, 10, 10];

  it('advances through a single part by playback position', () => {
    const base = { weights, partIndex: 0, partCount: 1, partDurationSeconds: 40 };
    expect(highlightedSentenceIndex({ ...base, currentTimeSeconds: 0 })).toBe(0);
    expect(highlightedSentenceIndex({ ...base, currentTimeSeconds: 12 })).toBe(1);
    expect(highlightedSentenceIndex({ ...base, currentTimeSeconds: 39 })).toBe(3);
    expect(highlightedSentenceIndex({ ...base, currentTimeSeconds: 99 })).toBe(3);
  });

  it('confines the highlight to the current part sentences', () => {
    const base = { weights, partCount: 2, partDurationSeconds: 20 };
    expect(highlightedSentenceIndex({ ...base, partIndex: 0, currentTimeSeconds: 0 })).toBe(0);
    expect(highlightedSentenceIndex({ ...base, partIndex: 0, currentTimeSeconds: 19 })).toBe(1);
    expect(highlightedSentenceIndex({ ...base, partIndex: 1, currentTimeSeconds: 0 })).toBe(2);
    expect(highlightedSentenceIndex({ ...base, partIndex: 1, currentTimeSeconds: 19 })).toBe(3);
  });

  it('returns null without sentences', () => {
    expect(
      highlightedSentenceIndex({
        weights: [],
        partIndex: 0,
        partCount: 1,
        partDurationSeconds: 10,
        currentTimeSeconds: 0,
      }),
    ).toBeNull();
  });
});

describe('explanationPlaybackProgress (FEAT-008, C-021)', () => {
  it('sums fetched part durations and estimates the rest from the current part', () => {
    const progress = explanationPlaybackProgress({
      partDurations: [30, null],
      partCount: 2,
      partIndex: 1,
      currentTimeSeconds: 15,
    });
    expect(progress.elapsedSeconds).toBe(45);
    expect(progress.totalSeconds).toBe(60);
    expect(progress.fraction).toBeCloseTo(0.75);
  });

  it('is zero before any part is fetched', () => {
    expect(
      explanationPlaybackProgress({
        partDurations: [],
        partCount: 1,
        partIndex: 0,
        currentTimeSeconds: 0,
      }),
    ).toEqual({ elapsedSeconds: 0, totalSeconds: 0, fraction: 0 });
  });
});

describe('formatAudioTime (FEAT-008)', () => {
  it('formats m:ss and guards invalid values', () => {
    expect(formatAudioTime(0)).toBe('0:00');
    expect(formatAudioTime(9)).toBe('0:09');
    expect(formatAudioTime(102)).toBe('1:42');
    expect(formatAudioTime(-5)).toBe('0:00');
    expect(formatAudioTime(Number.NaN)).toBe('0:00');
  });
});
