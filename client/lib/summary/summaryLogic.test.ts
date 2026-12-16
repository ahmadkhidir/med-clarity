import { describe, expect, it } from 'vitest';
import type {
  ClientRecording,
  Consultation,
  SummarySource,
  TranscriptSegment,
  VisitSummary,
  VisitSummaryItem,
} from '@/lib/api/types';
import { offlineChatFailure } from '@/lib/transcript/transcriptState';
import {
  consultationChatReducer,
  consultationViewStateFor,
  hasTranscriptTabs,
  initialConsultationChatState,
  phaseForSummary,
  type ConsultationChatState,
} from './consultationChatState';
import {
  groupSummarySections,
  normalizeMedicineName,
  resolveSummarySources,
  summaryFlagDetails,
  summaryItemDisplayText,
} from './summaryView';

const consultation: Consultation = {
  id: 'consult-1',
  status: 'ready',
  createdAt: '2026-12-16T10:00:00Z',
  updatedAt: '2026-12-16T10:05:00Z',
  followUpDate: null,
  retentionExpiresAt: '2026-12-30T10:00:00Z',
};

const recording: ClientRecording = {
  id: 'recording-1',
  status: 'transcribed',
  durationSeconds: 120,
  mimeType: 'audio/webm',
  sizeBytes: 1000,
  rejectionReason: null,
  uploadedAt: '2026-12-16T10:00:00Z',
  expiresAt: '2026-12-17T10:00:00Z',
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

const summary: VisitSummary = {
  id: 'summary-1',
  consultationId: 'consult-1',
  status: 'ready',
  createdAt: '2026-12-16T10:06:00Z',
  updatedAt: '2026-12-16T10:06:00Z',
};

function source(overrides: Partial<SummarySource> = {}): SummarySource {
  return {
    id: 'source-1',
    summaryItemId: 'item-1',
    segmentId: 'seg-1',
    quote: 'Take one tablet after breakfast.',
    ...overrides,
  };
}

function item(
  id: string,
  section: VisitSummaryItem['section'],
  position: number,
  overrides: Partial<VisitSummaryItem> = {},
): VisitSummaryItem {
  return {
    id,
    summaryId: 'summary-1',
    section,
    text: `${section} item ${id}`,
    position,
    flags: [],
    genericName: null,
    createdAt: '2026-12-16T10:06:00Z',
    sources: [source({ id: `source-${id}`, summaryItemId: id })],
    ...overrides,
  };
}

describe('visit summary presentation logic (FEAT-004, screen 04-consultation-chat)', () => {
  it('keeps the five sections in fixed order and orders items by position inside each', () => {
    const items = [
      item('w1', 'warning_signs', 0),
      item('m2', 'medicines', 1),
      item('c1', 'condition', 1),
      item('m1', 'medicines', 0),
      item('c0', 'condition', 0),
    ];

    const sections = groupSummarySections(items);

    expect(sections.map((section) => section.meta.id)).toEqual([
      'condition',
      'tests',
      'medicines',
      'follow_up',
      'warning_signs',
    ]);
    expect(sections[0].items.map((entry) => entry.id)).toEqual(['c0', 'c1']);
    expect(sections[1].items).toEqual([]);
    expect(sections[1].meta.emptyText).toBe('The visit did not cover tests.');
    expect(sections[2].items.map((entry) => entry.id)).toEqual(['m1', 'm2']);
    expect(sections[3].meta.emptyText).toBe('The visit did not cover follow-up.');
    expect(sections[4].items.map((entry) => entry.id)).toEqual(['w1']);
    expect(sections.map((section) => section.meta.emptyText)).toEqual([
      'The visit did not cover the condition.',
      'The visit did not cover tests.',
      'No medicine was mentioned.',
      'The visit did not cover follow-up.',
      'The visit did not cover warning signs.',
    ]);
  });

  it('maps every flag to its exact settled label and note, including multiple flags', () => {
    const details = summaryFlagDetails([
      'unverified_medicine',
      'corrected_instruction',
      'result_not_in_visit',
      'similar_medicine_name',
      'unconfirmed_dose',
    ]);

    expect(details).toEqual([
      {
        flag: 'unconfirmed_dose',
        label: 'Dose unconfirmed',
        note: 'Check the medicine pack or ask the clinician.',
      },
      {
        flag: 'corrected_instruction',
        label: 'Corrected',
        note: 'The clinician corrected this instruction later.',
      },
      {
        flag: 'result_not_in_visit',
        label: 'Result not in this visit.',
        note: null,
      },
      {
        flag: 'similar_medicine_name',
        label: 'Similar medicine name',
        note: 'Check the medicine pack or ask the clinician which one to take.',
      },
      {
        flag: 'unverified_medicine',
        label: 'Unverified medicine',
        note: 'This medicine is not in the medicine reference. Check the pack or ask the clinician.',
      },
    ]);
  });

  it('shows brand plus generic only for a spoken brand and never duplicates a generic name', () => {
    const brand = item('brand', 'medicines', 0, {
      text: 'Norvasc',
      genericName: 'Amlodipine',
    });
    const generic = item('generic', 'medicines', 1, {
      text: 'Amlodipine 5 mg',
      genericName: 'Amlodipine',
    });
    const unverified = item('unverified', 'medicines', 2, {
      text: 'Herbal mix',
      genericName: null,
      flags: ['unverified_medicine'],
    });
    const condition = item('condition', 'condition', 0, {
      text: 'High blood pressure',
      genericName: 'Amlodipine',
    });

    expect(summaryItemDisplayText(brand)).toBe('Norvasc (generic: Amlodipine)');
    expect(summaryItemDisplayText(generic)).toBe('Amlodipine 5 mg');
    expect(summaryItemDisplayText(unverified)).toBe('Herbal mix');
    expect(summaryItemDisplayText(condition)).toBe('High blood pressure');
  });

  it('normalizes medicine names by case, spacing, and surrounding punctuation', () => {
    expect(normalizeMedicineName('  AmloDIPine  ')).toBe('amlodipine');
    expect(normalizeMedicineName('“Norvasc,”')).toBe('norvasc');
    expect(normalizeMedicineName('  Amlodipine   5mg  ')).toBe('amlodipine 5mg');
  });

  it('resolves each summary source quote to its transcript segment timestamp and speaker', () => {
    const segmentsById = new Map([[segment.id, segment]]);
    const resolved = resolveSummarySources(
      {
        sources: [
          source(),
          source({ id: 'source-missing', segmentId: 'seg-missing', quote: 'Missing segment quote.' }),
        ],
      },
      segmentsById,
    );

    expect(resolved).toEqual([
      {
        sourceId: 'source-1',
        segmentId: 'seg-1',
        quote: 'Take one tablet after breakfast.',
        segment,
      },
      {
        sourceId: 'source-missing',
        segmentId: 'seg-missing',
        quote: 'Missing segment quote.',
        segment: null,
      },
    ]);
  });
});

describe('Consultation Chat summary state machine (FEAT-004, C-017, C-028)', () => {
  it('derives extraction pending, failed, no-instructions, and visit-summary phases', () => {
    expect(phaseForSummary({ status: 'pending' }, [])).toBe('extraction_pending');
    expect(phaseForSummary({ status: 'failed' }, [])).toBe('extraction_failed');
    expect(phaseForSummary({ status: 'ready' }, [])).toBe('no_instructions');
    expect(phaseForSummary({ status: 'ready' }, [item('c1', 'condition', 0)])).toBe(
      'visit_summary',
    );
  });

  it('publishes no partial summary items for a pending or failed summary', () => {
    const pendingState = consultationChatReducer(initialConsultationChatState, {
      type: 'load/ready',
      consultation,
      recording,
      segments: [segment],
      summary: { ...summary, status: 'pending' },
      items: [item('c1', 'condition', 0)],
    });
    expect(pendingState.phase).toBe('extraction_pending');
    expect(pendingState.summaryItems).toEqual([]);

    const failedState = consultationChatReducer(initialConsultationChatState, {
      type: 'load/ready',
      consultation,
      recording,
      segments: [segment],
      summary: { ...summary, status: 'failed' },
      items: [item('c1', 'condition', 0)],
    });
    expect(failedState.phase).toBe('extraction_failed');
    expect(failedState.summaryItems).toEqual([]);
    expect(hasTranscriptTabs(failedState.phase)).toBe(true);
  });

  it('keeps the transcript and switches tabs without losing extraction state', () => {
    let state = consultationChatReducer(initialConsultationChatState, {
      type: 'load/extractionPending',
      consultation: { ...consultation, status: 'processing' },
      recording,
      segments: [segment],
    });
    expect(state.phase).toBe('extraction_pending');
    expect(state.segments).toEqual([segment]);

    state = consultationChatReducer(state, { type: 'tab/select', tab: 'transcript' });
    expect(consultationViewStateFor(state, true)).toBe('transcript');

    state = consultationChatReducer(state, {
      type: 'summary/ready',
      consultation,
      recording,
      summary,
      items: [item('c1', 'condition', 0)],
    });
    expect(state.phase).toBe('visit_summary');
    expect(state.activeTab).toBe('transcript');
    expect(consultationViewStateFor(state, true)).toBe('transcript');

    state = consultationChatReducer(state, { type: 'tab/select', tab: 'explanation' });
    expect(consultationViewStateFor(state, true)).toBe('visit_summary');
  });

  it('handles summary retry start, accepted pending, repeated failure, and failure messages', () => {
    let state: ConsultationChatState = consultationChatReducer(
      initialConsultationChatState,
      {
        type: 'load/extractionFailed',
        consultation: { ...consultation, status: 'failed' },
        recording,
        segments: [segment],
      },
    );

    state = consultationChatReducer(state, { type: 'summaryRetry/start' });
    expect(state.retryingSummary).toBe(true);
    expect(state.summaryRetryFailure).toBeNull();

    state = consultationChatReducer(state, { type: 'summaryRetry/failed', message: 'Try again.' });
    expect(state.retryingSummary).toBe(false);
    expect(state.summaryRetryFailure).toBe('Try again.');
    expect(state.phase).toBe('extraction_failed');

    state = consultationChatReducer(state, { type: 'summaryRetry/start' });
    state = consultationChatReducer(state, {
      type: 'summaryRetry/accepted',
      consultation: { ...consultation, status: 'processing' },
    });
    expect(state.phase).toBe('extraction_pending');
    expect(state.retryingSummary).toBe(false);
    expect(state.summary).toBeNull();
    expect(state.summaryItems).toEqual([]);
    expect(state.segments).toEqual([segment]);

    // A repeated failure after retry returns to extraction failed with no items shown.
    state = consultationChatReducer(state, {
      type: 'load/extractionFailed',
      consultation: { ...consultation, status: 'failed' },
      recording,
      segments: [segment],
    });
    expect(state.phase).toBe('extraction_failed');
    expect(state.summaryItems).toEqual([]);
  });

  it('hides content and reports offline whenever the connection is lost', () => {
    let state = consultationChatReducer(initialConsultationChatState, {
      type: 'load/ready',
      consultation,
      recording,
      segments: [segment],
      summary,
      items: [item('c1', 'condition', 0)],
    });
    expect(consultationViewStateFor(state, true)).toBe('visit_summary');

    state = consultationChatReducer(state, {
      type: 'connectivity/lost',
      failure: offlineChatFailure(),
    });
    expect(state.segments).toEqual([]);
    expect(state.summary).toBeNull();
    expect(state.summaryItems).toEqual([]);
    expect(consultationViewStateFor(state, false)).toBe('offline');
    expect(consultationViewStateFor(state, true)).toBe('offline');
  });
});
