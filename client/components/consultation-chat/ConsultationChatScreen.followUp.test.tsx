import type { AnchorHTMLAttributes, ReactNode } from 'react';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/lib/api/client';
import type {
  AskFollowUpResponse,
  ClientRecording,
  Consultation,
  Explanation,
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
  FOLLOW_UP_LOAD_ERROR,
  FOLLOW_UP_OFFLINE_ERROR,
  FOLLOW_UP_PROVIDER_ERROR,
  FOLLOW_UP_RATE_LIMIT_ERROR,
  FOLLOW_UP_SEND_LABEL,
} from '@/lib/follow_up/followUpCopy';
import { EMERGENCY_DISMISSED_STORAGE_KEY } from '@/lib/follow_up/followUpStorage';
import { loadConsultationFlow, saveConsultationFlow } from '@/lib/session/consultationFlow';
import { SESSION_KEY_STORAGE_KEY } from '@/lib/session/sessionKey';
import {
  ConsultationChatScreen,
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
    RiveComponent: (props: Record<string, unknown>) => <div data-testid="rive-motion" {...props} />,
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
];

const summary: VisitSummary = {
  id: 'summary-1',
  consultationId: CONSULTATION_ID,
  status: 'ready',
  createdAt: '2026-12-14T10:06:00Z',
  updatedAt: '2026-12-14T10:06:00Z',
};

const summaryItems: VisitSummaryItem[] = [
  {
    id: 'medicine-1',
    summaryId: summary.id,
    section: 'medicines',
    text: 'Amlodipine 5 mg',
    position: 0,
    flags: [],
    genericName: 'Amlodipine',
    createdAt: '2026-12-14T10:06:00Z',
    sources: [
      {
        id: 'source-1',
        summaryItemId: 'medicine-1',
        segmentId: 'seg-1',
        quote: 'Take one tablet after breakfast.',
      },
    ],
  },
];

const explanation: Explanation = {
  id: 'explanation-1',
  consultationId: CONSULTATION_ID,
  language: 'en-NG',
  status: 'ready',
  createdAt: '2026-12-14T10:07:00Z',
  updatedAt: '2026-12-14T10:07:30Z',
};

const explanationStatements: ExplanationStatementWithCitations[] = [
  {
    id: 'statement-1',
    explanationId: explanation.id,
    section: 'medicines',
    text: 'Take one tablet after breakfast.',
    position: 0,
    createdAt: '2026-12-14T10:07:30Z',
    citations: [
      {
        id: 'explanation-citation-1',
        statementId: 'statement-1',
        segmentId: 'seg-1',
        medicineReferenceId: null,
        referenceField: null,
        quote: 'Take one tablet after breakfast.',
        quoteTranslation: null,
        quoteLanguage: 'en-NG',
        createdAt: '2026-12-14T10:07:30Z',
        quoteStartSeconds: 42,
      },
    ],
  },
];

function message(
  id: string,
  role: Message['role'],
  kind: Message['kind'],
  overrides: Partial<Message> = {},
): Message {
  const base: Message = {
    id,
    consultationId: CONSULTATION_ID,
    role,
    kind,
    text: 'Question text',
    language: 'en-NG',
    classification: null,
    reason: null,
    nextStep: null,
    createdAt: '2026-12-17T10:00:00Z',
  };
  return { ...base, ...overrides };
}

function patientMessage(id = 'msg-q', overrides: Partial<Message> = {}): Message {
  return message(id, 'patient', 'question', {
    text: 'When should I take it?',
    createdAt: '2026-12-17T10:00:00Z',
    ...overrides,
  });
}

function answerReply(id = 'msg-a', overrides: Partial<Message> = {}): Message {
  return message(id, 'agent', 'answer', {
    text: 'Take one tablet after breakfast.',
    classification: 'answerable',
    reason: 'Answered from this visit.',
    createdAt: '2026-12-17T10:00:01Z',
    ...overrides,
  });
}

function citation(
  id: string,
  messageId: string,
  overrides: Partial<MessageCitation> = {},
): MessageCitation {
  return {
    id,
    messageId,
    segmentId: 'seg-1',
    medicineReferenceId: null,
    referenceField: null,
    quote: 'Take one tablet after breakfast.',
    quoteTranslation: null,
    quoteLanguage: 'en-NG',
    createdAt: '2026-12-17T10:00:01Z',
    quoteStartSeconds: 42,
    ...overrides,
  };
}

function withCitations(
  value: Message,
  citations: MessageCitation[] = [],
): MessageWithCitations {
  return { ...value, citations };
}

function httpError(status: number, messageText = 'error', retryable = false): ApiError {
  return new ApiError({
    kind: 'http',
    status,
    code: `status_${status}`,
    message: messageText,
    retryable,
    correlationId: 'corr-server',
  });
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
}

function seedFlow(): void {
  saveConsultationFlow({ consultationId: CONSULTATION_ID, accessToken: 'signed-token' });
  localStorage.setItem(SESSION_KEY_STORAGE_KEY, 'session-key-1');
}

function defaultApi(overrides: Partial<Record<keyof ConsultationChatApi, unknown>> = {}) {
  const getConsultation = vi.fn(
    (overrides.getConsultation as ConsultationChatApi['getConsultation']) ??
      (async () => consultation),
  );
  const getRecordingStatus = vi.fn(
    (overrides.getRecordingStatus as ConsultationChatApi['getRecordingStatus']) ??
      (async () => ({ recording })),
  );
  const getTranscript = vi.fn(
    (overrides.getTranscript as ConsultationChatApi['getTranscript']) ??
      (async () => ({ segments })),
  );
  const retryTranscription = vi.fn(async () => ({ ...consultation, status: 'processing' as const }));
  const deleteConsultation = vi.fn(async () => ({ ...consultation, status: 'deleted' as const }));
  const getVisitSummary = vi.fn(
    (overrides.getVisitSummary as ConsultationChatApi['getVisitSummary']) ??
      (async () => ({ summary, items: summaryItems })),
  );
  const retrySummary = vi.fn(async () => ({ ...consultation, status: 'processing' as const }));
  const getExplanation = vi.fn(
    (overrides.getExplanation as ConsultationChatApi['getExplanation']) ??
      (async () => ({ explanation, statements: explanationStatements })),
  );
  const retryExplanation = vi.fn(async () => ({ ...consultation, status: 'processing' as const }));
  const getConversation = vi.fn(
    (overrides.getConversation as ConsultationChatApi['getConversation']) ??
      (async () => ({ messages: [] })),
  );
  const askFollowUp = vi.fn(
    (overrides.askFollowUp as ConsultationChatApi['askFollowUp']) ??
      (async () => {
        throw new Error('askFollowUp was not stubbed');
      }),
  );
  const getRecordingAudio = vi.fn(
    (overrides.getRecordingAudio as ConsultationChatApi['getRecordingAudio']) ??
      (async () => ({
        status: 200 as const,
        blob: new Blob(['audio'], { type: 'audio/webm' }),
        mimeType: 'audio/webm' as const,
        acceptRanges: 'bytes',
        contentRange: null,
      })),
  );
  const translateExplanation = vi.fn(async () => {
    throw new Error('translateExplanation was not stubbed');
  });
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
    getConversation,
    askFollowUp,
    getRecordingAudio,
  } as unknown as ConsultationChatApi;
  return {
    api,
    getConsultation,
    getConversation,
    askFollowUp,
    translateExplanation,
    getRecordingAudio,
  };
}

function renderScreen(
  api: ConsultationChatApi,
  options: { audioFactory?: (src: string) => HTMLAudioElement } = {},
) {
  return render(
    <ConsultationChatScreen
      consultationId={CONSULTATION_ID}
      api={api}
      pollIntervalMs={5}
      audioFactory={options.audioFactory}
      createObjectUrl={() => 'blob:transcript-audio'}
      revokeObjectUrl={vi.fn()}
    />,
  );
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
  sessionStorage.clear();
  saveConsultationFlow({ consultationId: CONSULTATION_ID, accessToken: 'signed-token' });
});

afterEach(() => {
  vi.restoreAllMocks();
  sessionStorage.clear();
});

describe('Consultation Chat follow-up conversation (FEAT-006, C-022, C-023)', () => {
  it('renders the empty hint, sends a question, and shows ordered answer citations and evidence', async () => {
    const audios: FakeAudio[] = [];
    const audioFactory = vi.fn((src: string) => {
      const audio = new FakeAudio(src);
      audios.push(audio);
      return audio as unknown as HTMLAudioElement;
    });
    const reply = answerReply();
    const transcript = citation('msg-cit-transcript', reply.id);
    const reference = citation('msg-cit-reference', reply.id, {
      segmentId: null,
      medicineReferenceId: 'ref-1',
      referenceField: 'uses',
      quote: 'Take with food.',
      quoteLanguage: null,
      quoteStartSeconds: null,
    });
    const askDeferred = deferred<AskFollowUpResponse>();
    const { api, getConversation, askFollowUp, getRecordingAudio } = defaultApi({
      getConversation: async () => ({ messages: [] }),
      askFollowUp: async () => askDeferred.promise,
    });
    const user = userEvent.setup();
    renderScreen(api, { audioFactory });

    await waitFor(() =>
      expect(screen.getByText(FOLLOW_UP_EMPTY_HINT)).toBeVisible(),
    );
    expect(getConversation).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({
        auth: expect.objectContaining({
          accessToken: 'signed-token',
          sessionKey: 'session-key-1',
        }),
      }),
    );

    const input = screen.getByRole('textbox', { name: 'Ask a question about your visit' });
    expect(input).toHaveAttribute('placeholder', 'Ask about this visit');
    const send = screen.getByRole('button', { name: FOLLOW_UP_SEND_LABEL });
    expect(send).toBeDisabled();
    await user.type(input, 'When should I take it?');
    expect(send).toBeEnabled();
    await user.click(send);

    await waitFor(() => expect(askFollowUp).toHaveBeenCalledTimes(1));
    const firstCall = askFollowUp.mock.calls[0] as unknown as [
      string,
      unknown,
      { text: string; language: string; requestToken: string },
      { signal: AbortSignal },
    ];
    expect(firstCall[0]).toBe(CONSULTATION_ID);
    expect(firstCall[2]).toMatchObject({
      text: 'When should I take it?',
      language: 'en-NG',
    });
    expect(firstCall[2].requestToken.length).toBeGreaterThan(0);
    expect(firstCall[2].requestToken.length).toBeLessThanOrEqual(128);
    expect(firstCall[3].signal).toBeInstanceOf(AbortSignal);

    const pending = document.querySelector('[data-pending-question="true"]') as HTMLElement;
    expect(pending).toHaveTextContent('When should I take it?');
    expect(pending).toHaveTextContent('Sending…');
    expect(input).toBeDisabled();
    expect(send).toBeDisabled();

    await act(async () => {
      askDeferred.resolve({
        patientMessage: patientMessage(),
        reply,
        citations: [transcript, reference],
      });
      await askDeferred.promise;
    });

    await waitFor(() =>
      expect(document.querySelector('[data-pending-question]')).toBeNull(),
    );
    const messageItems = Array.from(
      document.querySelectorAll('[data-message-id]'),
    ) as HTMLElement[];
    expect(messageItems.map((item) => item.dataset.messageId)).toEqual([
      'msg-q',
      'msg-a',
    ]);
    expect(messageItems[0]).toHaveAttribute('data-message-role', 'patient');
    expect(messageItems[1]).toHaveAttribute('data-message-kind', 'answer');
    expect(screen.getByText('Answered from this visit.')).toBeVisible();

    const transcriptButton = document.querySelector(
      '[data-message-citation="msg-cit-transcript"]',
    ) as HTMLButtonElement;
    await user.click(transcriptButton);
    const dialog = screen.getByRole('dialog', { name: 'Source in transcript' });
    expect(within(dialog).getByText('Take one tablet after breakfast.')).toBeVisible();
    expect(within(dialog).getByText('00:42')).toBeVisible();
    await user.click(within(dialog).getByRole('button', { name: 'Play segment (00:42)' }));
    await waitFor(() => expect(within(dialog).getByText('Playing from 00:42')).toBeVisible());
    expect(getRecordingAudio).toHaveBeenCalledTimes(1);
    expect(audios[0].currentTime).toBe(42);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();

    await user.click(
      document.querySelector('[data-message-citation="msg-cit-reference"]') as HTMLButtonElement,
    );
    const referenceDialog = screen.getByRole('dialog', {
      name: 'General medicine information',
    });
    expect(within(referenceDialog).getByText('Take with food.')).toBeVisible();
    expect(within(referenceDialog).getByText('How to use this medicine')).toBeVisible();
    expect(within(referenceDialog).queryByRole('button', { name: /Play segment/ })).toBeNull();
    expect(within(referenceDialog).queryByText(/Audio expired/)).toBeNull();
    expect(getRecordingAudio).toHaveBeenCalledTimes(1);
  });

  it('keeps the pending question with Try again and retries with the same request token', async () => {
    const reply = answerReply();
    const transcript = citation('msg-cit-1', reply.id);
    const response: AskFollowUpResponse = {
      patientMessage: patientMessage(),
      reply,
      citations: [transcript],
    };
    const askFollowUp = vi
      .fn()
      .mockRejectedValueOnce(httpError(502, 'Provider failed.', true))
      .mockResolvedValueOnce(response);
    const { api } = defaultApi({ askFollowUp });
    const user = userEvent.setup();
    renderScreen(api);

    const input = await screen.findByRole('textbox', {
      name: 'Ask a question about your visit',
    });
    await user.type(input, 'When should I take it?');
    await user.click(screen.getByRole('button', { name: FOLLOW_UP_SEND_LABEL }));

    await waitFor(() => expect(screen.getByText(FOLLOW_UP_PROVIDER_ERROR)).toBeVisible());
    expect(screen.getByText(FOLLOW_UP_PROVIDER_ERROR).closest('[role="alert"]')).not.toBeNull();
    expect(document.querySelector('[data-message-kind="answer"]')).toBeNull();
    const retryButton = screen.getByRole('button', { name: 'Try again' });
    expect(retryButton).toBeEnabled();

    await user.click(retryButton);
    await waitFor(() => expect(askFollowUp).toHaveBeenCalledTimes(2));
    const first = askFollowUp.mock.calls[0] as unknown as [string, unknown, { requestToken: string; text: string; language: string }];
    const second = askFollowUp.mock.calls[1] as unknown as [string, unknown, { requestToken: string; text: string; language: string }];
    expect(second[2].requestToken).toBe(first[2].requestToken);
    expect(second[2].text).toBe('When should I take it?');
    expect(second[2].language).toBe('en-NG');

    await waitFor(() =>
      expect(document.querySelector('[data-message-kind="answer"]')).not.toBeNull(),
    );
    expect(screen.getAllByText('When should I take it?')).toHaveLength(1);
    expect(screen.queryByText(FOLLOW_UP_PROVIDER_ERROR)).toBeNull();
  });

  it('shows the rate-limit copy and waits before retrying', async () => {
    const reply = answerReply();
    const response: AskFollowUpResponse = {
      patientMessage: patientMessage(),
      reply,
      citations: [citation('msg-cit-2', reply.id)],
    };
    const rateLimited = new ApiError({
      kind: 'http',
      status: 429,
      code: 'rate_limited',
      message: 'Too many requests.',
      retryable: true,
      retryAfterSeconds: 0.2,
    });
    const askFollowUp = vi
      .fn()
      .mockRejectedValueOnce(rateLimited)
      .mockResolvedValueOnce(response);
    const { api } = defaultApi({ askFollowUp });
    const user = userEvent.setup();
    renderScreen(api);

    const input = await screen.findByRole('textbox', {
      name: 'Ask a question about your visit',
    });
    await user.type(input, 'When should I take it?');
    await user.click(screen.getByRole('button', { name: FOLLOW_UP_SEND_LABEL }));

    await waitFor(() => expect(screen.getByText(FOLLOW_UP_RATE_LIMIT_ERROR)).toBeVisible());
    const retryButton = screen.getByRole('button', { name: 'Try again' });
    expect(retryButton).toBeDisabled();
    await waitFor(() => expect(retryButton).toBeEnabled(), { timeout: 1200 });
    await user.click(retryButton);
    await waitFor(() => expect(askFollowUp).toHaveBeenCalledTimes(2));
    const first = askFollowUp.mock.calls[0] as unknown as [string, unknown, { requestToken: string }];
    const second = askFollowUp.mock.calls[1] as unknown as [string, unknown, { requestToken: string }];
    expect(second[2].requestToken).toBe(first[2].requestToken);
    await waitFor(() =>
      expect(document.querySelector('[data-message-kind="answer"]')).not.toBeNull(),
    );
  });

  it('renders refusal, dose escalation, and pinned emergency cards with dismiss and reload persistence', async () => {
    const refusalReply = message('msg-refusal', 'agent', 'refusal', {
      text: 'I cannot tell you whether to stop or change a medicine.',
      classification: 'out_of_scope',
      reason: 'Stopping or changing a medicine can be unsafe without a clinician or pharmacist.',
      nextStep: 'Ask the clinician or pharmacist before you stop or change any medicine.',
      createdAt: '2026-12-17T10:02:01Z',
    });
    const doseReply = message('msg-dose', 'agent', 'escalation', {
      text: 'The visit did not state a dose for Amlodipine.',
      classification: 'unclear',
      reason: 'The dose was not clear in this recording.',
      nextStep: 'Check the medicine pack or ask the clinician.',
      createdAt: '2026-12-17T10:03:01Z',
    });
    const emergencyReply = message('msg-emergency', 'agent', 'emergency', {
      text: 'This could be an emergency.',
      classification: 'emergency',
      reason: 'I cannot answer this from your visit.',
      nextStep: 'Call 112 now or go to the nearest emergency department.',
      createdAt: '2026-12-17T10:04:01Z',
    });
    const doseCitation = citation('msg-cit-dose', doseReply.id, {
      quote: 'Take one tablet after breakfast.',
      quoteLanguage: 'en-NG',
    });
    const conversation: MessageWithCitations[] = [
      withCitations(patientMessage('q-1', { text: 'Can I stop my medicine?', createdAt: '2026-12-17T10:02:00Z' })),
      withCitations(refusalReply),
      withCitations(patientMessage('q-2', { text: 'How much should I take?', createdAt: '2026-12-17T10:03:00Z' })),
      withCitations(doseReply, [doseCitation]),
      withCitations(patientMessage('q-3', { text: 'I have chest pain', createdAt: '2026-12-17T10:04:00Z' })),
      withCitations(emergencyReply),
    ];
    const { api, getConversation } = defaultApi({
      getConversation: async () => ({ messages: conversation }),
    });
    const user = userEvent.setup();
    const view = renderScreen(api);

    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'Emergency help' })).toBeVisible(),
    );
    const callLink = screen.getByRole('link', { name: 'Call 112' });
    expect(callLink).toHaveAttribute('href', 'tel:112');
    expect(screen.getByText('This could be an emergency.')).toBeVisible();
    expect(screen.getByRole('heading', { name: 'Cannot answer that' })).toBeVisible();
    expect(screen.getByRole('heading', { name: 'Ask the clinician or pharmacist' })).toBeVisible();
    expect(screen.getByText('I cannot tell you whether to stop or change a medicine.')).toBeVisible();
    expect(screen.getByText('Check the medicine pack or ask the clinician.')).toBeVisible();
    expect(screen.getAllByRole('link', { name: 'Call 112' })).toHaveLength(1);

    const doseCitationButton = document.querySelector(
      '[data-message-kind="escalation"] [data-message-citation="msg-cit-dose"]',
    ) as HTMLButtonElement;
    await user.click(doseCitationButton);
    const dialog = screen.getByRole('dialog', { name: 'Source in transcript' });
    expect(within(dialog).getByText('Take one tablet after breakfast.')).toBeVisible();
    await user.keyboard('{Escape}');

    await user.click(screen.getByRole('button', { name: 'Dismiss' }));
    const compactBar = screen.getByRole('button', { name: 'Emergency help — Call 112' });
    expect(compactBar).toBeVisible();
    expect(screen.queryByRole('heading', { name: 'Emergency help' })).toBeNull();
    const stored = sessionStorage.getItem(EMERGENCY_DISMISSED_STORAGE_KEY) ?? '';
    expect(stored).toContain('msg-emergency');
    expect(stored).not.toContain('chest pain');
    expect(stored).not.toContain('This could be an emergency');
    expect(loadConsultationFlow()).toEqual({
      consultationId: CONSULTATION_ID,
      accessToken: 'signed-token',
    });

    await user.click(compactBar);
    expect(screen.getByRole('heading', { name: 'Emergency help' })).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Dismiss' }));

    view.unmount();
    renderScreen(api);
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Emergency help — Call 112' })).toBeVisible(),
    );
    expect(screen.queryByRole('heading', { name: 'Emergency help' })).toBeNull();
    expect(getConversation).toHaveBeenCalledTimes(2);
    await user.click(screen.getByRole('button', { name: 'Emergency help — Call 112' }));
    expect(screen.getByRole('heading', { name: 'Emergency help' })).toBeVisible();
    expect(sessionStorage.getItem(EMERGENCY_DISMISSED_STORAGE_KEY)).toBeNull();
  });

  it('renders persisted answers in reply language with original quotes and translations', async () => {
    const pidginRefusal = message('msg-pcm-refusal', 'agent', 'refusal', {
      text: 'I cannot tell you what condition you have. Ask the clinician.',
      language: 'pcm',
      classification: 'out_of_scope',
      reason: 'Diagnosis needs a clinician who can examine you.',
      nextStep: 'Ask the clinician about your symptoms and what they mean.',
      createdAt: '2026-12-17T10:00:01Z',
    });
    const yorubaAnswer = answerReply('msg-yo-answer', {
      text: 'Ẹ jẹ́ ìtàbẹ́lẹ̀ kan lẹ́yìn oúnjẹ àárọ̀.',
      language: 'yo',
    });
    const translated = citation('msg-cit-yo', yorubaAnswer.id, {
      quoteTranslation: 'Ẹ jẹ́ ìtàbẹ́lẹ̀ kan lẹ́yìn oúnjẹ àárọ̀.',
      quoteLanguage: 'en-NG',
    });
    const { api } = defaultApi({
      getConversation: async () => ({
        messages: [
          withCitations(patientMessage('q-pcm', { language: 'pcm', text: 'Wetin doctor talk?' })),
          withCitations(pidginRefusal),
          withCitations(
            patientMessage('q-yo', {
              text: 'Nigbati mo yẹ lati mu?',
              language: 'yo',
              createdAt: '2026-12-17T10:01:00Z',
            }),
          ),
          withCitations(yorubaAnswer, [translated]),
        ],
      }),
    });
    renderScreen(api);

    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'I no fit answer that' })).toBeVisible(),
    );
    expect(screen.queryByRole('heading', { name: 'Cannot answer that' })).toBeNull();
    const answerItem = document.querySelector(
      '[data-message-id="msg-yo-answer"]',
    ) as HTMLElement;
    expect(answerItem).toHaveTextContent('Ẹ jẹ́ ìtàbẹ́lẹ̀ kan lẹ́yìn oúnjẹ àárọ̀.');
    const citationButton = document.querySelector(
      '[data-message-citation="msg-cit-yo"]',
    ) as HTMLElement;
    expect(citationButton).toHaveTextContent('Ìtumọ̀');
    expect(citationButton).toHaveTextContent('Ẹ jẹ́ ìtàbẹ́lẹ̀ kan lẹ́yìn oúnjẹ àárọ̀.');
    expect(citationButton.querySelector('[lang="en-NG"]')).not.toBeNull();
  });

  it('recovers from a C-022 load failure and hides the composer on a consent block', async () => {
    let conversationCalls = 0;
    const { api } = defaultApi({
      getConversation: async () => {
        conversationCalls += 1;
        if (conversationCalls === 1) throw httpError(500, 'Server error.', true);
        return { messages: [] };
      },
    });
    const user = userEvent.setup();
    const view = renderScreen(api);

    await waitFor(() =>
      expect(screen.getByText(FOLLOW_UP_LOAD_ERROR)).toBeVisible(),
    );
    expect(screen.queryByRole('textbox')).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(screen.getByText(FOLLOW_UP_EMPTY_HINT)).toBeVisible());
    expect(conversationCalls).toBe(2);

    view.unmount();
    const blockedApi = defaultApi({
      getConversation: async () => {
        throw httpError(403, 'Consent required.', false);
      },
    });
    renderScreen(blockedApi.api);
    await waitFor(() =>
      expect(
        screen.getByText('Consent is needed before you can ask questions about this visit.'),
      ).toBeVisible(),
    );
    expect(screen.queryByRole('textbox')).toBeNull();
  });

  it('keeps the draft in memory and disables the composer while offline', async () => {
    const { api, askFollowUp } = defaultApi({
      getConversation: async () => ({
        messages: [
          withCitations(patientMessage()),
          withCitations(answerReply(), [citation('msg-cit-3', 'msg-a')]),
        ],
      }),
    });
    const user = userEvent.setup();
    renderScreen(api);

    await waitFor(() =>
      expect(screen.getByText('When should I take it?')).toBeVisible(),
    );
    const input = screen.getByRole('textbox', { name: 'Ask a question about your visit' });
    await user.type(input, 'My draft question');

    act(() => {
      emitConnectivity(false);
    });
    await waitFor(() =>
      expect(document.querySelector('main[data-chat-state="offline"]')).not.toBeNull(),
    );
    const offlineInput = screen.getByRole('textbox', {
      name: 'Ask a question about your visit',
    });
    expect(offlineInput).toBeDisabled();
    expect(offlineInput).toHaveValue('My draft question');
    expect(screen.getByText(FOLLOW_UP_OFFLINE_ERROR)).toBeVisible();
    expect(screen.queryByText('When should I take it?')).toBeNull();
    expect(sessionStorage.getItem('medclarity.consultationFlow')).not.toContain(
      'My draft question',
    );
    expect(askFollowUp).not.toHaveBeenCalled();

    act(() => {
      emitConnectivity(true);
    });
    await waitFor(() =>
      expect(document.querySelector('main[data-chat-state="explanation"]')).not.toBeNull(),
    );
    await waitFor(() =>
      expect(screen.getByRole('textbox', { name: 'Ask a question about your visit' })).toHaveValue(
        'My draft question',
      ),
    );
  });
});

