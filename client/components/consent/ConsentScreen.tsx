'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react';
import { createApiClient, type MedClarityApi } from '@/lib/api/client';
import type { ClinicianConsentMethod } from '@/lib/api/types';
import { clearConsultationFlow, saveConsultationFlow, type ConsultationFlow } from '@/lib/session/consultationFlow';
import { getOrCreateSessionKey } from '@/lib/session/sessionKey';
import {
  CONSENT_APPROVE_LABEL,
  CONSENT_APPROVED_MESSAGE,
  CONSENT_BACK_LABEL,
  CONSENT_CHECKBOX_LABEL,
  CONSENT_DECLINE_LABEL,
  CONSENT_DECLINED_MESSAGE,
  CONSENT_METHOD_LEGEND,
  CONSENT_METHOD_SCREEN_LABEL,
  CONSENT_METHOD_SPOKEN_LABEL,
  CONSENT_RETURN_LABEL,
  CONSENT_RETRY_LABEL,
  CONSENT_SAVING_APPROVAL_MESSAGE,
  CONSENT_SAVING_DECLINE_MESSAGE,
  CONSENT_SAVING_PATIENT_MESSAGE,
  CONSENT_SPEECH_UNAVAILABLE_MESSAGE,
} from './consentCopy';
import { describeConsentFailure, offlineConsentFailure } from './consentFailure';
import {
  AlertCircleIcon,
  AlertTriangleIcon,
  CheckCircleIcon,
  WifiOffIcon,
} from './ConsentIcons';
import { ConsentLoadingSkeleton } from './ConsentLoadingSkeleton';
import {
  canClinicianAct,
  canPatientConfirm,
  consentReducer,
  initialConsentState,
  viewStateFor,
  type ClinicianDecision,
  type ConsentFailure,
  type PendingAction,
} from './consentState';
import { ConsentSummary } from './ConsentSummary';
import { useConsentSpeech } from './useConsentSpeech';
import { useOnlineStatus } from './useOnlineStatus';

/** Brief confirmation before the Approved state opens the Record screen (FEAT-001). */
export const APPROVED_REDIRECT_DELAY = 1200;
export const RECORD_ROUTE = '/consultations/new/record';

interface ActiveFlow {
  sessionKey: string;
  flow: ConsultationFlow;
}

export interface ConsentScreenProps {
  /** Injectable API client for deterministic component tests; defaults to the typed HTTP client. */
  api?: MedClarityApi;
  /** Injectable navigation target for tests; defaults to the Next App Router. */
  navigateToRecord?: (target: string) => void;
}

/**
 * Consent screen composition and orchestration (screen 02-consent, FEAT-001).
 *
 * Boots a new consultation through C-004 with the browser session key, stores the consultation
 * ID and signed access token for the flow, reads C-008, and drives C-009/C-010. Recording is
 * never started here; both approvals must be stored before the Approved state opens Record.
 */
export function ConsentScreen({ api: injectedApi, navigateToRecord }: ConsentScreenProps) {
  const router = useRouter();
  const api = useMemo(() => injectedApi ?? createApiClient(), [injectedApi]);
  const [state, dispatch] = useReducer(consentReducer, initialConsentState);
  const [method, setMethod] = useState<ClinicianConsentMethod>('screen');
  const [bootAttempt, setBootAttempt] = useState(0);

  const isOnline = useOnlineStatus();
  const speech = useConsentSpeech();

  const mountedRef = useRef(true);
  const flowRef = useRef<ActiveFlow | null>(null);
  const bootPromiseRef = useRef<Promise<void> | null>(null);
  const actionInFlightRef = useRef(false);
  const redirectTimerRef = useRef<number | null>(null);
  const navigateRef = useRef<(target: string) => void>(() => undefined);

  navigateRef.current = navigateToRecord ?? ((target: string) => router.push(target));

  const runBoot = useCallback(
    async (retryWithExistingFlow: boolean): Promise<void> => {
      dispatch({ type: 'boot/start' });
      try {
        const sessionKey = flowRef.current?.sessionKey ?? getOrCreateSessionKey();
        let flow = retryWithExistingFlow ? (flowRef.current?.flow ?? null) : null;
        if (!flow) {
          const started = await api.startConsultation(sessionKey);
          flow = {
            consultationId: started.consultation.id,
            accessToken: started.accessToken,
          };
          saveConsultationFlow(flow);
        }
        flowRef.current = { sessionKey, flow };
        const loaded = await api.getConsent(flow.consultationId, {
          auth: { accessToken: flow.accessToken, sessionKey },
        });
        if (!mountedRef.current) return;
        dispatch({ type: 'boot/loaded', consent: loaded.consent });
      } catch (error) {
        if (!mountedRef.current) return;
        dispatch({ type: 'boot/failed', failure: describeConsentFailure(error) });
      }
    },
    [api],
  );

  useEffect(() => {
    mountedRef.current = true;
    if (!bootPromiseRef.current) {
      bootPromiseRef.current = runBoot(false).finally(() => {
        bootPromiseRef.current = null;
      });
    }
    return () => {
      mountedRef.current = false;
      if (redirectTimerRef.current !== null) {
        window.clearTimeout(redirectTimerRef.current);
        redirectTimerRef.current = null;
      }
    };
  }, [runBoot]);

  useEffect(() => {
    if (state.phase !== 'approved' || state.failure) return;
    const timer = window.setTimeout(() => {
      navigateRef.current(RECORD_ROUTE);
    }, APPROVED_REDIRECT_DELAY);
    redirectTimerRef.current = timer;
    return () => {
      window.clearTimeout(timer);
      if (redirectTimerRef.current === timer) redirectTimerRef.current = null;
    };
  }, [state.phase, state.failure]);

  const submitAction = useCallback(
    async (action: PendingAction): Promise<void> => {
      const active = flowRef.current;
      if (!active) {
        if (mountedRef.current) {
          dispatch({
            type: 'request/failed',
            failure: describeConsentFailure(new Error('Consultation flow is not ready.')),
          });
        }
        return;
      }
      if (typeof navigator !== 'undefined' && navigator.onLine === false) {
        if (mountedRef.current) {
          dispatch({ type: 'request/failed', failure: offlineConsentFailure() });
        }
        return;
      }
      actionInFlightRef.current = true;
      try {
        const auth = {
          accessToken: active.flow.accessToken,
          sessionKey: active.sessionKey,
        };
        const record =
          action.kind === 'patient'
            ? await api.capturePatientConsent(active.flow.consultationId, auth)
            : await api.captureClinicianConsent(active.flow.consultationId, auth, {
                approved: action.decision === 'approve',
                method: action.method,
              });
        if (!mountedRef.current) return;
        dispatch({ type: 'request/succeeded', consent: record });
      } catch (error) {
        if (!mountedRef.current) return;
        dispatch({ type: 'request/failed', failure: describeConsentFailure(error) });
      } finally {
        actionInFlightRef.current = false;
      }
    },
    [api],
  );

  const refreshConsent = useCallback(async (): Promise<void> => {
    const active = flowRef.current;
    if (!active) return;
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      if (mountedRef.current) {
        dispatch({ type: 'request/failed', failure: offlineConsentFailure() });
      }
      return;
    }
    try {
      const loaded = await api.getConsent(active.flow.consultationId, {
        auth: { accessToken: active.flow.accessToken, sessionKey: active.sessionKey },
      });
      if (!mountedRef.current) return;
      dispatch({ type: 'request/succeeded', consent: loaded.consent });
    } catch (error) {
      if (!mountedRef.current) return;
      dispatch({ type: 'request/failed', failure: describeConsentFailure(error) });
    }
  }, [api]);

  const retryBoot = useCallback(
    (retryWithExistingFlow: boolean): void => {
      if (bootPromiseRef.current) return;
      setBootAttempt((attempt) => attempt + 1);
      bootPromiseRef.current = runBoot(retryWithExistingFlow).finally(() => {
        bootPromiseRef.current = null;
      });
    },
    [runBoot],
  );

  const handlePatientConfirm = (checked: boolean): void => {
    if (!checked) return;
    if (actionInFlightRef.current || !canPatientConfirm(state)) return;
    dispatch({ type: 'patient/start' });
    void submitAction({ kind: 'patient' });
  };

  const handleClinicianDecision = (decision: ClinicianDecision): void => {
    if (actionInFlightRef.current || !canClinicianAct(state)) return;
    dispatch({ type: 'clinician/start', decision, method });
    void submitAction({ kind: 'clinician', decision, method });
  };

  const handleRetry = (): void => {
    if (state.failure?.scope === 'boot') {
      retryBoot(true);
      return;
    }
    if (state.failedAction) {
      if (actionInFlightRef.current) return;
      const action = state.failedAction;
      dispatch({ type: 'retry/start' });
      void submitAction(action);
      return;
    }
    if (!flowRef.current) {
      retryBoot(false);
      return;
    }
    void refreshConsent();
  };

  const leaveToWelcome = (): void => {
    clearConsultationFlow();
  };

  const phase = state.phase;
  const showSkeleton = phase === 'loading' && state.failure === null;
  const proactiveOffline = !isOnline && !state.failure && phase !== 'loading';
  const effectiveFailure: (ConsentFailure & { scope: 'boot' | 'action' }) | null =
    state.failure ?? (proactiveOffline ? { ...offlineConsentFailure(), scope: 'action' } : null);
  const viewState = state.failure
    ? viewStateFor(state)
    : proactiveOffline
      ? 'offline'
      : phase;

  const patientConsented = Boolean(state.consent?.patientConsented);
  const isOffline = !isOnline || Boolean(state.failure?.offline);
  const mutationLocked = state.submitting !== null || state.failure !== null || isOffline;
  const checkboxChecked = patientConsented || state.submitting?.kind === 'patient';
  const checkboxDisabled =
    mutationLocked ||
    patientConsented ||
    (phase !== 'empty' && phase !== 'awaiting_patient');
  const clinicianEnabled = canClinicianAct(state) && isOnline;
  const methodDisabled = !canClinicianAct(state) || !isOnline;
  const showConfirmation = phase !== 'approved' && phase !== 'declined';

  const speechNotice =
    speech.notice ??
    (speech.isSupported === false ? CONSENT_SPEECH_UNAVAILABLE_MESSAGE : null);

  const primaryButtonClass =
    'inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md bg-primary-700 p-space-4 font-body text-label text-primary-100 transition-colors hover:bg-primary-900 disabled:cursor-not-allowed disabled:bg-surface-secondary disabled:text-text-secondary';
  const secondaryButtonClass =
    'inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md border-1 border-neutral-500 bg-surface p-space-4 font-body text-label text-text-primary transition-colors hover:bg-surface-secondary disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary';
  const tertiaryLinkClass =
    'inline-flex min-h-touch-target w-full items-center justify-center gap-space-2 rounded-md p-space-3 font-body text-label text-primary-700 transition-colors hover:bg-primary-100';
  const bannerActionClass =
    'inline-flex min-h-touch-target items-center justify-center rounded-md border-1 border-neutral-500 bg-surface p-space-3 font-body text-label text-text-primary transition-colors hover:bg-primary-100';

  const submittingClinician =
    state.submitting?.kind === 'clinician' ? state.submitting : null;
  const savingLabel =
    submittingClinician === null
      ? null
      : submittingClinician.decision === 'approve'
        ? CONSENT_SAVING_APPROVAL_MESSAGE
        : CONSENT_SAVING_DECLINE_MESSAGE;

  return (
    <main
      id="main-content"
      data-consent-state={viewState}
      data-boot-attempt={bootAttempt}
      aria-busy={showSkeleton}
      className="mx-auto flex w-full max-w-tablet flex-1 flex-col gap-space-5 px-screen-margin py-space-6"
    >
      {showSkeleton ? (
        <ConsentLoadingSkeleton />
      ) : (
        <>
          <ConsentSummary
            isSpeaking={speech.isSpeaking}
            onToggleSpeech={speech.toggle}
            speechNotice={speechNotice}
          />

          {phase === 'approved' && (
            <div
              role="status"
              aria-live="polite"
              className="flex items-start gap-space-3 rounded-lg border-1 border-primary-500 bg-primary-100 p-space-4 text-primary-900"
            >
              <CheckCircleIcon className="mt-space-1 size-icon shrink-0 text-primary-700" />
              <p className="font-body text-body-md">{CONSENT_APPROVED_MESSAGE}</p>
            </div>
          )}

          {phase === 'declined' && (
            <div
              role="alert"
              className="flex flex-col gap-space-3 rounded-lg border-1 border-warning-500 bg-warning-100 p-space-4 text-warning-900"
            >
              <div className="flex items-start gap-space-3">
                <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
                <p className="font-body text-body-md">{CONSENT_DECLINED_MESSAGE}</p>
              </div>
              <Link href="/" onClick={leaveToWelcome} className={bannerActionClass}>
                {CONSENT_RETURN_LABEL}
              </Link>
            </div>
          )}

          {phase !== 'approved' && phase !== 'declined' && effectiveFailure && (
            <div
              role="alert"
              data-failure-kind={effectiveFailure.offline ? 'offline' : 'error'}
              className={
                effectiveFailure.offline
                  ? 'flex flex-col gap-space-3 rounded-lg border-1 border-warning-500 bg-warning-100 p-space-4 text-warning-900'
                  : 'flex flex-col gap-space-3 rounded-lg border-1 border-error-500 bg-error-100 p-space-4 text-error-900'
              }
            >
              <div className="flex items-start gap-space-3">
                {effectiveFailure.offline ? (
                  <WifiOffIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
                ) : (
                  <AlertCircleIcon className="mt-space-1 size-icon shrink-0 text-error-700" />
                )}
                <p className="font-body text-body-md">{effectiveFailure.message}</p>
              </div>
              <div>
                <button
                  type="button"
                  onClick={handleRetry}
                  className={bannerActionClass}
                >
                  {CONSENT_RETRY_LABEL}
                </button>
              </div>
            </div>
          )}

          {showConfirmation && (
            <section aria-label="Consent confirmation" className="flex flex-col gap-space-4">
              <label className="flex min-h-control cursor-pointer items-center gap-space-3 rounded-lg border-1 border-neutral-300 bg-surface p-space-4 hover:border-primary-500">
                <input
                  type="checkbox"
                  checked={checkboxChecked}
                  disabled={checkboxDisabled}
                  onChange={(event) => handlePatientConfirm(event.target.checked)}
                  className="size-icon shrink-0 rounded-sm border-1 border-neutral-500 accent-primary-700"
                />
                <span className="font-body text-body-md text-text-primary">
                  {CONSENT_CHECKBOX_LABEL}
                </span>
              </label>

              {state.submitting?.kind === 'patient' && (
                <p role="status" aria-live="polite" className="font-body text-caption text-text-secondary">
                  {CONSENT_SAVING_PATIENT_MESSAGE}
                </p>
              )}

              <fieldset disabled={methodDisabled} className="flex flex-col gap-space-2">
                <legend className="font-body text-label text-text-secondary">
                  {CONSENT_METHOD_LEGEND}
                </legend>
                <div className="grid grid-cols-1 gap-space-2 tablet:grid-cols-2">
                  <label className="flex min-h-touch-target cursor-pointer items-center gap-space-2 rounded-md border-1 border-neutral-300 bg-surface p-space-3 font-body text-body-md text-text-primary hover:border-primary-500">
                    <input
                      type="radio"
                      name="clinician-method"
                      value="screen"
                      checked={method === 'screen'}
                      disabled={methodDisabled}
                      onChange={() => setMethod('screen')}
                      className="size-icon shrink-0 accent-primary-700"
                    />
                    <span>{CONSENT_METHOD_SCREEN_LABEL}</span>
                  </label>
                  <label className="flex min-h-touch-target cursor-pointer items-center gap-space-2 rounded-md border-1 border-neutral-300 bg-surface p-space-3 font-body text-body-md text-text-primary hover:border-primary-500">
                    <input
                      type="radio"
                      name="clinician-method"
                      value="spoken"
                      checked={method === 'spoken'}
                      disabled={methodDisabled}
                      onChange={() => setMethod('spoken')}
                      className="size-icon shrink-0 accent-primary-700"
                    />
                    <span>{CONSENT_METHOD_SPOKEN_LABEL}</span>
                  </label>
                </div>
              </fieldset>

              <div className="flex flex-col gap-space-3">
                <button
                  type="button"
                  onClick={() => handleClinicianDecision('approve')}
                  disabled={!clinicianEnabled}
                  aria-busy={submittingClinician?.decision === 'approve'}
                  className={primaryButtonClass}
                >
                  {submittingClinician?.decision === 'approve' && savingLabel
                    ? savingLabel
                    : CONSENT_APPROVE_LABEL}
                </button>

                <button
                  type="button"
                  onClick={() => handleClinicianDecision('decline')}
                  disabled={!clinicianEnabled}
                  aria-busy={submittingClinician?.decision === 'decline'}
                  className={secondaryButtonClass}
                >
                  {submittingClinician?.decision === 'decline' && savingLabel
                    ? savingLabel
                    : CONSENT_DECLINE_LABEL}
                </button>

                <Link href="/" onClick={leaveToWelcome} className={tertiaryLinkClass}>
                  {CONSENT_BACK_LABEL}
                </Link>
              </div>
            </section>
          )}
        </>
      )}
    </main>
  );
}
