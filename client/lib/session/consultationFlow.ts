/**
 * Consultation flow state for the current tab (C-004, NFR-021).
 *
 * Stores the consultation ID and the transport-only signed access token returned once by
 * C-004 so the consent and subsequent screen requests can present the bearer credential.
 * sessionStorage keeps the token scoped to this tab and clears it when the tab closes,
 * preventing cross-session access on a shared device.
 */

export const CONSULTATION_FLOW_STORAGE_KEY = 'medclarity.consultationFlow';

export interface ConsultationFlow {
  consultationId: string;
  accessToken: string;
}

export type ConsultationFlowStorage = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;

function isConsultationFlow(value: unknown): value is ConsultationFlow {
  if (typeof value !== 'object' || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.consultationId === 'string' &&
    candidate.consultationId.length > 0 &&
    typeof candidate.accessToken === 'string' &&
    candidate.accessToken.length > 0
  );
}

function defaultStorage(): ConsultationFlowStorage | null {
  try {
    return globalThis.sessionStorage ?? null;
  } catch {
    return null;
  }
}

export function saveConsultationFlow(
  flow: ConsultationFlow,
  storage: ConsultationFlowStorage | null = defaultStorage(),
): void {
  if (!isConsultationFlow(flow)) {
    throw new Error('Cannot store an incomplete consultation flow.');
  }
  if (!storage) return;
  try {
    storage.setItem(CONSULTATION_FLOW_STORAGE_KEY, JSON.stringify(flow));
  } catch {
    // A full or blocked sessionStorage must not break the consent flow.
  }
}

export function loadConsultationFlow(
  storage: ConsultationFlowStorage | null = defaultStorage(),
): ConsultationFlow | null {
  if (!storage) return null;
  try {
    const raw = storage.getItem(CONSULTATION_FLOW_STORAGE_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    return isConsultationFlow(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function clearConsultationFlow(
  storage: ConsultationFlowStorage | null = defaultStorage(),
): void {
  if (!storage) return;
  try {
    storage.removeItem(CONSULTATION_FLOW_STORAGE_KEY);
  } catch {
    // Clearing is best effort; the tab close still removes sessionStorage.
  }
}
