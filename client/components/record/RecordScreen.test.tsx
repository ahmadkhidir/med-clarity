import type { AnchorHTMLAttributes, ReactNode } from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/lib/api/client';
import type { ClientRecording, ConsentRecord } from '@/lib/api/types';
import { MAX_RECORDING_SIZE_BYTES } from '@/lib/recording/constants';
import { saveConsultationFlow } from '@/lib/session/consultationFlow';
import { SESSION_KEY_STORAGE_KEY } from '@/lib/session/sessionKey';
import { CONSENT_ROUTE, RecordScreen, type RecordScreenApi } from './RecordScreen';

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

const approvedConsent: ConsentRecord = {
  id: 'consent-1',
  consultationId: 'consult-1',
  patientConsented: true,
  clinicianConsented: true,
  patientConsentedAt: '2026-12-16T10:00:00Z',
  clinicianConsentedAt: '2026-12-16T10:01:00Z',
  consentMethod: 'screen',
  declinedAt: null,
  revokedAt: null,
  createdAt: '2026-12-16T10:00:00Z',
};

const acceptedRecording: ClientRecording = {
  id: 'recording-1',
  status: 'accepted',
  durationSeconds: 3,
  mimeType: 'audio/webm',
  sizeBytes: 14,
  rejectionReason: null,
  uploadedAt: '2026-12-16T10:00:00Z',
  expiresAt: '2026-12-17T10:00:00Z',
};

function setNavigatorOnline(online: boolean): void {
  Object.defineProperty(window.navigator, 'onLine', {
    configurable: true,
    get: () => online,
  });
}

function emitConnectivity(online: boolean): void {
  setNavigatorOnline(online);
  window.dispatchEvent(new Event(online ? 'online' : 'offline'));
}

function storeApprovedFlow(): void {
  saveConsultationFlow({ consultationId: 'consult-1', accessToken: 'signed-token' });
  localStorage.setItem(SESSION_KEY_STORAGE_KEY, 'session-key-1');
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

async function flush(): Promise<void> {
  await act(async () => {
    for (let index = 0; index < 8; index += 1) {
      await Promise.resolve();
    }
  });
}

function createMockApi() {
  const getConsent = vi.fn(async () => ({ consent: approvedConsent as ConsentRecord | null }));
  const uploadRecording = vi.fn();
  const getRecordingStatus = vi.fn(async () => ({ recording: null }));
  const getRecordingAudio = vi.fn();
  return {
    api: {
      getConsent,
      uploadRecording,
      getRecordingStatus,
      getRecordingAudio,
    } as unknown as RecordScreenApi,
    getConsent,
    uploadRecording,
    getRecordingStatus,
    getRecordingAudio,
  };
}

interface FakeRecorder {
  state: 'inactive' | 'recording' | 'paused';
  mimeType: string;
  ondataavailable: ((event: { data: Blob }) => void) | null;
  onstop: (() => void) | null;
  onerror: (() => void) | null;
  start: ReturnType<typeof vi.fn>;
  pause: ReturnType<typeof vi.fn>;
  resume: ReturnType<typeof vi.fn>;
  stop: ReturnType<typeof vi.fn>;
}

function installFakeMedia() {
  const instances: FakeRecorder[] = [];
  const trackStop = vi.fn();
  const stream = {
    getTracks: () => [{ stop: trackStop }],
  } as unknown as MediaStream;
  const getUserMedia = vi.fn(async () => stream);

  class FakeMediaRecorder implements FakeRecorder {
    static isTypeSupported = vi.fn((mimeType: string) => mimeType.startsWith('audio/webm'));
    state: 'inactive' | 'recording' | 'paused' = 'inactive';
    mimeType: string;
    ondataavailable: ((event: { data: Blob }) => void) | null = null;
    onstop: (() => void) | null = null;
    onerror: (() => void) | null = null;
    start = vi.fn((_timeslice?: number) => {
      this.state = 'recording';
    });
    pause = vi.fn(() => {
      this.state = 'paused';
    });
    resume = vi.fn(() => {
      this.state = 'recording';
    });
    stop = vi.fn(() => {
      if (this.state === 'inactive') return;
      this.state = 'inactive';
      this.ondataavailable?.({
        data: new Blob(['recorded-audio'], { type: 'audio/webm' }),
      });
      this.onstop?.();
    });

    constructor(_stream: MediaStream, options?: MediaRecorderOptions) {
      this.mimeType = options?.mimeType ?? 'audio/webm';
      instances.push(this);
    }
  }

  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: { getUserMedia },
  });
  vi.stubGlobal('MediaRecorder', FakeMediaRecorder as unknown as typeof MediaRecorder);
  return { getUserMedia, trackStop, instances };
}

function renderRecord(
  mockApi = createMockApi(),
  options: { probeDuration?: (file: Blob) => Promise<number | null> } = {},
) {
  const probe = options.probeDuration ?? vi.fn(async () => 5);
  const view = render(
    <RecordScreen api={mockApi.api} probeDuration={probe} />,
  );
  return { ...mockApi, ...view, probe };
}

const originalMediaDevices = navigator.mediaDevices;

describe('RecordScreen logic (screen 03-record, FEAT-002, C-012)', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    routerPush.mockReset();
    setNavigatorOnline(true);
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      value: 'visible',
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: originalMediaDevices,
    });
  });

  it('blocks recording without an approved consultation flow and points back to Consent', async () => {
    const mockApi = createMockApi();
    renderRecord(mockApi);
    await flush();

    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'blocked');
    expect(screen.getByRole('link', { name: 'Go to Consent' })).toHaveAttribute(
      'href',
      CONSENT_ROUTE,
    );
    expect(screen.queryByRole('button', { name: 'Start recording' })).not.toBeInTheDocument();
    expect(mockApi.getConsent).not.toHaveBeenCalled();
  });

  it('blocks recording when either consent is not approved', async () => {
    storeApprovedFlow();
    const mockApi = createMockApi();
    mockApi.getConsent.mockResolvedValue({
      consent: { ...approvedConsent, clinicianConsented: false },
    });
    renderRecord(mockApi);
    await flush();

    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'blocked');
    expect(screen.getByText(/Both you and your clinician need to approve/)).toBeVisible();
    expect(screen.getByRole('link', { name: 'Go to Consent' })).toHaveAttribute(
      'href',
      CONSENT_ROUTE,
    );
    expect(mockApi.getConsent).toHaveBeenCalledWith('consult-1', {
      auth: { accessToken: 'signed-token', sessionKey: 'session-key-1' },
    });
  });

  it('shows Error when the consent check fails, retries, and then opens the recorder', async () => {
    storeApprovedFlow();
    const mockApi = createMockApi();
    mockApi.getConsent
      .mockRejectedValueOnce(new ApiError({ kind: 'http', status: 500, message: 'failure' }))
      .mockResolvedValueOnce({ consent: approvedConsent });
    renderRecord(mockApi);
    await waitFor(() => {
      expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'error');
    });

    expect(screen.getByRole('alert')).toHaveTextContent("We couldn't check your consent");
    expect(screen.queryByRole('button', { name: 'Start recording' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => {
      expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'empty');
    });
    expect(mockApi.getConsent).toHaveBeenCalledTimes(2);
  });

  it('shows Loading with a spinner and disabled record button, then the Empty state', async () => {
    storeApprovedFlow();
    const gate = deferred<{ consent: ConsentRecord | null }>();
    const mockApi = createMockApi();
    mockApi.getConsent.mockReturnValue(gate.promise);
    renderRecord(mockApi);

    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'loading');
    expect(screen.getByRole('main')).toHaveAttribute('aria-busy', 'true');
    expect(screen.getByText('Starting recorder…')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Record' })).toBeDisabled();

    await act(async () => {
      gate.resolve({ consent: approvedConsent });
      await Promise.resolve();
    });
    await flush();

    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'empty');
    expect(screen.getByRole('heading', { level: 1, name: 'Record consultation' })).toBeVisible();
    expect(screen.getByText('Consent saved')).toBeVisible();
    expect(screen.getByText('00:00 / 10:00')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Start recording' })).toBeEnabled();
    expect(screen.getByLabelText('Upload an audio file')).toBeEnabled();
    expect(screen.getByText(/Accepted files: MP3, M4A, WAV, or WebM/)).toBeVisible();
    expect(screen.getByRole('link', { name: 'Back to Consent' })).toHaveAttribute(
      'href',
      CONSENT_ROUTE,
    );
  });

  it('records live with indicator and timer, pauses and resumes, stops and uploads accepted audio', async () => {
    vi.useFakeTimers();
    storeApprovedFlow();
    const media = installFakeMedia();
    const mockApi = createMockApi();
    mockApi.uploadRecording.mockResolvedValue({ recording: acceptedRecording });
    renderRecord(mockApi);
    await flush();

    fireEvent.click(screen.getByRole('button', { name: 'Start recording' }));
    await flush();
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'recording');
    expect(screen.getByText('Recording', { selector: 'span[role="status"]' })).toBeVisible();
    expect(media.instances).toHaveLength(1);
    expect(media.instances[0].start).toHaveBeenCalledTimes(1);

    await act(async () => {
      vi.advanceTimersByTime(2000);
    });
    expect(screen.getByText('00:02 / 10:00')).toBeVisible();

    fireEvent.click(screen.getByRole('button', { name: 'Pause' }));
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'paused');
    expect(media.instances[0].pause).toHaveBeenCalledTimes(1);
    await act(async () => {
      vi.advanceTimersByTime(3000);
    });
    expect(screen.getByText('00:02 / 10:00')).toBeVisible();

    fireEvent.click(screen.getByRole('button', { name: 'Resume' }));
    expect(media.instances[0].resume).toHaveBeenCalledTimes(1);
    await act(async () => {
      vi.advanceTimersByTime(1000);
    });
    expect(screen.getByText('00:03 / 10:00')).toBeVisible();

    fireEvent.click(screen.getByRole('button', { name: 'Stop & explain' }));
    await flush();

    expect(mockApi.uploadRecording).toHaveBeenCalledTimes(1);
    const [consultationId, auth, input] = mockApi.uploadRecording.mock.calls[0];
    expect(consultationId).toBe('consult-1');
    expect(auth).toEqual({ accessToken: 'signed-token', sessionKey: 'session-key-1' });
    expect(input).toMatchObject({
      filename: 'consultation.webm',
      durationSeconds: 3,
      mimeType: 'audio/webm',
    });
    expect(input.file).toBeInstanceOf(Blob);
    expect(input.file.size).toBeGreaterThan(0);
    expect(media.trackStop).toHaveBeenCalled();
    expect(routerPush).toHaveBeenCalledWith('/consultations/consult-1');
  });

  it('stops automatically at ten minutes, shows the limit notice, and uploads', async () => {
    vi.useFakeTimers();
    storeApprovedFlow();
    const media = installFakeMedia();
    const uploadGate = deferred<{ recording: ClientRecording }>();
    const mockApi = createMockApi();
    mockApi.uploadRecording.mockReturnValue(uploadGate.promise);
    renderRecord(mockApi);
    await flush();

    fireEvent.click(screen.getByRole('button', { name: 'Start recording' }));
    await flush();
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'recording');

    await act(async () => {
      vi.advanceTimersByTime(600000);
    });
    await flush();

    expect(media.instances[0].stop).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'over_ten_minutes');
    expect(screen.getByText('Ten-minute limit reached', { selector: 'span[role="status"]' })).toBeVisible();
    expect(screen.getByText('10:00 / 10:00')).toBeVisible();
    expect(
      screen.getByText('Ten-minute limit reached. Recording stopped automatically and is being uploaded.'),
    ).toBeVisible();
    expect(mockApi.uploadRecording).toHaveBeenCalledTimes(1);
    expect(mockApi.uploadRecording.mock.calls[0][2].durationSeconds).toBe(600);

    await act(async () => {
      uploadGate.resolve({ recording: { ...acceptedRecording, durationSeconds: 600 } });
      await Promise.resolve();
    });
    await flush();
    expect(routerPush).toHaveBeenCalledWith('/consultations/consult-1');
  });

  it('shows Too short for a recording under three seconds and offers retake', async () => {
    vi.useFakeTimers();
    storeApprovedFlow();
    const media = installFakeMedia();
    const mockApi = createMockApi();
    renderRecord(mockApi);
    await flush();

    fireEvent.click(screen.getByRole('button', { name: 'Start recording' }));
    await flush();
    await act(async () => {
      vi.advanceTimersByTime(2000);
    });
    fireEvent.click(screen.getByRole('button', { name: 'Stop & explain' }));
    await flush();

    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'too_short');
    expect(screen.getByText(/shorter than 3 seconds/)).toBeVisible();
    expect(mockApi.uploadRecording).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Retake recording' }));
    await flush();
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'recording');
    expect(media.instances).toHaveLength(2);
  });

  it('shows the microphone denied error with enable instructions and an upload path', async () => {
    storeApprovedFlow();
    const media = installFakeMedia();
    media.getUserMedia.mockRejectedValueOnce(
      Object.assign(new Error('denied'), { name: 'NotAllowedError' }),
    );
    const mockApi = createMockApi();
    renderRecord(mockApi);
    await flush();

    fireEvent.click(screen.getByRole('button', { name: 'Start recording' }));
    await flush();

    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'error');
    expect(screen.getByText(/allow microphone access for this page/)).toBeVisible();
    expect(screen.getByLabelText('Upload an audio file')).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled();

    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await flush();
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'recording');
  });

  it('pauses live recording on app switch and resumes when the patient returns', async () => {
    vi.useFakeTimers();
    storeApprovedFlow();
    const media = installFakeMedia();
    const mockApi = createMockApi();
    renderRecord(mockApi);
    await flush();

    fireEvent.click(screen.getByRole('button', { name: 'Start recording' }));
    await flush();
    await act(async () => {
      vi.advanceTimersByTime(1000);
    });

    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      value: 'hidden',
    });
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'));
    });
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'paused');
    expect(media.instances[0].pause).toHaveBeenCalledTimes(1);
    await act(async () => {
      vi.advanceTimersByTime(2000);
    });
    expect(screen.getByText('00:01 / 10:00')).toBeVisible();

    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      value: 'visible',
    });
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'));
    });
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'recording');
    expect(media.instances[0].resume).toHaveBeenCalledTimes(1);
  });

  it('pauses recording when offline and resumes when the connection returns', async () => {
    vi.useFakeTimers();
    storeApprovedFlow();
    const media = installFakeMedia();
    const mockApi = createMockApi();
    renderRecord(mockApi);
    await flush();

    fireEvent.click(screen.getByRole('button', { name: 'Start recording' }));
    await flush();

    act(() => emitConnectivity(false));
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'offline');
    expect(screen.getByText(/Recording is paused until you're back online/)).toBeVisible();
    expect(media.instances[0].pause).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: 'Resume' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Stop & explain' })).toBeEnabled();

    act(() => emitConnectivity(true));
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'recording');
    expect(media.instances[0].resume).toHaveBeenCalledTimes(1);
  });

  it('surfaces Too short for an uploaded file shorter than three seconds', async () => {
    storeApprovedFlow();
    const mockApi = createMockApi();
    renderRecord(mockApi, { probeDuration: vi.fn(async () => 2) });
    await flush();

    const input = screen.getByLabelText('Upload an audio file');
    const file = new File(['audio'], 'short.mp3', { type: 'audio/mpeg' });
    fireEvent.change(input, { target: { files: [file] } });
    await flush();

    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'too_short');
    expect(screen.getByText(/shorter than 3 seconds/)).toBeVisible();
    expect(mockApi.uploadRecording).not.toHaveBeenCalled();
  });

  it('surfaces No audible speech from a rejected C-012 Recording and offers retake', async () => {
    storeApprovedFlow();
    const mockApi = createMockApi();
    mockApi.uploadRecording.mockResolvedValue({
      recording: {
        ...acceptedRecording,
        status: 'rejected',
        rejectionReason: 'no_speech',
        mimeType: 'audio/mpeg',
      },
    });
    renderRecord(mockApi);
    await flush();

    const file = new File(['audio'], 'silent.mp3', { type: 'audio/mpeg' });
    fireEvent.change(screen.getByLabelText('Upload an audio file'), {
      target: { files: [file] },
    });
    await flush();

    expect(mockApi.uploadRecording).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'no_speech');
    expect(screen.getByRole('alert')).toHaveTextContent('No audible speech');
    expect(screen.getByRole('button', { name: 'Retake recording' })).toBeEnabled();
    expect(routerPush).not.toHaveBeenCalled();
  });

  it('surfaces a rejected too_long Recording with the ten-minute limit', async () => {
    storeApprovedFlow();
    const mockApi = createMockApi();
    mockApi.uploadRecording.mockResolvedValue({
      recording: {
        ...acceptedRecording,
        status: 'rejected',
        rejectionReason: 'too_long',
        durationSeconds: 600,
        mimeType: 'audio/wav',
      },
    });
    renderRecord(mockApi, { probeDuration: vi.fn(async () => 700) });
    await flush();

    const file = new File(['audio'], 'long.wav', { type: 'audio/wav' });
    fireEvent.change(screen.getByLabelText('Upload an audio file'), {
      target: { files: [file] },
    });
    await flush();

    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'error');
    expect(screen.getByText(/longer than 10 minutes/)).toBeVisible();
    expect(mockApi.uploadRecording.mock.calls[0][2].durationSeconds).toBe(600);
  });

  it('rejects unsupported file MIME and oversized files before uploading', async () => {
    storeApprovedFlow();
    const mockApi = createMockApi();
    renderRecord(mockApi);
    await flush();

    const input = screen.getByLabelText('Upload an audio file');
    const unsupported = new File(['text'], 'notes.txt', { type: 'text/plain' });
    fireEvent.change(input, { target: { files: [unsupported] } });
    await flush();
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'error');
    expect(screen.getByRole('alert')).toHaveTextContent(/MP3, M4A, WAV, or WebM/);
    expect(mockApi.uploadRecording).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'empty');

    const oversized = new File(
      [new ArrayBuffer(MAX_RECORDING_SIZE_BYTES + 1)],
      'huge.wav',
      { type: 'audio/wav' },
    );
    fireEvent.change(screen.getByLabelText('Upload an audio file'), {
      target: { files: [oversized] },
    });
    await flush();
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'error');
    expect(screen.getByText(/larger than 25 MB/)).toBeVisible();
    expect(mockApi.uploadRecording).not.toHaveBeenCalled();
  });

  it.each([
    [413, /larger than 25 MB/],
    [415, /MP3, M4A, WAV, or WebM/],
    [422, /couldn't read that file/],
  ])('surfaces C-012 transport rejection %i in the Error state', async (status, message) => {
    storeApprovedFlow();
    const mockApi = createMockApi();
    mockApi.uploadRecording.mockRejectedValue(
      new ApiError({ kind: 'http', status, message: 'rejected' }),
    );
    renderRecord(mockApi);
    await flush();

    const file = new File(['audio'], 'visit.wav', { type: 'audio/wav' });
    fireEvent.change(screen.getByLabelText('Upload an audio file'), {
      target: { files: [file] },
    });
    await flush();

    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'error');
    expect(screen.getByRole('alert')).toHaveTextContent(message);
    expect(screen.getByRole('button', { name: 'Try again' })).toBeVisible();
    expect(screen.getByLabelText('Upload an audio file')).toBeEnabled();
  });

  it('holds an offline upload and retries it automatically when the connection returns', async () => {
    storeApprovedFlow();
    const mockApi = createMockApi();
    mockApi.uploadRecording.mockResolvedValue({
      recording: { ...acceptedRecording, mimeType: 'audio/mpeg' },
    });
    renderRecord(mockApi);
    await flush();

    act(() => emitConnectivity(false));
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'offline');
    expect(screen.getByText(/Connect to the internet to record or upload/)).toBeVisible();

    const file = new File(['audio'], 'visit.mp3', { type: 'audio/mpeg' });
    fireEvent.change(screen.getByLabelText('Upload an audio file'), {
      target: { files: [file] },
    });
    await flush();
    expect(mockApi.uploadRecording).not.toHaveBeenCalled();
    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'offline');
    expect(screen.getByText(/It will retry when you're back online/)).toBeVisible();
    expect(screen.getByRole('button', { name: 'Retry upload' })).toBeDisabled();

    act(() => emitConnectivity(true));
    await flush();
    expect(mockApi.uploadRecording).toHaveBeenCalledTimes(1);
    expect(routerPush).toHaveBeenCalledWith('/consultations/consult-1');
  });

  it('offers manual retry after a network upload failure and succeeds when retried', async () => {
    storeApprovedFlow();
    const mockApi = createMockApi();
    mockApi.uploadRecording
      .mockRejectedValueOnce(new ApiError({ kind: 'network', message: 'network down' }))
      .mockResolvedValueOnce({ recording: { ...acceptedRecording, mimeType: 'audio/mpeg' } });
    renderRecord(mockApi);
    await flush();

    const file = new File(['audio'], 'visit.mp3', { type: 'audio/mpeg' });
    fireEvent.change(screen.getByLabelText('Upload an audio file'), {
      target: { files: [file] },
    });
    await waitFor(() => {
      expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'offline');
    });

    expect(screen.getByRole('button', { name: 'Retry upload' })).toBeEnabled();
    fireEvent.click(screen.getByRole('button', { name: 'Retry upload' }));
    await flush();
    expect(mockApi.uploadRecording).toHaveBeenCalledTimes(2);
    expect(routerPush).toHaveBeenCalledWith('/consultations/consult-1');
  });

  it('retries the consent check automatically after booting offline', async () => {
    storeApprovedFlow();
    setNavigatorOnline(false);
    const mockApi = createMockApi();
    renderRecord(mockApi);
    await flush();

    expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'offline');
    expect(mockApi.getConsent).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeDisabled();

    act(() => emitConnectivity(true));
    await flush();
    expect(mockApi.getConsent).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      expect(screen.getByRole('main')).toHaveAttribute('data-record-state', 'empty');
    });
  });
});
