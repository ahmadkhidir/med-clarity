import type { AnchorHTMLAttributes, ReactNode } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type {
  ClientRecording,
  Consultation,
  Explanation,
  ExplanationStatementWithCitations,
  MedicineCheck,
  TranscriptSegment,
  VisitSummary,
  VisitSummaryItem,
} from '@/lib/api/types';
import {
  MEDICINE_CHECK_BELONGS_LABEL,
  MEDICINE_CHECK_CLOSE_LABEL,
  MEDICINE_CHECK_OPEN_LABEL,
  MEDICINE_CHECK_TITLE,
} from '@/lib/medicine_check/medicineCheckCopy';
import { saveConsultationFlow } from '@/lib/session/consultationFlow';
import { SESSION_KEY_STORAGE_KEY } from '@/lib/session/sessionKey';
import { ConsultationChatScreen, type ConsultationChatApi } from './ConsultationChatScreen';

/**
 * Screen wiring for the prescription photo flow (FEAT-010, screen
 * 04-consultation-chat): the "Add prescription photo" trigger beside the language
 * picker opens the blocking dialog, visit-medicine candidates come from the ready
 * visit summary, and closing returns to the chat.
 */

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
  RuntimeLoader: { setWasmUrl: vi.fn(), setWasmFallbackUrl: vi.fn() },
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
        id: 'expl-citation-1',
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

const mismatchCheck: MedicineCheck = {
  id: 'check-1',
  consultationId: CONSULTATION_ID,
  belongsToConsultation: false,
  photoObjectKey: null,
  medicineName: 'Metformin',
  strength: '500 mg',
  printedDose: '1 tablet twice daily with meals',
  confidence: 0.9,
  status: 'mismatch',
  medicineReferenceId: null,
  uploadedAt: '2026-12-17T10:00:00Z',
  expiresAt: '2026-12-18T10:00:00Z',
  confirmedAt: null,
};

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
  private listeners = new Map<string, Set<(event: Event) => void>>();
  constructor(src: string) {
    this.src = src;
  }
  addEventListener(type: string, listener: (event: Event) => void): void {
    const set = this.listeners.get(type) ?? new Set();
    set.add(listener);
    this.listeners.set(type, set);
  }
  removeEventListener(type: string, listener: (event: Event) => void): void {
    this.listeners.get(type)?.delete(listener);
  }
}

function makeApi(listMedicineChecks: ConsultationChatApi['listMedicineChecks']) {
  const unused = vi.fn(async () => {
    throw new Error('not stubbed');
  });
  const api = {
    getConsultation: vi.fn(async () => consultation),
    getRecordingStatus: vi.fn(async () => ({ recording })),
    getTranscript: vi.fn(async () => ({ segments })),
    retryTranscription: vi.fn(async () => consultation),
    deleteConsultation: vi.fn(async () => consultation),
    getVisitSummary: vi.fn(async () => ({ summary, items: summaryItems })),
    retrySummary: vi.fn(async () => consultation),
    getExplanation: vi.fn(async () => ({ explanation, statements: explanationStatements })),
    retryExplanation: vi.fn(async () => consultation),
    translateExplanation: unused,
    getExplanationAudio: unused,
    getConversation: vi.fn(async () => ({ messages: [] })),
    askFollowUp: unused,
    getRecordingAudio: vi.fn(async () => ({
      status: 200 as const,
      blob: new Blob(['audio'], { type: 'audio/webm' }),
      mimeType: 'audio/webm' as const,
      acceptRanges: 'bytes',
      contentRange: null,
    })),
    listMedicineChecks,
    checkPrescriptionPhoto: unused,
    createManualMedicineCheck: unused,
    confirmMedicineCheck: unused,
  } as unknown as ConsultationChatApi;
  return api;
}

function renderScreen(api: ConsultationChatApi) {
  return render(
    <ConsultationChatScreen
      consultationId={CONSULTATION_ID}
      api={api}
      pollIntervalMs={5}
      audioFactory={(src) => new FakeAudio(src) as unknown as HTMLAudioElement}
      createObjectUrl={() => 'blob:audio'}
      revokeObjectUrl={vi.fn()}
    />,
  );
}

beforeEach(() => {
  sessionStorage.clear();
  saveConsultationFlow({ consultationId: CONSULTATION_ID, accessToken: 'signed-token' });
  localStorage.setItem(SESSION_KEY_STORAGE_KEY, 'session-key-1');
  Object.defineProperty(window.navigator, 'onLine', { configurable: true, get: () => true });
});

afterEach(() => {
  vi.restoreAllMocks();
  sessionStorage.clear();
});

describe('Consultation Chat prescription photo entry (FEAT-010)', () => {
  it('opens the blocking photo dialog from the ready explanation and offers the visit medicine on mismatch', async () => {
    const listMedicineChecks = vi.fn(async () => ({ checks: [mismatchCheck] }));
    const user = userEvent.setup();
    renderScreen(makeApi(listMedicineChecks));

    // Wait for the settled ready explanation first (FEAT-012): the same
    // trigger also renders on the summary-pending branch, which the ready
    // branch replaces node-for-node; clicking the superseded node would land
    // on a detached element and never open the dialog.
    await waitFor(() =>
      expect(document.querySelector('main')).toHaveAttribute('data-explanation-state', 'ready'),
    );
    const trigger = await screen.findByRole('button', { name: MEDICINE_CHECK_OPEN_LABEL });
    expect(trigger).toBeEnabled();
    // fireEvent: the 5 ms poll re-renders can swap the node mid user-event click.
    fireEvent.click(trigger);

    const dialog = await screen.findByRole('dialog', { name: MEDICINE_CHECK_TITLE });
    expect(dialog).toBeVisible();
    expect(listMedicineChecks).toHaveBeenCalledWith(
      CONSULTATION_ID,
      expect.objectContaining({
        auth: expect.objectContaining({ accessToken: 'signed-token' }),
      }),
    );
    // The visit candidate is wired from the visit summary medicines item.
    expect(
      await screen.findByLabelText(/The medicine in this visit: Amlodipine 5 mg/),
    ).toBeVisible();
    expect(
      screen.getByLabelText(/The medicine in the photo: Metformin 500 mg/),
    ).toBeVisible();
    expect(screen.getByLabelText(MEDICINE_CHECK_BELONGS_LABEL)).toBeVisible();

    await user.click(screen.getByRole('button', { name: MEDICINE_CHECK_CLOSE_LABEL }));
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: MEDICINE_CHECK_TITLE })).toBeNull(),
    );
  });
});