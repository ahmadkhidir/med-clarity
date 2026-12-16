import type { AnchorHTMLAttributes, ReactNode } from 'react';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, RECORDING_AUDIO_EXPIRED_MESSAGE } from '@/lib/api/client';
import type {
  ClientRecording,
  Consultation,
  ConsultationAuth,
  TranscriptSegment,
  VisitSummary,
  VisitSummaryItem,
} from '@/lib/api/types';
import { loadConsultationFlow, saveConsultationFlow } from '@/lib/session/consultationFlow';
import { SESSION_KEY_STORAGE_KEY } from '@/lib/session/sessionKey';
import {
  CHAT_NO_SPEECH_TITLE,
  CHAT_RETRYING_TRANSCRIPTION_STATUS,
  CHAT_TRANSCRIPT_UNAVAILABLE_TITLE,
  CHAT_UNCLEAR_NOTE,
} from '@/lib/transcript/transcriptCopy';
import {
  SUMMARY_NO_INSTRUCTIONS_MESSAGE,
  SUMMARY_RETRY_FAILED_MESSAGE,
  SUMMARY_RETRYING_STATUS,
  SUMMARY_UNAVAILABLE_TITLE,
} from '@/lib/summary/summaryCopy';
import {
  ConsultationChatScreen,
  RECORD_ROUTE,
  type ConsultationChatApi,
} from './ConsultationChatScreen';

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

vi.mock('@rive-app/react-canvas', () => ({
  RuntimeLoader: {
    setWasmUrl: vi.fn(),
    setWasmFallbackUrl: vi.fn(),
  },
  useRive: () => ({
    RiveComponent: (props: Record<string, unknown>) => (
      <div data-testid="rive-motion" {...props} />
    ),
  }),
}));

const CONSULTATION_ID = 'consult-1';

const consultation: Consultation = {
  id: CONSULTATION_ID,
  status: 'ready',
  createdAt: '2026-12-14T10:00:00Z',
  updatedAt: '2026-12-14T10:05:00Z',
  followUpDate: null,
  retentionExpiresAt: '2026-12-28T10:00:00Z',
};

const recording: ClientRecording = {
  id: 'recording-1',
  status: 'transcribed',
  durationSeconds: 372,
  mimeType: 'audio/webm',
  sizeBytes: 1000,
  rejectionReason: null,
  uploadedAt: '2026-12-14T10:00:00Z',
  expiresAt: '2026-12-15T10:00:00Z',
};

const segments: TranscriptSegment[] = [
  {
    id: 'seg-1',
    consultationId: CONSULTATION_ID,
    recordingId: 'recording-1',
    speaker: 'clinician',
    startSeconds: 42,
    endSeconds: 55,
    text: 'Take one tablet after breakfast.',
    confidence: 0.91,
    unclear: false,
    createdAt: '2026-12-14T10:05:00Z',
  },
  {
    id: 'seg-2',
    consultationId: CONSULTATION_ID,
    recordingId: 'recording-1',
    speaker: 'patient',
    startSeconds: 68,
    endSeconds: 74,
    text: '...should I take the other one at night?',
    confidence: 0.52,
    unclear: true,
    createdAt: '2026-12-14T10:05:00Z',
  },
  {
    id: 'seg-3',
    consultationId: CONSULTATION_ID,
    recordingId: 'recording-1',
    speaker: 'unclear',
    startSeconds: 90,
    endSeconds: 95,
    text: '',
    confidence: 0.8,
    unclear: true,
    createdAt: '2026-12-14T10:05:00Z',
  },
];

const summary: VisitSummary = {
  id: 'summary-1',
  consultationId: CONSULTATION_ID,
  status: 'ready',
  createdAt: '2026-12-14T10:06:00Z',
  updatedAt: '2026-12-14T10:06:00Z',
};

function summaryItem(
  id: string,
  section: VisitSummaryItem['section'],
  position: number,
  overrides: Partial<VisitSummaryItem> = {},
): VisitSummaryItem {
  return {
    id,
    summaryId: summary.id,
    section,
    text: `${section} item ${id}`,
    position,
    flags: [],
    genericName: null,
    createdAt: '2026-12-14T10:06:00Z',
    sources: [
      {
        id: `source-${id}`,
        summaryItemId: id,
        segmentId: 'seg-1',
        quote: `Quoted line for ${id}`,
      },
    ],
    ...overrides,
  };
}

const richSummaryItems: VisitSummaryItem[] = [
  summaryItem('condition-1', 'condition', 1, { text: 'Higher blood pressure today' }),
  summaryItem('condition-0', 'condition', 0, { text: 'Blood pressure check' }),
  summaryItem('tests-1', 'tests', 0, {
    text: 'Fasting blood sugar test',
    flags: ['result_not_in_visit'],
    sources: [
      {
        id: 'source-tests-1',
        summaryItemId: 'tests-1',
        segmentId: 'seg-1',
        quote: 'Please do a fasting blood sugar test before you come back in two weeks.',
      },
    ],
  }),
  summaryItem('medicine-brand', 'medicines', 0, {
    text: 'Norvasc',
    genericName: 'Amlodipine',
    flags: ['unconfirmed_dose', 'similar_medicine_name'],
  }),
  summaryItem('medicine-generic', 'medicines', 1, {
    text: 'Amlodipine 5 mg',
    genericName: 'Amlodipine',
  }),
  summaryItem('medicine-unverified', 'medicines', 2, {
    text: 'Herbal mix',
    flags: ['unverified_medicine'],
  }),
  summaryItem('follow-up-0', 'follow_up', 0, {
    text: 'Return in two weeks',
    flags: ['corrected_instruction'],
  }),
  summaryItem('follow-up-1', 'follow_up', 1, { text: 'Return in four weeks' }),
];

function httpError(status: number, message = 'error', retryable = false): ApiError {
  return new ApiError({
    kind: 'http',
    status,
    code: `status_${status}`,
    message,
    retryable,
    correlationId: 'corr-server',
  });
}

function seedFlow(): void {
  saveConsultationFlow({ consultationId: CONSULTATION_ID, accessToken: 'signed-token' });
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

type AudioListener = (event: Event) => void;

class FakeAudio {
  src: string;
  currentTime = 0;
  paused = true;
  play = vi.fn(async () => {
    this.paused = false;
  });
  pause = vi.fn(() => {
    this.paused = true;
  });
  removeAttribute = vi.fn();
  load = vi.fn();
  private listeners = new Map<string, Set<AudioListener>>();

  constructor(src: string) {
    this.src = src;
  }

  addEventListener(type: string, listener: AudioListener): void {
    const set = this.listeners.get(type) ?? new Set<AudioListener>();
    set.add(listener);
    this.listeners.set(type, set);
  }

  removeEventListener(type: string, listener: AudioListener): void {
    this.listeners.get(type)?.delete(listener);
  }

  emit(type: string): void {
    for (const listener of this.listeners.get(type) ?? []) {
      listener(new Event(type));
    }
  }
}

function defaultApi(overrides: Partial<Record<keyof ConsultationChatApi, unknown>> = {}) {
  const getConsultation = vi.fn(
    overrides.getConsultation as ConsultationChatApi['getConsultation'] ??
      (async () => consultation),
  );
  const getRecordingStatus = vi.fn(
    overrides.getRecordingStatus as ConsultationChatApi['getRecordingStatus'] ??
      (async () => ({ recording })),
  );
  const getTranscript = vi.fn(
    overrides.getTranscript as ConsultationChatApi['getTranscript'] ??
      (async () => ({ segments })),
  );
  const retryTranscription = vi.fn(
    overrides.retryTranscription as ConsultationChatApi['retryTranscription'] ??
      (async () => ({ ...consultation, status: 'processing' as const })),
  );
  const deleteConsultation = vi.fn(
    overrides.deleteConsultation as ConsultationChatApi['deleteConsultation'] ??
      (async () => ({ ...consultation, status: 'deleted' as const })),
  );
  const getVisitSummary = vi.fn(
    overrides.getVisitSummary as ConsultationChatApi['getVisitSummary'] ??
      (async () => ({ summary, items: [] as VisitSummaryItem[] })),
  );
  const retrySummary = vi.fn(
    overrides.retrySummary as ConsultationChatApi['retrySummary'] ??
      (async () => ({ ...consultation, status: 'processing' as const })),
  );
  const getRecordingAudio = vi.fn(
    overrides.getRecordingAudio as ConsultationChatApi['getRecordingAudio'] ??
      (async () => ({
        status: 200 as const,
        blob: new Blob(['audio'], { type: 'audio/webm' }),
        mimeType: 'audio/webm' as const,
        acceptRanges: 'bytes',
        contentRange: null,
      })),
  );
  const api = {
    getConsultation,
    getRecordingStatus,
    getTranscript,
    retryTranscription,
    deleteConsultation,
    getVisitSummary,
    retrySummary,
    getRecordingAudio,
  } as unknown as ConsultationChatApi;
  return {
    api,
    getConsultation,
    getRecordingStatus,
    getTranscript,
    retryTranscription,
    deleteConsultation,
    getVisitSummary,
    retrySummary,
    getRecordingAudio,
  };
}

function renderScreen(
  api: ConsultationChatApi,
  options: {
    audioFactory?: (src: string) => HTMLAudioElement;
    revokeObjectUrl?: (url: string) => void;
    pollIntervalMs?: number;
  } = {},
) {
  return render(
    <ConsultationChatScreen
      consultationId={CONSULTATION_ID}
      api={api}
      pollIntervalMs={options.pollIntervalMs ?? 5}
      audioFactory={options.audioFactory}
      createObjectUrl={() => 'blob:transcript-audio'}
      revokeObjectUrl={options.revokeObjectUrl}
    />,
  );
}

async function expectState(state: string) {
  await waitFor(() => {
    expect(document.querySelector(`main[data-chat-state="${state}"]`)).not.toBeNull();
  });
}

async function openTranscriptTab(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('tab', { name: 'Transcript' }));
  await expectState('transcript');
}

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

beforeEach(() => {
  seedFlow();
  setNavigatorOnline(true);
  delete document.documentElement.dataset.reduceMotion;
});

afterEach(() => {
  vi.restoreAllMocks();
  delete document.documentElement.dataset.reduceMotion;
});

describe('Consultation Chat transcript, playback, and transcription states (FEAT-003)', () => {
  it('loads C-006, C-013, C-015, and C-017 then renders ordered speaker-labelled lines', async () => {
    const { api, getConsultation, getRecordingStatus, getTranscript, getVisitSummary } =
      defaultApi();
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('no_instructions');
    expect(getVisitSummary).toHaveBeenCalledTimes(1);
    await openTranscriptTab(user);

    const lines = screen.getAllByRole('listitem');
    expect(lines).toHaveLength(3);
    expect(lines[0]).toHaveTextContent('Clinician');
    expect(lines[0]).toHaveTextContent('00:42');
    expect(lines[0]).toHaveTextContent('Take one tablet after breakfast.');
    expect(lines[1]).toHaveTextContent('Patient');
    expect(lines[1]).toHaveTextContent('Unclear');
    expect(lines[1]).toHaveTextContent('...should I take the other one at night?');
    expect(within(lines[1]).getByText(CHAT_UNCLEAR_NOTE)).toBeVisible();
    expect(lines[2]).toHaveTextContent('Speaker unclear');
    expect(lines[2]).toHaveTextContent('No words were recognized in this part.');
    expect(screen.getByText(/6 min 12 sec/)).toBeVisible();

    const expectedAuth: Partial<ConsultationAuth> = {
      accessToken: 'signed-token',
      sessionKey: 'session-key-1',
    };
    expect(getConsultation).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({ auth: expect.objectContaining(expectedAuth) }),
    );
    expect(getRecordingStatus).toHaveBeenCalledTimes(1);
    expect(getTranscript).toHaveBeenCalledTimes(1);
    expect(getVisitSummary).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({ auth: expect.objectContaining(expectedAuth) }),
    );
  });

  it('never writes transcript or summary content to browser storage', async () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem');
    const { api } = defaultApi({
      getVisitSummary: async () => ({
        summary,
        items: [
          summaryItem('med-1', 'medicines', 0, {
            text: 'Secret medicine name',
            flags: ['unconfirmed_dose'],
          }),
        ],
      }),
    });
    renderScreen(api);

    await expectState('visit_summary');
    const stored = setItem.mock.calls.map(([key, value]) => `${key}:${value}`).join('\n');
    expect(stored).not.toContain('Take one tablet after breakfast');
    expect(stored).not.toContain('Secret medicine name');
    expect(loadConsultationFlow()).toEqual({
      consultationId: CONSULTATION_ID,
      accessToken: 'signed-token',
    });
  });

  it('polls a processing consultation with the Processing motion, then shows the visit summary', async () => {
    let calls = 0;
    const { api, getTranscript } = defaultApi({
      getConsultation: async () => {
        calls += 1;
        return calls < 3 ? { ...consultation, status: 'processing' as const } : consultation;
      },
      getTranscript: async () => {
        if (calls < 3) throw httpError(409, 'Transcript is not ready yet.');
        return { segments };
      },
      getVisitSummary: async () => ({
        summary,
        items: [summaryItem('condition-1', 'condition', 0, { text: 'Higher blood pressure' })],
      }),
    });
    renderScreen(api);

    await expectState('processing');
    expect(screen.getByRole('heading', { name: 'Transcribing your recording' })).toBeVisible();
    expect(screen.getByText('Transcribing')).toBeVisible();
    expect(screen.getByText('Building the visit summary')).toBeVisible();
    expect(screen.getByText('Writing the explanation')).toBeVisible();
    expect(
      screen.getByText('Your explanation will appear here once the transcript is ready.'),
    ).toBeVisible();
    expect(screen.queryByTestId('rive-motion')).not.toBeNull();

    await expectState('visit_summary');
    expect(screen.getByText('Higher blood pressure')).toBeVisible();
    expect(getTranscript.mock.calls.length).toBeGreaterThanOrEqual(3);
  });

  it('uses the reduced-motion static frame instead of the Processing motion loop', async () => {
    document.documentElement.dataset.reduceMotion = 'true';
    const { api } = defaultApi({
      getConsultation: async () => ({ ...consultation, status: 'processing' as const }),
      getTranscript: async () => {
        throw httpError(409, 'pending');
      },
    });
    renderScreen(api, { pollIntervalMs: 500 });

    await expectState('processing');
    await waitFor(() => {
      expect(document.querySelector('[data-processing-motion="static"]')).not.toBeNull();
    });
    expect(screen.queryByTestId('rive-motion')).toBeNull();
  });

  it('stops polling cleanly on unmount', async () => {
    const getConsultation = vi.fn(
      async () => ({ ...consultation, status: 'processing' as const }),
    );
    const { api } = defaultApi({
      getConsultation,
      getTranscript: async () => {
        throw httpError(409, 'pending');
      },
    });
    const view = renderScreen(api, { pollIntervalMs: 10 });
    await expectState('processing');
    await waitFor(() => expect(getConsultation.mock.calls.length).toBeGreaterThanOrEqual(2));

    const callsAtUnmount = getConsultation.mock.calls.length;
    view.unmount();
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 60));
    });
    expect(getConsultation.mock.calls.length).toBe(callsAtUnmount);
  });

  it('plays a tapped line from startSeconds with pause, replay, end boundary, and cleanup', async () => {
    const audios: FakeAudio[] = [];
    const audioFactory = vi.fn((src: string) => {
      const audio = new FakeAudio(src);
      audio.play.mockImplementation(async () => {
        audio.paused = false;
      });
      audios.push(audio);
      return audio as unknown as HTMLAudioElement;
    });
    const revokeObjectUrl = vi.fn();
    const { api, getRecordingAudio } = defaultApi();
    const user = userEvent.setup();
    const view = renderScreen(api, { audioFactory, revokeObjectUrl });

    await expectState('no_instructions');
    await openTranscriptTab(user);
    await user.click(screen.getByRole('button', { name: /Take one tablet after breakfast/ }));
    await waitFor(() => expect(screen.getByText('Playing from 00:42')).toBeVisible());
    expect(getRecordingAudio).toHaveBeenCalledTimes(1);
    expect(getRecordingAudio).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({ auth: expect.objectContaining({ accessToken: 'signed-token' }) }),
    );
    expect(audios).toHaveLength(1);
    expect(audios[0].src).toBe('blob:transcript-audio');
    expect(audios[0].currentTime).toBe(42);
    expect(audios[0].play).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('button', { name: 'Pause audio' }));
    await waitFor(() => expect(screen.getByText('Paused at 00:42')).toBeVisible());
    expect(audios[0].pause).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('button', { name: 'Play audio' }));
    await waitFor(() => expect(screen.getByText('Playing from 00:42')).toBeVisible());
    expect(audios[0].play).toHaveBeenCalledTimes(2);

    await user.click(screen.getByRole('button', { name: 'Replay from 00:42' }));
    await waitFor(() => expect(screen.getByText('Playing from 00:42')).toBeVisible());
    expect(audios[0].currentTime).toBe(42);
    expect(audios[0].play).toHaveBeenCalledTimes(3);

    act(() => {
      audios[0].currentTime = 55;
      audios[0].emit('timeupdate');
    });
    await waitFor(() => expect(screen.getByText('Finished 00:42–00:55')).toBeVisible());
    expect(audios[0].pause).toHaveBeenCalledTimes(2);

    view.unmount();
    expect(audios[0].pause).toHaveBeenCalledTimes(3);
    expect(audios[0].removeAttribute).toHaveBeenCalledWith('src');
    expect(revokeObjectUrl).toHaveBeenCalledWith('blob:transcript-audio');
  });

  it('waits for a tap when autoplay is blocked and replays a line from its start', async () => {
    let blocked = true;
    const audios: FakeAudio[] = [];
    const audioFactory = vi.fn((src: string) => {
      const audio = new FakeAudio(src);
      audio.play.mockImplementation(async () => {
        if (blocked) {
          blocked = false;
          throw new DOMException('blocked', 'NotAllowedError');
        }
        audio.paused = false;
      });
      audios.push(audio);
      return audio as unknown as HTMLAudioElement;
    });
    const { api } = defaultApi();
    const user = userEvent.setup();
    renderScreen(api, { audioFactory });

    await expectState('no_instructions');
    await openTranscriptTab(user);
    await user.click(screen.getByRole('button', { name: /Take one tablet after breakfast/ }));
    await waitFor(() =>
      expect(screen.getByText('Audio is ready. Tap play to listen from 00:42')).toBeVisible(),
    );

    await user.click(screen.getByRole('button', { name: 'Play audio' }));
    await waitFor(() => expect(screen.getByText('Playing from 00:42')).toBeVisible());
  });

  it('keeps transcript text visible and shows the exact notice when C-014 returns 410', async () => {
    const getRecordingAudio = vi.fn(async () => {
      throw new ApiError({
        kind: 'http',
        status: 410,
        code: 'recording_expired',
        message: RECORDING_AUDIO_EXPIRED_MESSAGE,
        retryable: false,
      });
    });
    const { api } = defaultApi({ getRecordingAudio });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('no_instructions');
    await openTranscriptTab(user);
    await user.click(screen.getByRole('button', { name: /Take one tablet after breakfast/ }));
    await waitFor(() => {
      expect(
        screen.getByText('Audio expired. The transcript is kept for 14 days.'),
      ).toBeVisible();
    });
    expect(screen.getByText('Take one tablet after breakfast.')).toBeVisible();
    expect(screen.getByText('...should I take the other one at night?')).toBeVisible();

    await user.click(screen.getByRole('button', { name: /should I take the other one at night/ }));
    await waitFor(() => expect(getRecordingAudio).toHaveBeenCalledTimes(1));
  });

  it('shows the no-usable-speech state with retake and upload actions to the same consultation', async () => {
    const { api } = defaultApi({
      getConsultation: async () => ({ ...consultation, status: 'recording' as const }),
      getRecordingStatus: async () => ({
        recording: {
          ...recording,
          status: 'rejected' as const,
          rejectionReason: 'no_speech' as const,
        },
      }),
    });
    renderScreen(api);

    await expectState('no_usable_speech');
    expect(screen.getByRole('heading', { name: CHAT_NO_SPEECH_TITLE })).toBeVisible();
    expect(screen.getByText(/couldn't find usable speech/)).toBeVisible();
    const retake = screen.getByRole('link', { name: 'Retake recording' });
    const upload = screen.getByRole('link', { name: 'Upload another file' });
    expect(retake).toHaveAttribute('href', RECORD_ROUTE);
    expect(upload).toHaveAttribute('href', RECORD_ROUTE);
    expect(screen.queryByRole('listitem')).toBeNull();
    expect(loadConsultationFlow()).toEqual({
      consultationId: CONSULTATION_ID,
      accessToken: 'signed-token',
    });
  });

  it('offers C-016 retry on provider failure and shows processing until the transcript returns', async () => {
    const retry = deferred<Consultation>();
    let consultations = 0;
    const { api, retryTranscription, getTranscript } = defaultApi({
      getConsultation: async () => {
        consultations += 1;
        if (consultations === 1) return { ...consultation, status: 'failed' as const };
        return consultation;
      },
      getTranscript: async () => {
        if (consultations === 1) throw httpError(409, 'Provider unavailable.', true);
        return { segments };
      },
      retryTranscription: () => retry.promise,
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('transcript_unavailable');
    expect(
      screen.getByRole('heading', { name: CHAT_TRANSCRIPT_UNAVAILABLE_TITLE }),
    ).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Retry transcription' }));
    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: CHAT_RETRYING_TRANSCRIPTION_STATUS }),
      ).toBeDisabled(),
    );
    expect(screen.getByRole('status')).toHaveTextContent(CHAT_RETRYING_TRANSCRIPTION_STATUS);
    expect(retryTranscription).toHaveBeenCalledTimes(1);

    await act(async () => {
      retry.resolve({ ...consultation, status: 'processing' });
    });
    await expectState('processing');
    await expectState('no_instructions');
    expect(getTranscript).toHaveBeenCalledTimes(2);
  });

  it('offers replacement recording when C-016 retry is refused', async () => {
    const { api } = defaultApi({
      getConsultation: async () => ({ ...consultation, status: 'failed' as const }),
      getTranscript: async () => {
        throw httpError(409, 'Provider unavailable.', true);
      },
      retryTranscription: async () => {
        throw httpError(409, 'Retry not allowed.', false);
      },
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('transcript_unavailable');
    await user.click(screen.getByRole('button', { name: 'Retry transcription' }));
    await expectState('retry_refused');
    expect(screen.getByRole('heading', { name: "This transcript can't be retried" })).toBeVisible();
    expect(screen.getByRole('link', { name: 'Retake recording' })).toHaveAttribute(
      'href',
      RECORD_ROUTE,
    );
    expect(screen.getByRole('link', { name: 'Upload another file' })).toHaveAttribute(
      'href',
      RECORD_ROUTE,
    );
  });

  it('shows expired, error with retry and Settings link, and missing-link treatments', async () => {
    const expiredApi = defaultApi({
      getConsultation: async () => {
        throw httpError(410, 'Expired');
      },
    });
    const first = renderScreen(expiredApi.api);
    await expectState('expired');
    expect(screen.getByRole('heading', { name: 'This link has expired' })).toBeVisible();
    expect(screen.getByRole('link', { name: 'Start a consultation' })).toHaveAttribute('href', '/');
    first.unmount();

    seedFlow();
    let failed = true;
    const retryApi = defaultApi({
      getConsultation: async () => {
        if (failed) {
          failed = false;
          throw httpError(500, 'Server error', true);
        }
        return consultation;
      },
    });
    const user = userEvent.setup();
    const second = renderScreen(retryApi.api);
    await expectState('error');
    expect(screen.getByRole('link', { name: 'Open Settings' })).toHaveAttribute(
      'href',
      '/settings',
    );
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    await expectState('no_instructions');
    second.unmount();

    sessionStorage.clear();
    const missingApi = defaultApi();
    renderScreen(missingApi.api);
    await expectState('error');
    expect(screen.getByText(/couldn't find this consultation's link/)).toBeVisible();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeVisible();
  });

  it('hides content while offline and reloads the transcript tab when the connection returns', async () => {
    let reloads = 0;
    const { api, getConsultation } = defaultApi({
      getConsultation: async () => {
        reloads += 1;
        return consultation;
      },
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('no_instructions');
    await openTranscriptTab(user);
    expect(screen.getByText('Take one tablet after breakfast.')).toBeVisible();

    act(() => {
      emitConnectivity(false);
    });
    await expectState('offline');
    expect(screen.getByText("You're offline")).toBeVisible();
    expect(screen.queryByText('Take one tablet after breakfast.')).toBeNull();
    expect(screen.queryByRole('tab')).toBeNull();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeDisabled();

    act(() => {
      emitConnectivity(true);
    });
    await expectState('transcript');
    expect(screen.getByText('Take one tablet after breakfast.')).toBeVisible();
    expect(reloads).toBe(2);
    expect(getConsultation).toHaveBeenCalledTimes(2);
  });
});

describe('Consultation Chat visit summary and extraction states (FEAT-004, C-017, C-028)', () => {
  it('shows the five ordered summary sections, flag labels and notes, generic names, and sources', async () => {
    const { api } = defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('visit_summary');
    expect(screen.getByRole('tab', { name: 'Explanation' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    expect(screen.getByRole('tab', { name: 'Transcript' })).toBeVisible();
    expect(screen.queryByRole('textbox')).toBeNull();

    const sectionHeadings = screen
      .getAllByRole('heading', { level: 3 })
      .map((heading) => heading.textContent);
    expect(sectionHeadings).toEqual([
      'Condition',
      'Tests',
      'Medicines',
      'Follow-up',
      'Warning signs',
    ]);

    // Position order inside a section is preserved even when the API returns them reversed.
    const conditionSection = document.querySelector('[data-summary-section="condition"]');
    expect(conditionSection).not.toBeNull();
    const conditionItems = Array.from(
      conditionSection?.querySelectorAll('[data-summary-item]') ?? [],
    ).map((element) => element.getAttribute('data-summary-item'));
    expect(conditionItems).toEqual(['condition-0', 'condition-1']);

    // Empty section keeps its settled copy instead of being fabricated.
    expect(screen.getByText('The visit did not cover warning signs.')).toBeVisible();

    // Brand match and generic match display rules.
    expect(screen.getByText('Norvasc (generic: Amlodipine)')).toBeVisible();
    expect(screen.getByText('Amlodipine 5 mg')).toBeVisible();
    expect(screen.queryByText(/Amlodipine 5 mg \(generic:/)).toBeNull();

    // Flag-driven labels and notes, including multiple flags on one item.
    expect(screen.getByText('Dose unconfirmed')).toBeVisible();
    expect(screen.getByText('Check the medicine pack or ask the clinician.')).toBeVisible();
    expect(screen.getByText('Similar medicine name')).toBeVisible();
    expect(
      screen.getByText('Check the medicine pack or ask the clinician which one to take.'),
    ).toBeVisible();
    expect(screen.getByText('Result not in this visit.')).toBeVisible();
    expect(screen.getByText('Corrected')).toBeVisible();
    expect(screen.getByText('The clinician corrected this instruction later.')).toBeVisible();
    expect(screen.getByText('Unverified medicine')).toBeVisible();
    expect(
      screen.getByText(
        'This medicine is not in the medicine reference. Check the pack or ask the clinician.',
      ),
    ).toBeVisible();

    // Items ordered by position show the earlier corrected item before the later unflagged one.
    const followUpItems = Array.from(
      document.querySelectorAll('[data-summary-section="follow_up"] [data-summary-item]'),
    );
    expect(followUpItems.map((element) => element.getAttribute('data-summary-item'))).toEqual([
      'follow-up-0',
      'follow-up-1',
    ]);

    // Every item shows its source quote and transcript timestamp.
    const sourceButton = screen.getByRole('button', {
      name: /Please do a fasting blood sugar test before you come back in two weeks/,
    });
    expect(sourceButton).toHaveTextContent('Clinician · 00:42');

    await user.click(sourceButton);
    const evidence = await screen.findByRole('dialog');
    expect(within(evidence).getByText('Source in transcript')).toBeVisible();
    expect(
      within(evidence).getByText(
        'Please do a fasting blood sugar test before you come back in two weeks.',
      ),
    ).toBeVisible();
    expect(within(evidence).getByText('Clinician')).toBeVisible();
    expect(within(evidence).getAllByText('00:42').length).toBeGreaterThanOrEqual(1);
    expect(
      await within(evidence).findByRole('button', { name: 'Play segment (00:42)' }),
    ).toBeVisible();
    expect(screen.getByRole('tab', { name: 'Transcript' })).toBeVisible();
  });

  it('opens summary evidence with playback, pauses on close, and shows the expired-audio copy on 410', async () => {
    const audios: FakeAudio[] = [];
    const audioFactory = vi.fn((src: string) => {
      const audio = new FakeAudio(src);
      audios.push(audio);
      return audio as unknown as HTMLAudioElement;
    });
    const revokeObjectUrl = vi.fn();
    const getRecordingAudio = vi.fn(async () => ({
      status: 200 as const,
      blob: new Blob(['audio'], { type: 'audio/webm' }),
      mimeType: 'audio/webm' as const,
      acceptRanges: 'bytes',
      contentRange: null,
    }));
    const { api } = defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
      getRecordingAudio,
    });
    const user = userEvent.setup();
    const view = renderScreen(api, { audioFactory, revokeObjectUrl });

    await expectState('visit_summary');
    await user.click(
      screen.getByRole('button', { name: /Quoted line for medicine-brand/ }),
    );
    const evidence = await screen.findByRole('dialog');
    await waitFor(() =>
      expect(within(evidence).getByText('Audio is ready to play')).toBeVisible(),
    );
    expect(getRecordingAudio).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({ auth: expect.objectContaining({ accessToken: 'signed-token' }) }),
    );
    expect(audios[0].currentTime).toBe(42);

    await user.click(within(evidence).getByRole('button', { name: 'Play segment (00:42)' }));
    await waitFor(() => expect(within(evidence).getByText('Playing from 00:42')).toBeVisible());
    expect(audios[0].play).toHaveBeenCalledTimes(1);
    expect(audios[0].paused).toBe(false);

    await user.click(within(evidence).getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(audios[0].pause).toHaveBeenCalled();
    view.unmount();
    expect(revokeObjectUrl).toHaveBeenCalledWith('blob:transcript-audio');

    // Expired audio keeps the quote and timestamp with the existing 24-hour copy.
    const expiredGetAudio = vi.fn(async () => {
      throw new ApiError({
        kind: 'http',
        status: 410,
        code: 'recording_expired',
        message: RECORDING_AUDIO_EXPIRED_MESSAGE,
        retryable: false,
      });
    });
    const expiredApi = defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
      getRecordingAudio: expiredGetAudio,
    });
    renderScreen(expiredApi.api);
    await expectState('visit_summary');
    await user.click(
      screen.getByRole('button', { name: /Quoted line for medicine-brand/ }),
    );
    const expiredDialog = await screen.findByRole('dialog');
    await waitFor(() =>
      expect(
        within(expiredDialog).getByText('Audio expired. The transcript is kept for 14 days.'),
      ).toBeVisible(),
    );
    expect(within(expiredDialog).getByText('Quoted line for medicine-brand')).toBeVisible();
    expect(within(expiredDialog).getAllByText('00:42').length).toBeGreaterThanOrEqual(1);
    expect(within(expiredDialog).queryByRole('button', { name: /Play segment/ })).toBeNull();
  });

  it('shows fixed empty-section copy for sections with no item', async () => {
    const { api } = defaultApi({
      getVisitSummary: async () => ({
        summary,
        items: [summaryItem('condition-only', 'condition', 0, { text: 'High blood pressure' })],
      }),
    });
    renderScreen(api);

    await expectState('visit_summary');
    expect(screen.getByText('High blood pressure')).toBeVisible();
    expect(screen.getByText('The visit did not cover tests.')).toBeVisible();
    expect(screen.getByText('No medicine was mentioned.')).toBeVisible();
    expect(screen.getByText('The visit did not cover follow-up.')).toBeVisible();
    expect(screen.getByText('The visit did not cover warning signs.')).toBeVisible();
  });

  it('shows the no-clinician-instructions notice with zero items and keeps the Transcript tab', async () => {
    const { api } = defaultApi();
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('no_instructions');
    expect(screen.getByText(SUMMARY_NO_INSTRUCTIONS_MESSAGE)).toBeVisible();
    expect(screen.queryByRole('heading', { name: 'Condition' })).toBeNull();
    expect(screen.queryByText('No medicine was mentioned.')).toBeNull();
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(screen.getByRole('tab', { name: 'Transcript' })).toBeVisible();

    await openTranscriptTab(user);
    expect(screen.getByText('Take one tablet after breakfast.')).toBeVisible();
  });

  it('shows Extraction pending with the Building the visit summary step and polls to ready', async () => {
    const secondSummary = deferred<{ summary: VisitSummary; items: VisitSummaryItem[] }>();
    let summaryCalls = 0;
    const { api } = defaultApi({
      getConsultation: async () => ({ ...consultation, status: 'processing' as const }),
      getVisitSummary: async () => {
        summaryCalls += 1;
        if (summaryCalls === 1) throw httpError(409, 'Visit summary is pending.');
        return secondSummary.promise;
      },
    });
    const user = userEvent.setup();
    const view = renderScreen(api);

    await expectState('extraction_pending');
    expect(screen.getByRole('heading', { name: 'Building your visit summary' })).toBeVisible();
    const steps = screen.getAllByRole('listitem');
    expect(steps).toHaveLength(3);
    expect(steps[0]).toHaveTextContent('Transcribing');
    expect(steps[0]).toHaveTextContent('Done');
    expect(steps[1]).toHaveTextContent('Building the visit summary');
    expect(steps[1]).toHaveTextContent('In progress');
    expect(steps[1]).toHaveAttribute('aria-current', 'step');
    expect(steps[2]).toHaveTextContent('Writing the explanation');
    expect(steps[2]).toHaveTextContent('Waiting');
    expect(screen.queryByRole('heading', { name: 'Condition' })).toBeNull();
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(screen.getByRole('tab', { name: 'Transcript' })).toBeVisible();

    await openTranscriptTab(user);
    expect(screen.getByText('Take one tablet after breakfast.')).toBeVisible();

    await act(async () => {
      secondSummary.resolve({
        summary,
        items: [summaryItem('condition-1', 'condition', 0, { text: 'Higher blood pressure' })],
      });
    });
    await user.click(screen.getByRole('tab', { name: 'Explanation' }));
    await expectState('visit_summary');
    expect(screen.getByText('Higher blood pressure')).toBeVisible();

    const callsAtUnmount = summaryCalls;
    view.unmount();
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    // No summary polling continues after unmount.
    expect(summaryCalls).toBe(callsAtUnmount);
  });

  it('shows Extraction failed with Retry summary, keeps the Transcript tab, and retries through C-028', async () => {
    let consultationStatus: Consultation['status'] = 'failed';
    let summaryCalls = 0;
    const retry = deferred<Consultation>();
    const { api, getVisitSummary, retrySummary } = defaultApi({
      getConsultation: async () => ({ ...consultation, status: consultationStatus }),
      getVisitSummary: async () => {
        summaryCalls += 1;
        throw httpError(409, 'Visit summary failed.');
      },
      retrySummary: () => retry.promise,
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('extraction_failed');
    expect(screen.getByRole('heading', { name: SUMMARY_UNAVAILABLE_TITLE })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Retry summary' })).toBeEnabled();
    expect(screen.queryByText('Condition')).toBeNull();
    expect(screen.queryByRole('textbox')).toBeNull();

    await openTranscriptTab(user);
    expect(screen.getByText('Take one tablet after breakfast.')).toBeVisible();
    await user.click(screen.getByRole('tab', { name: 'Explanation' }));
    await expectState('extraction_failed');

    await user.click(screen.getByRole('button', { name: 'Retry summary' }));
    await waitFor(() =>
      expect(screen.getByRole('button', { name: SUMMARY_RETRYING_STATUS })).toBeDisabled(),
    );
    expect(retrySummary).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({
        accessToken: 'signed-token',
        sessionKey: 'session-key-1',
      }),
      expect.anything(),
    );

    consultationStatus = 'processing';
    await act(async () => {
      retry.resolve({ ...consultation, status: 'processing' });
    });
    await expectState('extraction_pending');
    expect(screen.getByRole('heading', { name: 'Building your visit summary' })).toBeVisible();

    // Repeated failure returns both to failed with the unavailable notice and Retry summary.
    consultationStatus = 'failed';
    await expectState('extraction_failed');
    expect(screen.getByRole('heading', { name: SUMMARY_UNAVAILABLE_TITLE })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Retry summary' })).toBeEnabled();
    expect(getVisitSummary.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it('reloads consultation state when C-028 refuses a summary retry with 409', async () => {
    let consultationCalls = 0;
    const { api, retrySummary } = defaultApi({
      getConsultation: async () => {
        consultationCalls += 1;
        return { ...consultation, status: 'failed' as const };
      },
      getVisitSummary: async () => {
        throw httpError(409, 'Visit summary failed.');
      },
      retrySummary: async () => {
        throw httpError(409, 'Summary is not in a retryable failed state.', false);
      },
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('extraction_failed');
    expect(consultationCalls).toBe(1);
    await user.click(screen.getByRole('button', { name: 'Retry summary' }));
    await expectState('extraction_failed');
    await waitFor(() => expect(consultationCalls).toBe(2));
    expect(retrySummary).toHaveBeenCalledTimes(1);
  });

  it('surfaces a summary retry request failure and lets the patient try again', async () => {
    const { api } = defaultApi({
      getConsultation: async () => ({ ...consultation, status: 'failed' as const }),
      getVisitSummary: async () => {
        throw httpError(409, 'Visit summary failed.');
      },
      retrySummary: async () => {
        throw httpError(500, 'Server error', true);
      },
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('extraction_failed');
    await user.click(screen.getByRole('button', { name: 'Retry summary' }));
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(SUMMARY_RETRY_FAILED_MESSAGE),
    );
    expect(screen.getByRole('button', { name: 'Retry summary' })).toBeEnabled();
  });
});

describe('Consultation Chat offline and deletion follow-ups (C-007, screen 04-consultation-chat)', () => {
  it('hides tabs and summary scaffolding while offline and restores the ready summary when online', async () => {
    let loads = 0;
    const { api, getVisitSummary } = defaultApi({
      getConsultation: async () => {
        loads += 1;
        return consultation;
      },
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
    });
    renderScreen(api);

    await expectState('visit_summary');
    expect(screen.getByRole('tab', { name: 'Explanation' })).toBeVisible();
    expect(screen.getByText('Norvasc (generic: Amlodipine)')).toBeVisible();

    act(() => {
      emitConnectivity(false);
    });
    await expectState('offline');
    expect(screen.getByText("You're offline")).toBeVisible();
    expect(screen.queryByRole('tab')).toBeNull();
    expect(screen.queryByText('Visit summary')).toBeNull();
    expect(screen.queryByText('Norvasc (generic: Amlodipine)')).toBeNull();
    expect(screen.queryByText('Condition')).toBeNull();
    expect(screen.queryByText('The visit did not cover warning signs.')).toBeNull();

    act(() => {
      emitConnectivity(true);
    });
    await expectState('visit_summary');
    expect(screen.getByRole('tab', { name: 'Explanation' })).toBeVisible();
    expect(screen.getByText('Norvasc (generic: Amlodipine)')).toBeVisible();
    expect(getVisitSummary).toHaveBeenCalledTimes(2);
    expect(loads).toBe(2);
  });

  it('confirms C-007 deletion with cancel, inline error retry, and the live Deleted state', async () => {
    let attempts = 0;
    const deleteConsultation = vi.fn(async () => {
      attempts += 1;
      if (attempts === 1) throw httpError(500, 'Server error', true);
      return { ...consultation, status: 'deleted' as const };
    });
    const { api } = defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
      deleteConsultation,
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('visit_summary');
    await user.click(screen.getByRole('button', { name: 'Delete consultation' }));
    let dialog = screen.getByRole('dialog', { name: 'Delete this consultation?' });
    expect(within(dialog).getByRole('button', { name: 'Cancel' })).toHaveFocus();
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(deleteConsultation).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Delete consultation' }));
    dialog = screen.getByRole('dialog', { name: 'Delete this consultation?' });
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Delete consultation' }));
    await user.click(screen.getByRole('button', { name: 'Delete' }));
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(
        "We couldn't delete this consultation. Check your connection and try again.",
      ),
    );
    expect(deleteConsultation).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('button', { name: 'Delete' }));
    await expectState('deleted');
    expect(screen.getByRole('heading', { name: 'This consultation was deleted' })).toBeVisible();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByRole('tab')).toBeNull();
    expect(screen.getByRole('link', { name: 'Go to History' })).toHaveAttribute(
      'href',
      '/consultations',
    );
    expect(deleteConsultation).toHaveBeenLastCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({ accessToken: 'signed-token', sessionKey: 'session-key-1' }),
      expect.anything(),
    );
  });
});
