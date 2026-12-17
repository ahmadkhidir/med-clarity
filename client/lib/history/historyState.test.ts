import { describe, expect, it } from 'vitest';
import type { ConsultationListItem } from '@/lib/api/types';
import {
  formatFollowUpDate,
  historyReducer,
  initialHistoryState,
  toHistoryRow,
} from './historyState';

/**
 * History row wording and list transitions (screen 05-history, FEAT-011, C-005): each row
 * shows the date, the medicines mentioned, and the follow-up date or its absence, with a
 * status label only while a consultation is not ready.
 */

function item(overrides: Partial<ConsultationListItem> = {}): ConsultationListItem {
  return {
    id: 'consult-1',
    status: 'ready',
    createdAt: '2026-12-14T10:00:00Z',
    followUpDate: '2026-12-28',
    retentionExpiresAt: '2026-12-28T10:00:00Z',
    medicines: ['Amlodipine 5 mg', 'Metformin 500 mg'],
    ...overrides,
  };
}

describe('History row wording (FEAT-011, C-005)', () => {
  it('shows the date, medicines mentioned, and follow-up date for a ready consultation', () => {
    const row = toHistoryRow(item());
    expect(row.dateLabel).toBe('14 Dec 2026');
    expect(row.medicinesLabel).toBe('Medicines: Amlodipine 5 mg, Metformin 500 mg');
    expect(row.followUpLabel).toBe('Follow-up: 28 Dec 2026');
    expect(row.hasFollowUp).toBe(true);
    expect(row.statusLabel).toBeNull();
    expect(row.openHref).toBe('/consultations/consult-1?from=history');
  });

  it('uses the singular medicine label for one medicine', () => {
    expect(toHistoryRow(item({ medicines: ['Amoxicillin 500 mg'] })).medicinesLabel).toBe(
      'Medicine: Amoxicillin 500 mg',
    );
  });

  it('says no medicine was mentioned when the summary names none', () => {
    const row = toHistoryRow(item({ medicines: [] }));
    expect(row.medicinesLabel).toBe('No medicine was mentioned.');
    expect(row.hasMedicines).toBe(false);
  });

  it('shows the absence of a follow-up date instead of a blank line', () => {
    const row = toHistoryRow(item({ followUpDate: null }));
    expect(row.followUpLabel).toBe('No follow-up date');
    expect(row.hasFollowUp).toBe(false);
  });

  it('labels in-flight consultations so a processing row reads as processing', () => {
    expect(toHistoryRow(item({ status: 'processing', medicines: [] })).statusLabel).toBe(
      'Processing',
    );
    expect(toHistoryRow(item({ status: 'recording' })).statusLabel).toBe('Recording');
    expect(toHistoryRow(item({ status: 'consent_pending' })).statusLabel).toBe(
      'Not recorded yet',
    );
    expect(toHistoryRow(item({ status: 'failed' })).statusLabel).toBe("Couldn't be processed");
  });

  it('formats the follow-up calendar day without a timezone shift', () => {
    expect(formatFollowUpDate('2027-01-01')).toBe('1 Jan 2027');
    expect(formatFollowUpDate('2026-12-28')).toBe('28 Dec 2026');
  });

  it('keeps the raw timestamp when the creation date cannot be parsed', () => {
    expect(toHistoryRow(item({ createdAt: 'not-a-date' })).dateLabel).toBe('not-a-date');
  });
});

describe('History list transitions (FEAT-011)', () => {
  it('orders rows newest first on load', () => {
    const state = historyReducer(initialHistoryState, {
      type: 'load/succeeded',
      consultations: [
        item({ id: 'consult-old', createdAt: '2026-12-02T10:00:00Z' }),
        item({ id: 'consult-new', createdAt: '2026-12-14T10:00:00Z' }),
      ],
    });
    expect(state.consultations.map((entry) => entry.id)).toEqual(['consult-new', 'consult-old']);
    expect(state.phase).toBe('ready');
  });

  it('removes the row and shows the deleted notice only after deletion succeeds', () => {
    const loaded = historyReducer(initialHistoryState, {
      type: 'load/succeeded',
      consultations: [item()],
    });
    const opened = historyReducer(loaded, { type: 'delete/open', consultationId: 'consult-1' });
    const done = historyReducer(opened, {
      type: 'delete/succeeded',
      consultationId: 'consult-1',
    });
    expect(done.consultations).toEqual([]);
    expect(done.deletedNotice).toBe(true);
    expect(done.deleteTargetId).toBeNull();
  });

  it('keeps the row and the dialog open when deletion fails', () => {
    const loaded = historyReducer(initialHistoryState, {
      type: 'load/succeeded',
      consultations: [item()],
    });
    const opened = historyReducer(loaded, { type: 'delete/open', consultationId: 'consult-1' });
    const started = historyReducer(opened, { type: 'delete/start' });
    const failed = historyReducer(started, { type: 'delete/failed', message: 'Nope' });
    expect(failed.consultations).toHaveLength(1);
    expect(failed.deleteTargetId).toBe('consult-1');
    expect(failed.deleteFailure).toBe('Nope');
    expect(failed.deleting).toBe(false);
    expect(failed.deletedNotice).toBe(false);
  });

  it('does not cancel an in-flight deletion', () => {
    const busy: ReturnType<typeof historyReducer> = {
      ...initialHistoryState,
      phase: 'ready',
      deleteTargetId: 'consult-1',
      deleting: true,
    };
    expect(historyReducer(busy, { type: 'delete/cancelled' })).toBe(busy);
  });

  it('clears the deleted notice and pending deletion on a fresh load', () => {
    const stale: ReturnType<typeof historyReducer> = {
      ...initialHistoryState,
      phase: 'ready',
      deletedNotice: true,
      deleteTargetId: 'consult-1',
      deleteFailure: 'Nope',
    };
    const reloading = historyReducer(stale, { type: 'load/start' });
    expect(reloading.deletedNotice).toBe(false);
    expect(reloading.deleteTargetId).toBeNull();
    expect(reloading.deleteFailure).toBeNull();
  });
});