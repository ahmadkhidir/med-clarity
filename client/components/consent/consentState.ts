import type { ClinicianConsentMethod, ConsentRecord } from '@/lib/api/types';

/**
 * Pure consent-screen state machine for FEAT-001 and screen 02-consent.
 *
 * Guards encode the dual-consent rule: patient confirmation creates the ConsentRecord first,
 * clinician approve/decline stays disabled until `patientConsented` is true, and a decline or
 * revocation blocks recording. Anchors: FEAT-001, C-008, C-009, C-010, NFR-021.
 */

export type ConsentPhase =
  | 'loading'
  | 'empty'
  | 'awaiting_patient'
  | 'awaiting_clinician'
  | 'approved'
  | 'declined';

export type ClinicianDecision = 'approve' | 'decline';

export interface ConsentFailure {
  offline: boolean;
  message: string;
  code: string | null;
}

export type PendingAction =
  | { kind: 'patient' }
  | { kind: 'clinician'; decision: ClinicianDecision; method: ClinicianConsentMethod };

export interface ConsentState {
  phase: ConsentPhase;
  consent: ConsentRecord | null;
  submitting: PendingAction | null;
  failure: (ConsentFailure & { scope: 'boot' | 'action' }) | null;
  failedAction: PendingAction | null;
  failedBoot: boolean;
}

export type ConsentAction =
  | { type: 'boot/start' }
  | { type: 'boot/loaded'; consent: ConsentRecord | null }
  | { type: 'boot/failed'; failure: ConsentFailure }
  | { type: 'patient/start' }
  | { type: 'clinician/start'; decision: ClinicianDecision; method: ClinicianConsentMethod }
  | { type: 'request/succeeded'; consent: ConsentRecord | null }
  | { type: 'request/failed'; failure: ConsentFailure }
  | { type: 'retry/start' };

export const initialConsentState: ConsentState = {
  phase: 'loading',
  consent: null,
  submitting: null,
  failure: null,
  failedAction: null,
  failedBoot: false,
};

export function isClinicianConsentMethod(value: unknown): value is ClinicianConsentMethod {
  return value === 'screen' || value === 'spoken';
}

/** Classifies a contract ConsentRecord into the declared consent screen states. */
export function phaseForConsent(consent: ConsentRecord | null): ConsentPhase {
  if (!consent) return 'empty';
  if (consent.declinedAt !== null || consent.revokedAt !== null) return 'declined';
  if (consent.patientConsented && consent.clinicianConsented) return 'approved';
  if (consent.patientConsented) return 'awaiting_clinician';
  return 'awaiting_patient';
}

export function canPatientConfirm(state: ConsentState): boolean {
  if (state.submitting || state.failure) return false;
  if (state.phase !== 'empty' && state.phase !== 'awaiting_patient') return false;
  return !state.consent?.patientConsented;
}

export function canClinicianAct(state: ConsentState): boolean {
  if (state.submitting || state.failure) return false;
  if (state.phase !== 'awaiting_clinician') return false;
  return Boolean(
    state.consent?.patientConsented &&
      !state.consent.clinicianConsented &&
      state.consent.declinedAt === null &&
      state.consent.revokedAt === null,
  );
}

/** Recording is available only after both parties approved and no blocking failure exists. */
export function isRecordingAllowed(state: ConsentState): boolean {
  return (
    state.phase === 'approved' &&
    state.failure === null &&
    Boolean(state.consent?.patientConsented && state.consent.clinicianConsented)
  );
}

/**
 * The screen-level declared state used for composition and rendering.
 * Action failures render the Error or Offline treatment over the current consent phase.
 */
export function viewStateFor(state: ConsentState): string {
  if (state.failure) return state.failure.offline ? 'offline' : 'error';
  return state.phase;
}

export function consentReducer(state: ConsentState, action: ConsentAction): ConsentState {
  switch (action.type) {
    case 'boot/start':
      return {
        ...initialConsentState,
        phase: 'loading',
      };
    case 'boot/loaded':
      return {
        ...state,
        phase: phaseForConsent(action.consent),
        consent: action.consent,
        submitting: null,
        failure: null,
        failedAction: null,
        failedBoot: false,
      };
    case 'boot/failed':
      return {
        ...state,
        submitting: null,
        failure: { ...action.failure, scope: 'boot' },
        failedBoot: true,
      };
    case 'patient/start': {
      if (!canPatientConfirm(state)) return state;
      return {
        ...state,
        submitting: { kind: 'patient' },
        failure: null,
        failedAction: null,
      };
    }
    case 'clinician/start': {
      if (!canClinicianAct(state)) return state;
      if (!isClinicianConsentMethod(action.method)) return state;
      return {
        ...state,
        submitting: {
          kind: 'clinician',
          decision: action.decision,
          method: action.method,
        },
        failure: null,
        failedAction: null,
      };
    }
    case 'request/succeeded':
      return {
        ...state,
        phase: phaseForConsent(action.consent),
        consent: action.consent,
        submitting: null,
        failure: null,
        failedAction: null,
      };
    case 'request/failed': {
      const failedAction = state.submitting ?? state.failedAction;
      return {
        ...state,
        submitting: null,
        failure: { ...action.failure, scope: 'action' },
        failedAction,
      };
    }
    case 'retry/start': {
      if (state.failedBoot) {
        return { ...initialConsentState, phase: 'loading' };
      }
      if (!state.failedAction) return state;
      return {
        ...state,
        submitting: state.failedAction,
        failure: null,
        failedAction: null,
      };
    }
    default:
      return state;
  }
}
