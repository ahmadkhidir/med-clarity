import type { AnchorHTMLAttributes, ReactNode } from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, type MedClarityApi } from '@/lib/api/client';
import type {
  CaptureClinicianConsentInput,
  ConsentRecord,
  ConsultationAuth,
} from '@/lib/api/types';
import { loadConsultationFlow } from '@/lib/session/consultationFlow';
import { SESSION_KEY_STORAGE_KEY } from '@/lib/session/sessionKey';
import {
  CONSENT_APPROVED_MESSAGE,
  CONSENT_BACK_LABEL,
  CONSENT_CHECKBOX_LABEL,
  CONSENT_DECLINE_LABEL,
  CONSENT_DECLINED_MESSAGE,
  CONSENT_ERROR_MESSAGE,
  CONSENT_METHOD_SPOKEN_LABEL,
  CONSENT_OFFLINE_MESSAGE,
  CONSENT_RETURN_LABEL,
  CONSENT_RETRY_LABEL,
} from './consentCopy';
import { ConsentScreen, RECORD_ROUTE } from './ConsentScreen';

const { routerPush } = vi.hoisted(() => ({ routerPush: vi.fn() }));

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: routerPush }),
}));

vi.mock('next/link', () => ({
  default: ({
    href,
    children,
    ...rest
  }: { href: string; children: ReactNode } & AnchorHTMLAttributes<HTMLAnchorElement>) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

const consultation = {
  id: 'consult-1',
  status: 'consent_pending' as const,
  createdAt: '2026-12-15T10:00:00Z',
  updatedAt: '2026-12-15T10:00:00Z',
  followUpDate: null,
  retentionExpiresAt: '2026-12-29T10:00:00Z',
};

const awaitingPatientRecord: ConsentRecord = {
  id: 'consent-1',
  consultationId: 'consult-1',
  patientConsented: false,
  clinicianConsented: false,
  patientConsentedAt: null,
  clinicianConsentedAt: null,
  consentMethod: 'screen',
  declinedAt: null,
  revokedAt: null,
  createdAt: '2026-12-15T10:00:00Z',
};

const awaitingClinicianRecord: ConsentRecord = {
  ...awaitingPatientRecord,
  patientConsented: true,
  patientConsentedAt: '2026-12-15T10:00:00Z',
};

const approvedRecord: ConsentRecord = {
  ...awaitingClinicianRecord,
  clinicianConsented: true,
  clinicianConsentedAt: '2026-12-15T10:01:00Z',
};

const declinedRecord: ConsentRecord = {
  ...awaitingClinicianRecord,
  clinicianConsented: false,
  declinedAt: '2026-12-15T10:01:00Z',
};

interface MockApi {
  api: MedClarityApi;
  startConsultation: ReturnType<typeof vi.fn>;
  getConsultation: ReturnType<typeof vi.fn>;
  deleteConsultation: ReturnType<typeof vi.fn>;
  getConsent: ReturnType<typeof vi.fn>;
  capturePatientConsent: ReturnType<typeof vi.fn>;
  captureClinicianConsent: ReturnType<typeof vi.fn>;
  revokeConsent: ReturnType<typeof vi.fn>;
  getTranscript: ReturnType<typeof vi.fn>;
  retryTranscription: ReturnType<typeof vi.fn>;
  getExplanation: ReturnType<typeof vi.fn>;
  retryExplanation: ReturnType<typeof vi.fn>;
  translateExplanation: ReturnType<typeof vi.fn>;
  getExplanationAudio: ReturnType<typeof vi.fn>;
  getConversation: ReturnType<typeof vi.fn>;
  askFollowUp: ReturnType<typeof vi.fn>;
  listMedicineChecks: ReturnType<typeof vi.fn>;
  checkPrescriptionPhoto: ReturnType<typeof vi.fn>;
  createManualMedicineCheck: ReturnType<typeof vi.fn>;
  confirmMedicineCheck: ReturnType<typeof vi.fn>;
}

function createMockApi(): MockApi {
  const startConsultation = vi.fn();
  const getConsultation = vi.fn();
  const deleteConsultation = vi.fn();
  const getConsent = vi.fn();
  const capturePatientConsent = vi.fn();
  const captureClinicianConsent = vi.fn();
  const revokeConsent = vi.fn();
  const getTranscript = vi.fn();
  const retryTranscription = vi.fn();
  const getExplanation = vi.fn();
  const retryExplanation = vi.fn();
  const translateExplanation = vi.fn();
  const getExplanationAudio = vi.fn();
  const getConversation = vi.fn();
  const askFollowUp = vi.fn();
  const listMedicineChecks = vi.fn();
  const checkPrescriptionPhoto = vi.fn();
  const createManualMedicineCheck = vi.fn();
  const confirmMedicineCheck = vi.fn();
  return {
    api: {
      startConsultation,
      getConsultation,
      deleteConsultation,
      getConsent,
      capturePatientConsent,
      captureClinicianConsent,
      revokeConsent,
      getTranscript,
      retryTranscription,
      getExplanation,
      retryExplanation,
      translateExplanation,
      getExplanationAudio,
      getConversation,
      askFollowUp,
      listMedicineChecks,
      checkPrescriptionPhoto,
      createManualMedicineCheck,
      confirmMedicineCheck,
    },
    startConsultation,
    getConsultation,
    deleteConsultation,
    getConsent,
    capturePatientConsent,
    captureClinicianConsent,
    revokeConsent,
    getTranscript,
    retryTranscription,
    getExplanation,
    retryExplanation,
    translateExplanation,
    getExplanationAudio,
    getConversation,
    askFollowUp,
    listMedicineChecks,
    checkPrescriptionPhoto,
    createManualMedicineCheck,
    confirmMedicineCheck,
  };
}

function setNavigatorOnline(online: boolean): void {
  Object.defineProperty(window.navigator, 'onLine', {
    configurable: true,
    get: () => online,
  });
}

function failWithApiError(status: number, kind: 'http' | 'network' = 'http'): ApiError {
  return new ApiError({
    kind,
    status: kind === 'http' ? status : null,
    message: 'failure',
    retryable: true,
  });
}

describe('ConsentScreen logic (screen 02-consent, FEAT-001)', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    routerPush.mockReset();
    setNavigatorOnline(true);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('boots a consultation, stores the flow, shows Empty state and unlocks clinician controls after patient confirmation', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.startConsultation.mockResolvedValue({ consultation, accessToken: 'signed-token' });
    mockApi.getConsent.mockResolvedValue({ consent: null });
    mockApi.capturePatientConsent.mockResolvedValue(awaitingClinicianRecord);

    render(<ConsentScreen api={mockApi.api} navigateToRecord={routerPush} />);

    expect(screen.getByText('Loading consent')).toBeInTheDocument();
    const checkbox = await screen.findByRole('checkbox', { name: CONSENT_CHECKBOX_LABEL });
    expect(screen.getByText('Retention & deletion:')).toBeInTheDocument();

    const approve = screen.getByRole('button', { name: 'Clinician approves recording' });
    const decline = screen.getByRole('button', { name: CONSENT_DECLINE_LABEL });
    expect(approve).toBeDisabled();
    expect(decline).toBeDisabled();
    expect(screen.getByRole('link', { name: CONSENT_BACK_LABEL })).toHaveAttribute('href', '/');

    const sessionKey = localStorage.getItem(SESSION_KEY_STORAGE_KEY);
    expect(sessionKey).toBeTruthy();
    expect(mockApi.startConsultation).toHaveBeenCalledWith(sessionKey);
    expect(loadConsultationFlow()).toEqual({
      consultationId: 'consult-1',
      accessToken: 'signed-token',
    });
    expect(mockApi.getConsent).toHaveBeenCalledWith('consult-1', {
      auth: { accessToken: 'signed-token', sessionKey },
    });

    await user.click(checkbox);

    await waitFor(() => expect(approve).toBeEnabled());
    expect(decline).toBeEnabled();
    expect(checkbox).toBeChecked();
    expect(checkbox).toBeDisabled();
    expect(mockApi.capturePatientConsent).toHaveBeenCalledWith('consult-1', {
      accessToken: 'signed-token',
      sessionKey,
    });
    expect(screen.getByRole('main', { hidden: true })).toHaveAttribute(
      'data-consent-state',
      'awaiting_clinician',
    );
  });

  it('captures spoken clinician approval, shows brief confirmation and targets Record', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.startConsultation.mockResolvedValue({ consultation, accessToken: 'signed-token' });
    mockApi.getConsent.mockResolvedValue({ consent: awaitingClinicianRecord });
    mockApi.captureClinicianConsent.mockResolvedValue({
      ...approvedRecord,
      consentMethod: 'mixed',
    });
    const navigate = vi.fn();

    render(<ConsentScreen api={mockApi.api} navigateToRecord={navigate} />);

    const approve = await screen.findByRole('button', { name: 'Clinician approves recording' });
    await waitFor(() => expect(approve).toBeEnabled());
    await user.click(screen.getByRole('radio', { name: CONSENT_METHOD_SPOKEN_LABEL }));
    await user.click(approve);

    await waitFor(() => expect(mockApi.captureClinicianConsent).toHaveBeenCalled());
    const [consultationId, auth, input] = mockApi.captureClinicianConsent.mock.calls[0] as [
      string,
      ConsultationAuth,
      CaptureClinicianConsentInput,
    ];
    expect(consultationId).toBe('consult-1');
    expect(auth.accessToken).toBe('signed-token');
    expect(input).toEqual({ approved: true, method: 'spoken' });

    expect(await screen.findByText(CONSENT_APPROVED_MESSAGE)).toBeInTheDocument();
    expect(navigate).not.toHaveBeenCalled();
    await waitFor(() => expect(navigate).toHaveBeenCalledWith(RECORD_ROUTE), { timeout: 2500 });
  });

  it('records clinician decline and blocks recording with Return to Welcome', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.startConsultation.mockResolvedValue({ consultation, accessToken: 'signed-token' });
    mockApi.getConsent.mockResolvedValue({ consent: awaitingClinicianRecord });
    mockApi.captureClinicianConsent.mockResolvedValue(declinedRecord);
    const navigate = vi.fn();

    render(<ConsentScreen api={mockApi.api} navigateToRecord={navigate} />);

    const decline = await screen.findByRole('button', { name: CONSENT_DECLINE_LABEL });
    await waitFor(() => expect(decline).toBeEnabled());
    await user.click(decline);

    expect(await screen.findByRole('alert')).toHaveTextContent(CONSENT_DECLINED_MESSAGE);
    expect(mockApi.captureClinicianConsent).toHaveBeenCalledWith(
      'consult-1',
      expect.objectContaining({ accessToken: 'signed-token' }),
      { approved: false, method: 'screen' },
    );
    expect(screen.getByRole('link', { name: CONSENT_RETURN_LABEL })).toHaveAttribute('href', '/');
    expect(screen.queryByRole('button', { name: 'Clinician approves recording' })).toBeNull();
    expect(navigate).not.toHaveBeenCalled();
  });

  it('shows an inline retry for a save error and replays the failed patient action after retry', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.startConsultation.mockResolvedValue({ consultation, accessToken: 'signed-token' });
    mockApi.getConsent.mockResolvedValue({ consent: null });
    mockApi.capturePatientConsent
      .mockRejectedValueOnce(failWithApiError(500))
      .mockResolvedValueOnce(awaitingClinicianRecord);

    render(<ConsentScreen api={mockApi.api} navigateToRecord={vi.fn()} />);

    const checkbox = await screen.findByRole('checkbox', { name: CONSENT_CHECKBOX_LABEL });
    await user.click(checkbox);

    expect(await screen.findByRole('alert')).toHaveTextContent(CONSENT_ERROR_MESSAGE);
    expect(screen.getByRole('button', { name: 'Clinician approves recording' })).toBeDisabled();
    expect(checkbox).not.toBeChecked();

    await user.click(screen.getByRole('button', { name: CONSENT_RETRY_LABEL }));

    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Clinician approves recording' })).toBeEnabled(),
    );
    expect(mockApi.capturePatientConsent).toHaveBeenCalledTimes(2);
  });

  it('recovers from a boot error through retry and returns to Loading while retrying', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.startConsultation
      .mockRejectedValueOnce(failWithApiError(500))
      .mockResolvedValueOnce({ consultation, accessToken: 'signed-token' });
    mockApi.getConsent.mockResolvedValue({ consent: null });

    render(<ConsentScreen api={mockApi.api} navigateToRecord={vi.fn()} />);

    expect(await screen.findByRole('alert')).toHaveTextContent(CONSENT_ERROR_MESSAGE);
    await user.click(screen.getByRole('button', { name: CONSENT_RETRY_LABEL }));

    expect(
      await screen.findByRole('checkbox', { name: CONSENT_CHECKBOX_LABEL }),
    ).toBeInTheDocument();
    expect(mockApi.startConsultation).toHaveBeenCalledTimes(2);
  });

  it('shows Offline state on a network failure, keeps recording off and retries the action', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.startConsultation.mockResolvedValue({ consultation, accessToken: 'signed-token' });
    mockApi.getConsent.mockResolvedValue({ consent: null });
    mockApi.capturePatientConsent
      .mockRejectedValueOnce(failWithApiError(0, 'network'))
      .mockResolvedValueOnce(awaitingClinicianRecord);

    render(<ConsentScreen api={mockApi.api} navigateToRecord={vi.fn()} />);

    const checkbox = await screen.findByRole('checkbox', { name: CONSENT_CHECKBOX_LABEL });
    await user.click(checkbox);

    expect(await screen.findByRole('alert')).toHaveTextContent(CONSENT_OFFLINE_MESSAGE);
    expect(screen.getByRole('main', { hidden: true })).toHaveAttribute(
      'data-consent-state',
      'offline',
    );
    expect(screen.getByRole('button', { name: 'Clinician approves recording' })).toBeDisabled();

    await user.click(screen.getByRole('button', { name: CONSENT_RETRY_LABEL }));
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Clinician approves recording' })).toBeEnabled(),
    );
  });

  it('reflects browser offline and online events and clears the proactive Offline banner', async () => {
    const mockApi = createMockApi();
    mockApi.startConsultation.mockResolvedValue({ consultation, accessToken: 'signed-token' });
    mockApi.getConsent.mockResolvedValue({ consent: awaitingPatientRecord });

    render(<ConsentScreen api={mockApi.api} navigateToRecord={vi.fn()} />);
    await screen.findByRole('checkbox', { name: CONSENT_CHECKBOX_LABEL });

    act(() => {
      setNavigatorOnline(false);
      window.dispatchEvent(new Event('offline'));
    });
    expect(await screen.findByRole('alert')).toHaveTextContent(CONSENT_OFFLINE_MESSAGE);
    expect(screen.getByRole('checkbox', { name: CONSENT_CHECKBOX_LABEL })).toBeDisabled();

    act(() => {
      setNavigatorOnline(true);
      window.dispatchEvent(new Event('online'));
    });
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
    expect(screen.getByRole('checkbox', { name: CONSENT_CHECKBOX_LABEL })).toBeEnabled();
  });

  it('returns to Welcome and clears the stored flow from Back to Welcome', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.startConsultation.mockResolvedValue({ consultation, accessToken: 'signed-token' });
    mockApi.getConsent.mockResolvedValue({ consent: null });

    render(<ConsentScreen api={mockApi.api} navigateToRecord={vi.fn()} />);
    await screen.findByRole('checkbox', { name: CONSENT_CHECKBOX_LABEL });
    expect(loadConsultationFlow()).not.toBeNull();

    await user.click(screen.getByRole('link', { name: CONSENT_BACK_LABEL }));
    expect(loadConsultationFlow()).toBeNull();
  });
});
