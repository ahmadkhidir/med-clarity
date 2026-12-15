import { describe, expect, it } from 'vitest';
import type { ConsentRecord } from '@/lib/api/types';
import {
  canClinicianAct,
  canPatientConfirm,
  consentReducer,
  initialConsentState,
  isRecordingAllowed,
  phaseForConsent,
  viewStateFor,
  type ConsentState,
} from './consentState';

const baseRecord: ConsentRecord = {
  id: 'consent-1',
  consultationId: 'consult-1',
  patientConsented: true,
  clinicianConsented: false,
  patientConsentedAt: '2026-12-15T10:00:00Z',
  clinicianConsentedAt: null,
  consentMethod: 'screen',
  declinedAt: null,
  revokedAt: null,
  createdAt: '2026-12-15T10:00:00Z',
};

const awaitingClinicianRecord = baseRecord;
const awaitingPatientRecord: ConsentRecord = {
  ...baseRecord,
  patientConsented: false,
  patientConsentedAt: null,
};
const approvedRecord: ConsentRecord = {
  ...baseRecord,
  clinicianConsented: true,
  clinicianConsentedAt: '2026-12-15T10:01:00Z',
};
const declinedRecord: ConsentRecord = {
  ...baseRecord,
  clinicianConsented: false,
  declinedAt: '2026-12-15T10:01:00Z',
};

function loaded(consent: ConsentRecord | null): ConsentState {
  return consentReducer(initialConsentState, { type: 'boot/loaded', consent });
}

describe('consent state machine (FEAT-001, screen 02-consent)', () => {
  it('classifies loaded ConsentRecords into declared screen states', () => {
    expect(phaseForConsent(null)).toBe('empty');
    expect(phaseForConsent(awaitingPatientRecord)).toBe('awaiting_patient');
    expect(phaseForConsent(awaitingClinicianRecord)).toBe('awaiting_clinician');
    expect(phaseForConsent(approvedRecord)).toBe('approved');
    expect(phaseForConsent(declinedRecord)).toBe('declined');
    expect(phaseForConsent({ ...approvedRecord, revokedAt: '2026-12-15T10:02:00Z' })).toBe(
      'declined',
    );
  });

  it('keeps clinician controls locked until the patient confirms consent', () => {
    const empty = loaded(null);
    expect(canPatientConfirm(empty)).toBe(true);
    expect(canClinicianAct(empty)).toBe(false);

    const ignoredStart = consentReducer(empty, {
      type: 'clinician/start',
      decision: 'approve',
      method: 'screen',
    });
    expect(ignoredStart).toBe(empty);

    const awaiting = loaded(awaitingClinicianRecord);
    expect(canPatientConfirm(awaiting)).toBe(false);
    expect(canClinicianAct(awaiting)).toBe(true);
  });

  it('transitions Empty -> Awaiting clinician -> Approved and allows recording only after both approvals', () => {
    let state = loaded(null);
    expect(isRecordingAllowed(state)).toBe(false);

    state = consentReducer(state, { type: 'patient/start' });
    expect(state.submitting).toEqual({ kind: 'patient' });
    expect(canClinicianAct(state)).toBe(false);

    state = consentReducer(state, { type: 'request/succeeded', consent: awaitingClinicianRecord });
    expect(state.phase).toBe('awaiting_clinician');
    expect(state.submitting).toBeNull();
    expect(isRecordingAllowed(state)).toBe(false);

    state = consentReducer(state, {
      type: 'clinician/start',
      decision: 'approve',
      method: 'spoken',
    });
    expect(state.submitting).toEqual({
      kind: 'clinician',
      decision: 'approve',
      method: 'spoken',
    });

    state = consentReducer(state, { type: 'request/succeeded', consent: approvedRecord });
    expect(state.phase).toBe('approved');
    expect(isRecordingAllowed(state)).toBe(true);
  });

  it('rejects invalid clinician methods and decisions after decline or approval', () => {
    const awaiting = loaded(awaitingClinicianRecord);
    const invalid = consentReducer(awaiting, {
      type: 'clinician/start',
      decision: 'approve',
      method: 'carrier-pigeon' as unknown as 'screen',
    });
    expect(invalid).toBe(awaiting);

    const approved = loaded(approvedRecord);
    const lateDecline = consentReducer(approved, {
      type: 'clinician/start',
      decision: 'decline',
      method: 'screen',
    });
    expect(lateDecline).toBe(approved);
    expect(canClinicianAct(approved)).toBe(false);

    const declined = loaded(declinedRecord);
    expect(isRecordingAllowed(declined)).toBe(false);
    expect(
      consentReducer(declined, {
        type: 'clinician/start',
        decision: 'approve',
        method: 'screen',
      }),
    ).toBe(declined);
  });

  it('records action errors and offline failures with their retry action, then retries it', () => {
    let state = consentReducer(loaded(null), { type: 'patient/start' });
    state = consentReducer(state, {
      type: 'request/failed',
      failure: { offline: false, message: 'save failed', code: 'internal_error' },
    });
    expect(state.phase).toBe('empty');
    expect(state.failedAction).toEqual({ kind: 'patient' });
    expect(viewStateFor(state)).toBe('error');
    expect(canPatientConfirm(state)).toBe(false);

    state = consentReducer(state, { type: 'retry/start' });
    expect(state.submitting).toEqual({ kind: 'patient' });
    expect(state.failure).toBeNull();

    state = consentReducer(state, {
      type: 'request/failed',
      failure: { offline: true, message: 'offline', code: null },
    });
    expect(viewStateFor(state)).toBe('offline');
    expect(state.failedAction).toEqual({ kind: 'patient' });
  });

  it('keeps the failed clinician decision and method for retry across offline', () => {
    let state = consentReducer(loaded(awaitingClinicianRecord), {
      type: 'clinician/start',
      decision: 'decline',
      method: 'spoken',
    });
    state = consentReducer(state, {
      type: 'request/failed',
      failure: { offline: true, message: 'offline', code: null },
    });
    expect(state.phase).toBe('awaiting_clinician');
    expect(state.failedAction).toEqual({
      kind: 'clinician',
      decision: 'decline',
      method: 'spoken',
    });
    const retried = consentReducer(state, { type: 'retry/start' });
    expect(retried.submitting).toEqual({
      kind: 'clinician',
      decision: 'decline',
      method: 'spoken',
    });
    expect(viewStateFor(retried)).toBe('awaiting_clinician');
  });

  it('shows boot failures as error or offline and retries back to loading', () => {
    const offline = consentReducer(initialConsentState, {
      type: 'boot/failed',
      failure: { offline: true, message: 'offline', code: null },
    });
    expect(offline.failedBoot).toBe(true);
    expect(viewStateFor(offline)).toBe('offline');

    const retried = consentReducer(offline, { type: 'retry/start' });
    expect(retried.phase).toBe('loading');
    expect(retried.failure).toBeNull();
    expect(retried.failedBoot).toBe(false);
  });
});
