import type { AnchorHTMLAttributes, ReactNode } from 'react';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, RECORDING_AUDIO_EXPIRED_MESSAGE } from '@/lib/api/client';
import type {
  ClientRecording,
  Consultation,
  ConsultationAuth,
  Explanation,
  ExplanationCitation,
  ExplanationStatementWithCitations,
  Message,
  MessageCitation,
  MessageWithCitations,
  TranscriptSegment,
  VisitSummary,
  VisitSummaryItem,
} from '@/lib/api/types';
import {
  FOLLOW_UP_EMPTY_HINT,
  FOLLOW_UP_OFFLINE_ERROR,
  FOLLOW_UP_PROVIDER_ERROR,
  FOLLOW_UP_RATE_LIMIT_ERROR,
  FOLLOW_UP_RETRY_LABEL,
  FOLLOW_UP_SEND_LABEL,
} from '@/lib/follow_up/followUpCopy';
import { EMERGENCY_DISMISSED_STORAGE_KEY } from '@/lib/follow_up/followUpStorage';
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
import {
  PreferencesContext,
  type PreferencesContextValue,
} from '@/components/preferences/PreferencesProvider';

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
  muted = false;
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
  const pendingExplanation = () =>
    Promise.reject(
      new ApiError({
        kind: 'http',
        status: 409,
        code: 'explanation_pending',
        message: 'Explanation is still generating.',
        retryable: false,
      }),
    );
  const getExplanation = vi.fn(
    overrides.getExplanation as ConsultationChatApi['getExplanation'] ??
      pendingExplanation,
  );
  const retryExplanation = vi.fn(
    overrides.retryExplanation as ConsultationChatApi['retryExplanation'] ??
      (async () => ({ ...consultation, status: 'processing' as const })),
  );
  const getConversation = vi.fn(
    overrides.getConversation as ConsultationChatApi['getConversation'] ??
      (async () => ({ messages: [] })),
  );
  const askFollowUp = vi.fn(
    overrides.askFollowUp as ConsultationChatApi['askFollowUp'] ??
      (async () => {
        throw new Error('askFollowUp was not stubbed for this test');
      }),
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
  const translateExplanation = vi.fn(
    overrides.translateExplanation as ConsultationChatApi['translateExplanation'] ??
      (async () => {
        throw new Error('translateExplanation was not stubbed for this test');
      }),
  );
  const getExplanationAudio = vi.fn(
    overrides.getExplanationAudio as ConsultationChatApi['getExplanationAudio'] ??
      (async () => ({
        blob: new Blob(['mp3'], { type: 'audio/mpeg' }),
        mimeType: 'audio/mpeg' as const,
        durationSeconds: 30,
        partIndex: 0,
        partCount: 1,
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
    getExplanation,
    retryExplanation,
    translateExplanation,
    getExplanationAudio,
    getConversation,
    askFollowUp,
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
    getExplanation,
    retryExplanation,
    translateExplanation,
    getExplanationAudio,
    getConversation,
    askFollowUp,
    getRecordingAudio,
  };
}

function renderScreen(
  api: ConsultationChatApi,
  options: {
    audioFactory?: (src: string) => HTMLAudioElement;
    revokeObjectUrl?: (url: string) => void;
    pollIntervalMs?: number;
    restoreViaSession?: boolean;
  } = {},
) {
  return render(
    <ConsultationChatScreen
      consultationId={CONSULTATION_ID}
      restoreViaSession={options.restoreViaSession ?? false}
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

  it('restores a History consultation through session authorization without a tab token (FEAT-011)', async () => {
    // A stored flow for a different consultation must not block same-session restore.
    saveConsultationFlow({ consultationId: 'consult-other', accessToken: 'other-token' });
    const sessionApi = defaultApi();
    renderScreen(sessionApi.api, { restoreViaSession: true });

    await expectState('no_instructions');
    const call = sessionApi.getConsultation.mock.calls[0];
    expect(call?.[0]).toBe(CONSULTATION_ID);
    expect(call?.[1].auth.accessToken).toBeUndefined();
    expect(call?.[1].auth.sessionKey).toBeTruthy();
  });

  it('shows the load error, not the missing-link state, when session restore is unauthorized (FEAT-011)', async () => {
    sessionStorage.clear();
    const deniedApi = defaultApi({
      getConsultation: async () => {
        throw httpError(401, 'Unauthorized');
      },
    });
    renderScreen(deniedApi.api, { restoreViaSession: true });

    await expectState('error');
    expect(screen.getByRole('heading', { name: "We couldn't open this consultation" })).toBeVisible();
    expect(screen.queryByText(/couldn't find this consultation's link/)).toBeNull();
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

const explanation: Explanation = {
  id: 'explanation-1',
  consultationId: CONSULTATION_ID,
  language: 'en-NG',
  status: 'ready',
  createdAt: '2026-12-14T10:07:00Z',
  updatedAt: '2026-12-14T10:07:30Z',
};

function explanationCitation(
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
    createdAt: '2026-12-14T10:07:30Z',
    quoteStartSeconds: 42,
    ...overrides,
  };
}

const explanationStatements: ExplanationStatementWithCitations[] = [
  {
    id: 'statement-condition',
    explanationId: 'explanation-1',
    section: 'condition',
    text: 'Your blood pressure is higher than normal today.',
    position: 0,
    createdAt: '2026-12-14T10:07:30Z',
    citations: [explanationCitation('citation-condition', 'statement-condition')],
  },
  {
    id: 'statement-medicine',
    explanationId: 'explanation-1',
    section: 'medicines',
    text: 'Norvasc (generic: Amlodipine) - take one tablet after breakfast.',
    position: 0,
    createdAt: '2026-12-14T10:07:30Z',
    citations: [
      explanationCitation('citation-medicine-transcript', 'statement-medicine'),
      explanationCitation('citation-medicine-reference', 'statement-medicine', {
        segmentId: null,
        medicineReferenceId: 'ref-1',
        referenceField: 'warnings',
        quote: 'Take with food.',
        quoteLanguage: null,
        quoteStartSeconds: null,
      }),
    ],
  },
  {
    id: 'statement-warning',
    explanationId: 'explanation-1',
    section: 'warning_signs',
    text: 'Return right away if you feel dizzy or have chest pain.',
    position: 0,
    createdAt: '2026-12-14T10:07:30Z',
    citations: [explanationCitation('citation-warning', 'statement-warning')],
  },
];

const yorubaExplanation: Explanation = {
  id: 'explanation-yo',
  consultationId: CONSULTATION_ID,
  language: 'yo',
  status: 'ready',
  createdAt: '2026-12-14T10:08:00Z',
  updatedAt: '2026-12-14T10:08:30Z',
};

const yorubaStatements: ExplanationStatementWithCitations[] = [
  {
    id: 'statement-yo-condition',
    explanationId: 'explanation-yo',
    section: 'condition',
    text: 'Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.',
    position: 0,
    createdAt: '2026-12-14T10:08:30Z',
    citations: [
      explanationCitation('citation-yo-condition', 'statement-yo-condition', {
        quoteTranslation: 'Yoruba condition quote translation.',
      }),
    ],
  },
  {
    id: 'statement-yo-medicine',
    explanationId: 'explanation-yo',
    section: 'medicines',
    text: 'Amlodipine 5 mg - mu oogun kan lẹhin ounjẹ owurọ.',
    position: 0,
    createdAt: '2026-12-14T10:08:30Z',
    citations: [
      explanationCitation('citation-yo-medicine', 'statement-yo-medicine', {
        quoteTranslation: 'Yoruba quote translation.',
      }),
    ],
  },
];

function explanationPendingError(): ApiError {
  return new ApiError({
    kind: 'http',
    status: 409,
    code: 'explanation_pending',
    message: 'Explanation is still generating.',
    retryable: false,
  });
}

function explanationFailedError(): ApiError {
  return new ApiError({
    kind: 'http',
    status: 409,
    code: 'explanation_failed',
    message: 'Explanation generation failed.',
    retryable: true,
  });
}

describe('Consultation Chat grounded explanation states (FEAT-005, C-018, C-020)', () => {
  it('keeps the visit summary visible with the pending notice while the explanation is pending', async () => {
    const { api, getExplanation } = defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('visit_summary');
    await waitFor(() =>
      expect(document.querySelector('main')?.getAttribute('data-explanation-state')).toBe(
        'pending',
      ),
    );
    expect(screen.getByText('Writing your explanation')).toBeVisible();
    expect(screen.getByText('The visit summary stays below until it is ready.')).toBeVisible();
    expect(screen.queryByRole('heading', { name: 'Explanation' })).toBeNull();
    expect(screen.getByText('Norvasc (generic: Amlodipine)')).toBeVisible();
    expect(screen.getByText('Dose unconfirmed')).toBeVisible();
    await waitFor(() => expect(getExplanation).toHaveBeenCalledTimes(1));
    expect(getExplanation).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({
        auth: { accessToken: 'signed-token', sessionKey: 'session-key-1' },
      }),
    );
    await openTranscriptTab(user);
    expect(screen.getByText('Take one tablet after breakfast.')).toBeVisible();
    await user.click(screen.getByRole('tab', { name: 'Explanation' }));
    await expectState('visit_summary');
    expect(screen.getByText('Writing your explanation')).toBeVisible();
  });

  it('replaces the visit summary with sections, statements, citations, and empty-section copy', async () => {
    const { api } = defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
      getExplanation: async () => ({ explanation, statements: explanationStatements }),
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('explanation');
    expect(screen.queryByRole('heading', { name: 'Visit summary' })).toBeNull();
    expect(screen.queryByText('Writing your explanation')).toBeNull();
    expect(screen.getByRole('tab', { name: 'Explanation' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    expect(screen.getByRole('tab', { name: 'Transcript' })).toBeVisible();
    expect(screen.getByRole('textbox', { name: 'Ask a question about your visit' })).toBeVisible();

    const headings = Array.from(
      document.querySelectorAll('[data-explanation="ready"] h3'),
    ).map((heading) => heading.textContent);
    expect(headings).toEqual(['Condition', 'Tests', 'Medicines', 'Follow-up', 'Warning signs']);
    expect(screen.getByText('Your blood pressure is higher than normal today.')).toBeVisible();
    expect(
      screen.getByText('Norvasc (generic: Amlodipine) - take one tablet after breakfast.'),
    ).toBeVisible();
    expect(screen.getByText('The visit did not cover tests.')).toBeVisible();
    expect(screen.queryByText('No medicine was mentioned.')).toBeNull();
    expect(screen.getByText('The visit did not cover follow-up.')).toBeVisible();
    expect(screen.getByText('General medicine information')).toBeVisible();
    expect(screen.getByText('Take with food.')).toBeVisible();
    expect(screen.getAllByText('Take one tablet after breakfast.').length).toBeGreaterThan(0);
    expect(document.querySelectorAll('[data-explanation-citation]')).toHaveLength(4);

    // Explanation content stays out of browser storage (FEAT-005, NFR-020).
    expect(sessionStorage.getItem('medclarity.consultationFlow')).not.toContain(
      'blood pressure',
    );
    expect(localStorage.getItem(SESSION_KEY_STORAGE_KEY)).toBe('session-key-1');

    const transcriptCitation = document.querySelector(
      '[data-explanation-citation="citation-medicine-transcript"]',
    ) as HTMLButtonElement;
    await user.click(transcriptCitation);
    const dialog = screen.getByRole('dialog', { name: 'Source in transcript' });
    expect(within(dialog).getByText('Take one tablet after breakfast.')).toBeVisible();
    expect(within(dialog).getByText('00:42')).toBeVisible();
    await waitFor(() =>
      expect(within(dialog).getByText('Audio is ready to play')).toBeVisible(),
    );
    await user.click(within(dialog).getByRole('button', { name: 'Play segment (00:42)' }));
    await waitFor(() => expect(within(dialog).getByText('Playing from 00:42')).toBeVisible());
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('opens reference citation evidence as general medicine information with no audio controls', async () => {
    const { api, getRecordingAudio } = defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
      getExplanation: async () => ({ explanation, statements: explanationStatements }),
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('explanation');
    const referenceCitation = document.querySelector(
      '[data-explanation-citation="citation-medicine-reference"]',
    ) as HTMLButtonElement;
    await user.click(referenceCitation);

    const dialog = screen.getByRole('dialog', { name: 'General medicine information' });
    expect(within(dialog).getByText('Take with food.')).toBeVisible();
    expect(within(dialog).queryByText('00:42')).toBeNull();
    expect(within(dialog).queryByRole('button', { name: /Play segment/ })).toBeNull();
    expect(within(dialog).queryByText(/Audio expired/)).toBeNull();
    expect(getRecordingAudio).not.toHaveBeenCalled();
  });

  it('shows audio-expired copy for a transcript citation without hiding its quote or timestamp', async () => {
    const { api } = defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
      getExplanation: async () => ({ explanation, statements: explanationStatements }),
      getRecordingAudio: async () => {
        throw httpError(410, 'Recording audio expired.');
      },
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('explanation');
    await user.click(
      document.querySelector(
        '[data-explanation-citation="citation-condition"]',
      ) as HTMLButtonElement,
    );
    const dialog = screen.getByRole('dialog', { name: 'Source in transcript' });
    await waitFor(() =>
      expect(
        within(dialog).getByText(RECORDING_AUDIO_EXPIRED_MESSAGE),
      ).toBeVisible(),
    );
    expect(within(dialog).getByText('Take one tablet after breakfast.')).toBeVisible();
    expect(within(dialog).getByText('00:42')).toBeVisible();
    expect(within(dialog).queryByRole('button', { name: /Play segment/ })).toBeNull();
  });

  it('shows the failed notice above the visit summary and retries through C-020 back to pending and repeated failure', async () => {
    let explanationCalls = 0;
    const getExplanation = vi.fn(async () => {
      explanationCalls += 1;
      if (explanationCalls === 1) throw explanationFailedError();
      if (explanationCalls === 2) throw explanationPendingError();
      throw explanationFailedError();
    });
    const retryExplanation = vi.fn(async () => ({
      ...consultation,
      status: 'processing' as const,
    }));
    const { api } = defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
      getExplanation,
      retryExplanation,
    });
    const user = userEvent.setup();
    renderScreen(api, { pollIntervalMs: 30 });

    await expectState('visit_summary');
    await waitFor(() =>
      expect(document.querySelector('main')?.getAttribute('data-explanation-state')).toBe(
        'failed',
      ),
    );
    expect(screen.getByRole('heading', { name: 'Explanation unavailable' })).toBeVisible();
    expect(
      screen.getByText('The visit summary stays below. Try again to see the explanation.'),
    ).toBeVisible();
    expect(screen.getByRole('button', { name: 'Retry explanation' })).toBeEnabled();
    expect(screen.getByText('Norvasc (generic: Amlodipine)')).toBeVisible();
    expect(screen.queryByText(/blood pressure is higher than normal/)).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Retry explanation' }));
    await waitFor(() => expect(retryExplanation).toHaveBeenCalledTimes(1));
    expect(retryExplanation).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({ accessToken: 'signed-token' }),
      expect.anything(),
    );
    await waitFor(() =>
      expect(document.querySelector('main')?.getAttribute('data-explanation-state')).toBe(
        'pending',
      ),
    );
    expect(screen.getByText('Writing your explanation')).toBeVisible();

    // The repeated failure returns the explanation to failed with no partial statements.
    await waitFor(
      () =>
        expect(document.querySelector('main')?.getAttribute('data-explanation-state')).toBe(
          'failed',
        ),
      { timeout: 2000 },
    );
    expect(screen.getByText('Norvasc (generic: Amlodipine)')).toBeVisible();
    expect(screen.queryByText(/blood pressure is higher than normal/)).toBeNull();
  });

  it('polls a pending explanation until it becomes ready', async () => {
    let explanationCalls = 0;
    const getExplanation = vi.fn(async () => {
      explanationCalls += 1;
      if (explanationCalls === 1) throw explanationPendingError();
      return { explanation, statements: explanationStatements };
    });
    const { api } = defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
      getExplanation,
    });
    renderScreen(api, { pollIntervalMs: 10 });

    await expectState('explanation');
    expect(screen.getByText('Your blood pressure is higher than normal today.')).toBeVisible();
    expect(getExplanation).toHaveBeenCalledTimes(2);
  });

  it('surfaces an explanation load failure with the inline Error retry and Settings link', async () => {
    const { api } = defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
      getExplanation: async () => {
        throw httpError(500, 'Server error.', true);
      },
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('error');
    expect(
      screen.getByRole('heading', { name: "We couldn't open this consultation" }),
    ).toBeVisible();
    expect(screen.getByRole('link', { name: 'Open Settings' })).toHaveAttribute(
      'href',
      '/settings',
    );
    expect(screen.getByRole('button', { name: 'Try again' })).toBeVisible();
  });

  it('does not request C-018 when the ready summary has zero items (no clinician instructions)', async () => {
    const { api, getExplanation } = defaultApi();
    renderScreen(api);

    await expectState('no_instructions');
    expect(getExplanation).not.toHaveBeenCalled();
    expect(screen.getByText(SUMMARY_NO_INSTRUCTIONS_MESSAGE)).toBeVisible();
  });

  it('clears explanation content when offline and reloads it when the connection returns', async () => {
    let loads = 0;
    const { api, getExplanation } = defaultApi({
      getConsultation: async () => {
        loads += 1;
        return consultation;
      },
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
      getExplanation: async () => ({ explanation, statements: explanationStatements }),
    });
    renderScreen(api);

    await expectState('explanation');
    expect(screen.getByText('Your blood pressure is higher than normal today.')).toBeVisible();

    act(() => {
      emitConnectivity(false);
    });
    await expectState('offline');
    expect(screen.queryByText('Your blood pressure is higher than normal today.')).toBeNull();
    expect(screen.queryByRole('tab')).toBeNull();

    act(() => {
      emitConnectivity(true);
    });
    await expectState('explanation');
    expect(screen.getByText('Your blood pressure is higher than normal today.')).toBeVisible();
    expect(loads).toBe(2);
    expect(getExplanation).toHaveBeenCalledTimes(2);
  });
});

describe('Consultation Chat language switching (FEAT-007, C-018, C-019)', () => {
  async function openLanguagePicker(
    user: ReturnType<typeof userEvent.setup>,
    current: string,
  ) {
    await user.click(
      screen.getByRole('button', {
        name: `Choose explanation language, current: ${current}`,
      }),
    );
    return screen.getByRole('dialog', { name: 'Choose explanation language' });
  }

  function readyApi(overrides: Parameters<typeof defaultApi>[0] = {}) {
    return defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
      getExplanation: async () => ({ explanation, statements: explanationStatements }),
      ...overrides,
    });
  }

  it('opens the picker with five languages, the current one selected and disabled, and no request', async () => {
    const { api, translateExplanation } = readyApi();
    const user = userEvent.setup();
    renderScreen(api);
    await expectState('explanation');

    const dialog = await openLanguagePicker(user, 'English (Nigeria)');

    const radios = within(dialog).getAllByRole('radio');
    expect(radios).toHaveLength(5);
    const current = within(dialog).getByRole('radio', { name: 'English (Nigeria)' });
    expect(current).toBeChecked();
    expect(current).toBeDisabled();
    expect(within(dialog).getByText('Current')).toBeVisible();
    expect(within(dialog).getByRole('button', { name: 'Apply language' })).toBeDisabled();
    expect(within(dialog).getByText('You can listen to the explanation in English (Nigeria).')).toBeVisible();
    expect(translateExplanation).not.toHaveBeenCalled();

    await user.click(within(dialog).getByRole('radio', { name: 'Yoruba' }));
    expect(
      within(dialog).getByText('Audio is not available in Yoruba. You can listen in English.'),
    ).toBeVisible();
    expect(within(dialog).getByRole('button', { name: 'Apply language' })).toBeEnabled();
    expect(translateExplanation).not.toHaveBeenCalled();

    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('dialog', { name: 'Choose explanation language' })).toBeNull();
    expect(translateExplanation).not.toHaveBeenCalled();
  });

  it('keeps the current explanation while translating, then shows translated headings, statements, quote translation, and the audio-unavailable notice', async () => {
    const pending = deferred<Awaited<ReturnType<ConsultationChatApi['translateExplanation']>>>();
    const { api, translateExplanation } = readyApi({
      translateExplanation: async () => pending.promise,
    });
    const user = userEvent.setup();
    renderScreen(api);
    await expectState('explanation');
    expect(screen.queryByText('Audio is not available in Yoruba.')).toBeNull();

    const dialog = await openLanguagePicker(user, 'English (Nigeria)');
    await user.click(within(dialog).getByRole('radio', { name: 'Yoruba' }));
    await user.click(within(dialog).getByRole('button', { name: 'Apply language' }));

    expect(translateExplanation).toHaveBeenCalledTimes(1);
    expect(translateExplanation).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({ accessToken: 'signed-token', sessionKey: 'session-key-1' }),
      { language: 'yo' },
      expect.anything(),
    );
    expect(screen.queryByRole('dialog', { name: 'Choose explanation language' })).toBeNull();
    expect(screen.getByText('Translating your explanation into Yoruba…')).toBeVisible();
    expect(screen.getByText('Your blood pressure is higher than normal today.')).toBeVisible();

    pending.resolve({ explanation: yorubaExplanation, statements: yorubaStatements });

    await waitFor(() =>
      expect(screen.getByText('Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.')).toBeVisible(),
    );
    expect(screen.queryByText('Your blood pressure is higher than normal today.')).toBeNull();
    expect(screen.queryByText('Translating your explanation into Yoruba…')).toBeNull();

    const headings = Array.from(
      document.querySelectorAll('[data-explanation="ready"] h3'),
    ).map((heading) => heading.textContent);
    expect(headings).toContain('Ipò ìlera');
    expect(headings).toContain('Oògùn');
    expect(screen.getByText('Amlodipine 5 mg - mu oogun kan lẹhin ounjẹ owurọ.')).toBeVisible();

    const citationButton = document.querySelector(
      '[data-explanation-citation="citation-yo-medicine"]',
    ) as HTMLButtonElement;
    expect(within(citationButton).getByText('Take one tablet after breakfast.')).toBeVisible();
    expect(within(citationButton).getByText('Ìtumọ̀')).toBeVisible();
    expect(within(citationButton).getByText('Yoruba quote translation.')).toBeVisible();

    expect(screen.getByText('Audio is not available in Yoruba.')).toBeVisible();
    expect(screen.getByText('You can listen in English instead.')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Listen in Yoruba' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Play explanation audio' })).toBeEnabled();
    expect(
      screen.getByRole('button', { name: 'Choose explanation language, current: Yoruba' }),
    ).toBeVisible();
  });

  it('shows the original quote and its translation together in evidence after switching', async () => {
    const { api } = readyApi({
      translateExplanation: async () => ({
        explanation: yorubaExplanation,
        statements: yorubaStatements,
      }),
    });
    const user = userEvent.setup();
    renderScreen(api);
    await expectState('explanation');

    const dialog = await openLanguagePicker(user, 'English (Nigeria)');
    await user.click(within(dialog).getByRole('radio', { name: 'Yoruba' }));
    await user.click(within(dialog).getByRole('button', { name: 'Apply language' }));
    await waitFor(() =>
      expect(screen.getByText('Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.')).toBeVisible(),
    );

    await user.click(
      document.querySelector(
        '[data-explanation-citation="citation-yo-medicine"]',
      ) as HTMLButtonElement,
    );
    const evidence = screen.getByRole('dialog', { name: 'Source in transcript' });
    expect(within(evidence).getByText('Take one tablet after breakfast.')).toBeVisible();
    expect(within(evidence).getByText('Ìtumọ̀')).toBeVisible();
    expect(within(evidence).getByText('Yoruba quote translation.')).toBeVisible();
  });

  it('keeps the English explanation on a 502 and retries the same language from the notice', async () => {
    let attempts = 0;
    const { api, translateExplanation } = readyApi({
      translateExplanation: async () => {
        attempts += 1;
        if (attempts === 1) {
          throw httpError(502, 'Translation provider failed.', true);
        }
        return { explanation: yorubaExplanation, statements: yorubaStatements };
      },
    });
    const user = userEvent.setup();
    renderScreen(api);
    await expectState('explanation');

    const dialog = await openLanguagePicker(user, 'English (Nigeria)');
    await user.click(within(dialog).getByRole('radio', { name: 'Yoruba' }));
    await user.click(within(dialog).getByRole('button', { name: 'Apply language' }));

    expect(
      await screen.findByText(
        "We couldn't translate the explanation into Yoruba. Your explanation stays in English (Nigeria).",
      ),
    ).toBeVisible();
    expect(screen.getByText('Translation failed')).toBeVisible();
    expect(screen.getByText('Your blood pressure is higher than normal today.')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Listen in Yoruba' })).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Retry translation' }));

    await waitFor(() =>
      expect(screen.getByText('Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.')).toBeVisible(),
    );
    expect(screen.queryByText('Translation failed')).toBeNull();
    expect(translateExplanation).toHaveBeenCalledTimes(2);
    expect(translateExplanation).toHaveBeenLastCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({ accessToken: 'signed-token', sessionKey: 'session-key-1' }),
      { language: 'yo' },
      expect.anything(),
    );
  });

  it('keeps the current explanation with a retry notice on a network failure', async () => {
    const { api } = readyApi({
      translateExplanation: async () => {
        throw new ApiError({ kind: 'network', message: 'Network unavailable.' });
      },
    });
    const user = userEvent.setup();
    renderScreen(api);
    await expectState('explanation');

    const dialog = await openLanguagePicker(user, 'English (Nigeria)');
    await user.click(within(dialog).getByRole('radio', { name: 'Hausa' }));
    await user.click(within(dialog).getByRole('button', { name: 'Apply language' }));

    expect(
      await screen.findByText(
        "We couldn't translate the explanation into Hausa. Your explanation stays in English (Nigeria).",
      ),
    ).toBeVisible();
    expect(document.querySelector('main')?.getAttribute('data-translation-state')).toBe('failed');
    await expectState('explanation');
    expect(screen.getByText('Your blood pressure is higher than normal today.')).toBeVisible();

    await user.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(screen.queryByText('Translation failed')).toBeNull();
    expect(document.querySelector('main')?.getAttribute('data-translation-state')).toBe('idle');
  });

  it('switches back to English without a translation request', async () => {
    const { api, translateExplanation, getExplanation } = readyApi({
      translateExplanation: async () => ({
        explanation: yorubaExplanation,
        statements: yorubaStatements,
      }),
    });
    const user = userEvent.setup();
    renderScreen(api);
    await expectState('explanation');

    let dialog = await openLanguagePicker(user, 'English (Nigeria)');
    await user.click(within(dialog).getByRole('radio', { name: 'Yoruba' }));
    await user.click(within(dialog).getByRole('button', { name: 'Apply language' }));
    await waitFor(() =>
      expect(screen.getByText('Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.')).toBeVisible(),
    );
    expect(translateExplanation).toHaveBeenCalledTimes(1);

    dialog = await openLanguagePicker(user, 'Yoruba');
    expect(within(dialog).getByRole('radio', { name: 'Yoruba' })).toBeDisabled();
    expect(within(dialog).getByRole('radio', { name: 'English (Nigeria)' })).toBeEnabled();
    await user.click(within(dialog).getByRole('radio', { name: 'English (Nigeria)' }));
    await user.click(within(dialog).getByRole('button', { name: 'Apply language' }));

    await waitFor(() =>
      expect(screen.getByText('Your blood pressure is higher than normal today.')).toBeVisible(),
    );
    expect(translateExplanation).toHaveBeenCalledTimes(1);
    expect(getExplanation).toHaveBeenCalledTimes(1);
    expect(screen.queryByText('Audio is not available in Yoruba.')).toBeNull();
  });
});


describe('Consultation Chat explanation audio (FEAT-008, C-021)', () => {
  function audioReadyApi(overrides: Parameters<typeof defaultApi>[0] = {}) {
    return defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
      getExplanation: async () => ({ explanation, statements: explanationStatements }),
      ...overrides,
    });
  }

  function trackingAudioFactory(audios: FakeAudio[]) {
    return vi.fn((src: string) => {
      const audio = new FakeAudio(src);
      audio.play.mockImplementation(async () => {
        audio.paused = false;
      });
      audios.push(audio);
      return audio as unknown as HTMLAudioElement;
    });
  }

  it('does not fetch or play before a tap, then plays with highlight, pause/resume, and replay', async () => {
    const audios: FakeAudio[] = [];
    const { api, getExplanationAudio } = audioReadyApi();
    const user = userEvent.setup();
    renderScreen(api, { audioFactory: trackingAudioFactory(audios) });
    await expectState('explanation');

    expect(getExplanationAudio).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'Pause explanation audio' })).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Play explanation audio' }));
    expect(await screen.findByRole('button', { name: 'Pause explanation audio' })).toBeVisible();
    expect(getExplanationAudio).toHaveBeenCalledTimes(1);
    expect(getExplanationAudio).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({ accessToken: 'signed-token' }),
      { language: 'en-NG', part: 0 },
      expect.anything(),
    );
    expect(audios).toHaveLength(1);

    expect(document.querySelector('mark')?.textContent).toContain('blood pressure');
    act(() => {
      audios[0].currentTime = 15;
      audios[0].emit('timeupdate');
    });
    await waitFor(() =>
      expect(document.querySelector('mark')?.textContent).toContain('tablet'),
    );

    await user.click(screen.getByRole('button', { name: 'Pause explanation audio' }));
    expect(audios[0].pause).toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Play explanation audio' })).toBeVisible();

    await user.click(screen.getByRole('button', { name: 'Play explanation audio' }));
    expect(await screen.findByRole('button', { name: 'Pause explanation audio' })).toBeVisible();
    expect(getExplanationAudio).toHaveBeenCalledTimes(1);

    audios[0].currentTime = 20;
    await user.click(screen.getByRole('button', { name: 'Replay explanation audio' }));
    expect(await screen.findByRole('button', { name: 'Pause explanation audio' })).toBeVisible();
    expect(audios[0].currentTime).toBe(0);
    expect(getExplanationAudio).toHaveBeenCalledTimes(1);
  });

  it('queues the next part before the current one ends and continues in order', async () => {
    const audios: FakeAudio[] = [];
    const getExplanationAudio = vi.fn(
      async (_id: string, _auth: unknown, input: { part?: number }) => {
        const part = input.part ?? 0;
        return {
          blob: new Blob(['mp3'], { type: 'audio/mpeg' }),
          mimeType: 'audio/mpeg' as const,
          durationSeconds: 10,
          partIndex: part,
          partCount: 2,
        };
      },
    );
    const { api } = audioReadyApi({ getExplanationAudio });
    const user = userEvent.setup();
    renderScreen(api, { audioFactory: trackingAudioFactory(audios) });
    await expectState('explanation');

    await user.click(screen.getByRole('button', { name: 'Play explanation audio' }));
    expect(await screen.findByRole('button', { name: 'Pause explanation audio' })).toBeVisible();
    await waitFor(() => expect(getExplanationAudio).toHaveBeenCalledTimes(2));
    expect(getExplanationAudio.mock.calls[1][2]).toEqual({ language: 'en-NG', part: 1 });

    act(() => {
      audios[0].emit('ended');
    });
    await waitFor(() => expect(audios).toHaveLength(2));
    expect(audios[1].play).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(document.querySelector('mark')?.textContent).toContain('Return right away'),
    );
    expect(
      (screen.getByRole('progressbar') as HTMLProgressElement).value,
    ).toBe(50);
  });

  it('keeps the text and offers retry when audio generation fails with 502', async () => {
    const audios: FakeAudio[] = [];
    const getExplanationAudio = vi
      .fn()
      .mockRejectedValueOnce(
        new ApiError({ kind: 'http', status: 502, code: 'provider_unavailable', message: 'failed', retryable: true }),
      )
      .mockResolvedValue({
        blob: new Blob(['mp3'], { type: 'audio/mpeg' }),
        mimeType: 'audio/mpeg' as const,
        durationSeconds: 30,
        partIndex: 0,
        partCount: 1,
      });
    const { api } = audioReadyApi({ getExplanationAudio });
    const user = userEvent.setup();
    renderScreen(api, { audioFactory: trackingAudioFactory(audios) });
    await expectState('explanation');

    await user.click(screen.getByRole('button', { name: 'Play explanation audio' }));
    expect(
      await screen.findByText("We couldn't generate the audio. Your explanation stays here."),
    ).toBeVisible();
    expect(screen.getByText('Your blood pressure is higher than normal today.')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Pause explanation audio' })).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Retry audio' }));
    expect(await screen.findByRole('button', { name: 'Pause explanation audio' })).toBeVisible();
    expect(getExplanationAudio).toHaveBeenCalledTimes(2);
  });

  it('leaves the play control visible when the device blocks playback', async () => {
    const audios: FakeAudio[] = [];
    const { api } = audioReadyApi();
    const user = userEvent.setup();
    const factory = vi.fn((src: string) => {
      const audio = new FakeAudio(src);
      audio.play
        .mockRejectedValueOnce(new DOMException('blocked', 'NotAllowedError'))
        .mockImplementation(async () => {
          audio.paused = false;
        });
      audios.push(audio);
      return audio as unknown as HTMLAudioElement;
    });
    renderScreen(api, { audioFactory: factory });
    await expectState('explanation');

    await user.click(screen.getByRole('button', { name: 'Play explanation audio' }));
    expect(await screen.findByText('Audio is ready. Tap play to listen.')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Pause explanation audio' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Play explanation audio' })).toBeVisible();

    await user.click(screen.getByRole('button', { name: 'Play explanation audio' }));
    expect(await screen.findByRole('button', { name: 'Pause explanation audio' })).toBeVisible();
  });

  it('does not claim audio played when the element is muted', async () => {
    const audios: FakeAudio[] = [];
    const { api } = audioReadyApi();
    const user = userEvent.setup();
    const factory = vi.fn((src: string) => {
      const audio = new FakeAudio(src);
      audio.muted = true;
      audio.play.mockImplementation(async () => {
        audio.paused = false;
      });
      audios.push(audio);
      return audio as unknown as HTMLAudioElement;
    });
    renderScreen(api, { audioFactory: factory });
    await expectState('explanation');

    await user.click(screen.getByRole('button', { name: 'Play explanation audio' }));
    expect(await screen.findByText('Audio is ready. Tap play to listen.')).toBeVisible();
    expect(audios[0].pause).toHaveBeenCalled();
    expect(screen.queryByText('Playing audio')).toBeNull();
  });

  it('offers English audio that plays en-NG for a language without a voice', async () => {
    const audios: FakeAudio[] = [];
    const { api, getExplanationAudio } = audioReadyApi({
      translateExplanation: async () => ({
        explanation: yorubaExplanation,
        statements: yorubaStatements,
      }),
    });
    const user = userEvent.setup();
    renderScreen(api, { audioFactory: trackingAudioFactory(audios) });
    await expectState('explanation');

    await user.click(
      screen.getByRole('button', { name: 'Choose explanation language, current: English (Nigeria)' }),
    );
    const dialog = screen.getByRole('dialog', { name: 'Choose explanation language' });
    await user.click(within(dialog).getByRole('radio', { name: 'Yoruba' }));
    await user.click(within(dialog).getByRole('button', { name: 'Apply language' }));
    await waitFor(() =>
      expect(screen.getByText('Audio is not available in Yoruba.')).toBeVisible(),
    );

    await user.click(screen.getByRole('button', { name: 'Play explanation audio' }));
    expect(await screen.findByRole('button', { name: 'Pause explanation audio' })).toBeVisible();
    expect(getExplanationAudio).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.anything(),
      { language: 'en-NG', part: 0 },
      expect.anything(),
    );
  });

  it('stops playback when the language changes during playback', async () => {
    const audios: FakeAudio[] = [];
    const { api } = audioReadyApi({
      translateExplanation: async () => ({
        explanation: yorubaExplanation,
        statements: yorubaStatements,
      }),
    });
    const user = userEvent.setup();
    renderScreen(api, { audioFactory: trackingAudioFactory(audios) });
    await expectState('explanation');

    await user.click(screen.getByRole('button', { name: 'Play explanation audio' }));
    expect(await screen.findByRole('button', { name: 'Pause explanation audio' })).toBeVisible();

    await user.click(
      screen.getByRole('button', { name: 'Choose explanation language, current: English (Nigeria)' }),
    );
    const dialog = screen.getByRole('dialog', { name: 'Choose explanation language' });
    await user.click(within(dialog).getByRole('radio', { name: 'Yoruba' }));
    await user.click(within(dialog).getByRole('button', { name: 'Apply language' }));

    await waitFor(() =>
      expect(screen.getByText('Audio is not available in Yoruba.')).toBeVisible(),
    );
    expect(audios[0].pause).toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'Pause explanation audio' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Play explanation audio' })).toBeVisible();
  });

  it('shows the unavailable state without retry when the voice is missing', async () => {
    const getExplanationAudio = vi.fn(async () => {
      throw new ApiError({
        kind: 'http',
        status: 422,
        code: 'audio_unavailable',
        message: 'no voice',
        retryable: false,
      });
    });
    const { api } = audioReadyApi({ getExplanationAudio });
    const user = userEvent.setup();
    renderScreen(api);
    await expectState('explanation');

    await user.click(screen.getByRole('button', { name: 'Play explanation audio' }));
    expect(
      await screen.findByText('Audio is not available in English (Nigeria).'),
    ).toBeVisible();
    expect(screen.getByRole('button', { name: 'Play explanation audio' })).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Retry audio' })).toBeNull();
  });
});
describe('Consultation Chat preferred language and autoplay from preferences (FEAT-012, C-002, C-003)', () => {
  beforeEach(() => {
    seedFlow();
  });

  function renderWithPreferences(
    api: ConsultationChatApi,
    values: PreferencesContextValue['values'],
    options: { audioFactory?: (src: string) => HTMLAudioElement } = {},
  ) {
    const contextValue: PreferencesContextValue = {
      status: 'ready',
      values,
      savedPreference: null,
      reload: vi.fn(),
    };
    return render(
      <PreferencesContext.Provider value={contextValue}>
        <ConsultationChatScreen
          consultationId={CONSULTATION_ID}
          api={api}
          pollIntervalMs={5}
          audioFactory={options.audioFactory}
          createObjectUrl={() => 'blob:transcript-audio'}
        />
      </PreferencesContext.Provider>,
    );
  }

  function preferenceReadyApi(overrides: Parameters<typeof defaultApi>[0] = {}) {
    return defaultApi({
      getVisitSummary: async () => ({ summary, items: richSummaryItems }),
      getExplanation: async () => ({ explanation, statements: explanationStatements }),
      ...overrides,
    });
  }

  it('opens the explanation in the preferred language for a new consultation', async () => {
    const { api, translateExplanation } = preferenceReadyApi({
      translateExplanation: async () => ({
        explanation: yorubaExplanation,
        statements: yorubaStatements,
      }),
    });

    renderWithPreferences(api, {
      language: 'yo',
      textSize: 'default',
      highContrast: false,
      autoplay: false,
      reduceMotion: false,
    });

    await waitFor(() =>
      expect(screen.getByText('Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.')).toBeVisible(),
    );
    expect(translateExplanation).toHaveBeenCalledTimes(1);
    expect(translateExplanation).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({ accessToken: 'signed-token' }),
      { language: 'yo' },
      expect.anything(),
    );
  });

  it('autoplays explanation audio when the preference is on and the language has a voice', async () => {
    const audios: FakeAudio[] = [];
    const audioFactory = vi.fn((src: string) => {
      const audio = new FakeAudio(src);
      audios.push(audio);
      return audio as unknown as HTMLAudioElement;
    });
    const { api, getExplanationAudio } = preferenceReadyApi();

    renderWithPreferences(
      api,
      {
        language: 'en-NG',
        textSize: 'default',
        highContrast: false,
        autoplay: true,
        reduceMotion: false,
      },
      { audioFactory },
    );

    await expectState('explanation');
    expect(
      await screen.findByRole('button', { name: 'Pause explanation audio' }),
    ).toBeVisible();
    expect(getExplanationAudio).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({ accessToken: 'signed-token' }),
      { language: 'en-NG', part: 0 },
      expect.anything(),
    );
    expect(audios[0].play).toHaveBeenCalled();
  });

  it('does not autoplay when the preferred language has no audio voice', async () => {
    const { api, getExplanationAudio } = preferenceReadyApi({
      translateExplanation: async () => ({
        explanation: yorubaExplanation,
        statements: yorubaStatements,
      }),
    });

    renderWithPreferences(api, {
      language: 'yo',
      textSize: 'default',
      highContrast: false,
      autoplay: true,
      reduceMotion: false,
    });

    await waitFor(() =>
      expect(screen.getByText('Ẹ̀jẹ̀ ọ̀wọ́ rẹ ga ju bí ó ṣe yẹ lọ lónìí.')).toBeVisible(),
    );
    expect(getExplanationAudio).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Play explanation audio' })).toBeEnabled();
    expect(screen.getByText('Audio is not available in Yoruba.')).toBeVisible();
  });

  it('falls back to the play control when the browser blocks autoplay', async () => {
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
    const { api } = preferenceReadyApi();
    const user = userEvent.setup();

    renderWithPreferences(
      api,
      {
        language: 'en-NG',
        textSize: 'default',
        highContrast: false,
        autoplay: true,
        reduceMotion: false,
      },
      { audioFactory },
    );

    await expectState('explanation');
    expect(
      await screen.findByText('Audio is ready. Tap play to listen.'),
    ).toBeVisible();
    const playButton = screen.getByRole('button', { name: 'Play explanation audio' });
    expect(playButton).toBeEnabled();

    await user.click(playButton);
    expect(
      await screen.findByRole('button', { name: 'Pause explanation audio' }),
    ).toBeVisible();
  });
});
