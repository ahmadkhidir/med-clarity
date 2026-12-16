import { describe, expect, it } from 'vitest';
import { ApiError } from '@/lib/api/client';
import type {
  Explanation,
  ExplanationCitation,
  ExplanationStatementWithCitations,
  TranscriptSegment,
} from '@/lib/api/types';
import {
  EXPLANATION_PENDING_NOTE,
  EXPLANATION_PENDING_TITLE,
  EXPLANATION_RETRY_LABEL,
  EXPLANATION_UNAVAILABLE_MESSAGE,
  EXPLANATION_UNAVAILABLE_TITLE,
} from './explanationCopy';
import {
  explanationConflictState,
  explanationReducer,
  initialExplanationState,
} from './explanationState';
import {
  groupExplanationSections,
  resolveExplanationCitation,
  resolveStatementCitations,
} from './explanationView';

const explanation: Explanation = {
  id: 'explanation-1',
  consultationId: 'consult-1',
  language: 'en-NG',
  status: 'ready',
  createdAt: '2026-12-16T10:07:00Z',
  updatedAt: '2026-12-16T10:07:30Z',
};

const segment: TranscriptSegment = {
  id: 'seg-1',
  consultationId: 'consult-1',
  recordingId: 'recording-1',
  speaker: 'clinician',
  startSeconds: 42,
  endSeconds: 55,
  text: 'Take one tablet after breakfast.',
  confidence: 0.91,
  unclear: false,
  createdAt: '2026-12-16T10:05:00Z',
};

function citation(
  id: string,
  statementId: string,
  overrides: Partial<ExplanationCitation> = {},
): ExplanationCitation {
  return {
    id,
    statementId,
    segmentId: 'seg-1',
    medicineReferenceId: null,
    referenceField: null,
    quote: 'Take one tablet after breakfast.',
    quoteTranslation: null,
    quoteLanguage: 'en-NG',
    createdAt: '2026-12-16T10:07:30Z',
    quoteStartSeconds: 42,
    ...overrides,
  };
}

function statement(
  id: string,
  section: ExplanationStatementWithCitations['section'],
  position: number,
  overrides: Partial<ExplanationStatementWithCitations> = {},
): ExplanationStatementWithCitations {
  return {
    id,
    explanationId: 'explanation-1',
    section,
    text: `${section} statement ${id}`,
    position,
    createdAt: '2026-12-16T10:07:30Z',
    citations: [citation(`citation-${id}`, id)],
    ...overrides,
  };
}

describe('explanation copy conventions (FEAT-005, screen 04-consultation-chat)', () => {
  it('exposes the settled pending, failed, and retry copy', () => {
    expect(EXPLANATION_PENDING_TITLE).toBe('Writing your explanation');
    expect(EXPLANATION_PENDING_NOTE).toBe('The visit summary stays below until it is ready.');
    expect(EXPLANATION_UNAVAILABLE_TITLE).toBe('Explanation unavailable');
    expect(EXPLANATION_UNAVAILABLE_MESSAGE).toBe(
      'The visit summary stays below. Try again to see the explanation.',
    );
    expect(EXPLANATION_RETRY_LABEL).toBe('Retry explanation');
  });
});

describe('explanation lifecycle state (FEAT-005, C-018, C-020)', () => {
  it('never exposes statements while pending, failed, or loading', () => {
    const ready = explanationReducer(initialExplanationState, {
      type: 'load/ready',
      explanation,
      statements: [statement('s1', 'condition', 0)],
    });
    expect(ready.phase).toBe('ready');
    expect(ready.statements).toHaveLength(1);

    const pending = explanationReducer(ready, { type: 'load/pending' });
    expect(pending.phase).toBe('pending');
    expect(pending.explanation).toBeNull();
    expect(pending.statements).toEqual([]);

    const failed = explanationReducer(
      { ...ready, retrying: true, retryFailure: 'Try again.' },
      { type: 'load/failed' },
    );
    expect(failed.phase).toBe('failed');
    expect(failed.explanation).toBeNull();
    expect(failed.statements).toEqual([]);
    expect(failed.retrying).toBe(false);
    expect(failed.retryFailure).toBeNull();

    const loading = explanationReducer(ready, { type: 'load/start' });
    expect(loading.phase).toBe('loading');
    expect(loading.statements).toEqual([]);
  });

  it('returns retry to pending, then ready on success or failed on repeated failure', () => {
    let state = explanationReducer(initialExplanationState, { type: 'load/failed' });
    state = explanationReducer(state, { type: 'retry/start' });
    expect(state.retrying).toBe(true);
    expect(state.phase).toBe('failed');

    state = explanationReducer(state, { type: 'retry/failed', message: 'No connection.' });
    expect(state.retrying).toBe(false);
    expect(state.retryFailure).toBe('No connection.');
    expect(state.phase).toBe('failed');

    state = explanationReducer(state, { type: 'retry/start' });
    state = explanationReducer(state, { type: 'retry/accepted' });
    expect(state.phase).toBe('pending');
    expect(state.retrying).toBe(false);
    expect(state.retryFailure).toBeNull();
    expect(state.statements).toEqual([]);

    state = explanationReducer(state, { type: 'load/ready', explanation, statements: [] });
    expect(state.phase).toBe('ready');
    expect(state.explanation?.id).toBe('explanation-1');

    state = explanationReducer(state, { type: 'load/failed' });
    expect(state.phase).toBe('failed');
    expect(state.statements).toEqual([]);
  });

  it('clears explanation content on reset', () => {
    const ready = explanationReducer(initialExplanationState, {
      type: 'load/ready',
      explanation,
      statements: [statement('s1', 'condition', 0)],
    });
    const reset = explanationReducer(ready, { type: 'reset' });
    expect(reset).toEqual(initialExplanationState);
  });

  it('classifies C-018 conflicts as pending or failed from code, hint, and consultation status', () => {
    const conflict = (overrides: Partial<ConstructorParameters<typeof ApiError>[0]>) =>
      new ApiError({
        kind: 'http',
        status: 409,
        message: 'Conflict',
        retryable: false,
        ...overrides,
      });

    expect(explanationConflictState(conflict({ code: 'explanation_pending' }))).toBe('pending');
    expect(explanationConflictState(conflict({ code: 'explanation_pending', retryable: true }))).toBe(
      'pending',
    );
    expect(explanationConflictState(conflict({ code: 'explanation_failed' }))).toBe('failed');
    expect(explanationConflictState(conflict({ retryable: true }))).toBe('failed');
    expect(explanationConflictState(conflict({}), 'failed')).toBe('failed');
    expect(explanationConflictState(conflict({}), 'processing')).toBe('pending');
  });
});

describe('explanation presentation logic (FEAT-005, C-018)', () => {
  it('keeps the five sections in fixed order, orders statements by position, and keeps empty-section copy', () => {
    const statements = [
      statement('w1', 'warning_signs', 0),
      statement('m2', 'medicines', 1),
      statement('c1', 'condition', 1),
      statement('m1', 'medicines', 0),
      statement('c0', 'condition', 0),
    ];

    const sections = groupExplanationSections(statements);

    expect(sections.map((section) => section.meta.id)).toEqual([
      'condition',
      'tests',
      'medicines',
      'follow_up',
      'warning_signs',
    ]);
    expect(sections[0].statements.map((entry) => entry.id)).toEqual(['c0', 'c1']);
    expect(sections[1].statements).toEqual([]);
    expect(sections[1].meta.emptyText).toBe('The visit did not cover tests.');
    expect(sections[2].statements.map((entry) => entry.id)).toEqual(['m1', 'm2']);
    expect(sections[3].meta.emptyText).toBe('The visit did not cover follow-up.');
    expect(sections[4].statements.map((entry) => entry.id)).toEqual(['w1']);
    expect(sections.map((section) => section.meta.emptyText)).toEqual([
      'The visit did not cover the condition.',
      'The visit did not cover tests.',
      'No medicine was mentioned.',
      'The visit did not cover follow-up.',
      'The visit did not cover warning signs.',
    ]);
  });

  it('resolves transcript citations to their segment and reference citations to no audio', () => {
    const segmentsById = new Map([[segment.id, segment]]);
    const transcript = citation('t1', 's1');
    const reference = citation('r1', 's1', {
      segmentId: null,
      medicineReferenceId: 'ref-1',
      referenceField: 'uses',
      quote: 'Take with food.',
      quoteLanguage: null,
      quoteStartSeconds: null,
    });

    const resolvedTranscript = resolveExplanationCitation(transcript, segmentsById);
    expect(resolvedTranscript).toEqual({
      citation: transcript,
      isReference: false,
      segment,
      timestampSeconds: 42,
    });

    const resolvedReference = resolveExplanationCitation(reference, segmentsById);
    expect(resolvedReference).toEqual({
      citation: reference,
      isReference: true,
      segment: null,
      timestampSeconds: null,
    });

    const resolvedMissing = resolveExplanationCitation(
      citation('t2', 's1', { segmentId: 'missing', quoteStartSeconds: 50 }),
      segmentsById,
    );
    expect(resolvedMissing.segment).toBeNull();
    expect(resolvedMissing.timestampSeconds).toBe(50);

    const both = resolveStatementCitations(
      { citations: [transcript, reference] },
      segmentsById,
    );
    expect(both.map((entry) => entry.isReference)).toEqual([false, true]);
  });
});
