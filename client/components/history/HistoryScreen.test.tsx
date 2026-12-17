import type { AnchorHTMLAttributes, ReactNode } from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { HistoryApi } from '@/lib/api/client';
import type { ConsultationListItem } from '@/lib/api/types';
import { SESSION_KEY_STORAGE_KEY } from '@/lib/session/sessionKey';
import { HistoryScreen } from './HistoryScreen';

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

/**
 * History screen states (screen 05-history, FEAT-011, C-005-C-007): skeleton loading,
 * newest-first rows, empty and offline treatments, inline error with retry, row restore
 * through same-session authorization, and delete confirmation success and failure.
 */

function item(overrides: Partial<ConsultationListItem> = {}): ConsultationListItem {
  return {
    id: 'consult-1',
    status: 'ready',
    createdAt: '2026-12-14T10:00:00Z',
    followUpDate: '2026-12-28',
    retentionExpiresAt: '2026-12-28T10:00:00Z',
    medicines: ['Amlodipine 5 mg', 'Metformin 500 mg'],
    ...overrides,
  };
}

function makeApi(overrides: Partial<HistoryApi> = {}) {
  const listConsultations = vi.fn(
    overrides.listConsultations ??
      (async () => ({ consultations: [item()] })),
  ) as HistoryApi['listConsultations'];
  const deleteConsultation = vi.fn(
    overrides.deleteConsultation ??
      (async () => ({
        id: 'consult-1',
        status: 'deleted' as const,
        createdAt: '2026-12-14T10:00:00Z',
        updatedAt: '2026-12-15T10:00:00Z',
        followUpDate: '2026-12-28',
        retentionExpiresAt: '2026-12-28T10:00:00Z',
      })),
  ) as HistoryApi['deleteConsultation'];
  return { api: { listConsultations, deleteConsultation } as HistoryApi, listConsultations, deleteConsultation };
}

function renderScreen(api: HistoryApi) {
  return render(<HistoryScreen api={api} />);
}

async function expectState(state: string) {
  await waitFor(() => {
    expect(document.querySelector(`main[data-history-state="${state}"]`)).not.toBeNull();
  });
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
  localStorage.clear();
  localStorage.setItem(SESSION_KEY_STORAGE_KEY, 'session-key-test');
  setNavigatorOnline(true);
});

describe('History screen (FEAT-011, C-005-C-007)', () => {
  it('loads rows newest-first with date, medicines, follow-up, and processing status', async () => {
    const older = item({
      id: 'consult-old',
      createdAt: '2026-12-02T09:00:00Z',
      medicines: ['Amoxicillin 500 mg'],
      followUpDate: null,
    });
    const processing = item({
      id: 'consult-processing',
      status: 'processing',
      createdAt: '2026-12-15T09:00:00Z',
      medicines: [],
      followUpDate: null,
    });
    const { api, listConsultations } = makeApi({
      listConsultations: async () => ({ consultations: [older, item(), processing] }),
    });
    renderScreen(api);

    await expectState('ready');
    expect(listConsultations).toHaveBeenCalledWith(
      'session-key-test',
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );

    const headings = screen.getAllByRole('heading', { level: 2 }).map((node) => node.textContent);
    expect(headings).toEqual(['15 Dec 2026', '14 Dec 2026', '2 Dec 2026']);

    expect(screen.getByText('Processing')).toBeVisible();
    expect(screen.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeVisible();
    expect(screen.getByText('Medicine: Amoxicillin 500 mg')).toBeVisible();
    expect(screen.getByText('No medicine was mentioned.')).toBeVisible();
    expect(screen.getByText('Follow-up: 28 Dec 2026')).toBeVisible();
    expect(screen.getAllByText('No follow-up date')).toHaveLength(2);
    expect(
      screen.getByText(
        'Consultations are automatically deleted after 14 days. Audio recordings are removed after 24 hours.',
      ),
    ).toBeVisible();

    const openLinks = screen.getAllByRole('link', { name: 'Open consultation' });
    expect(openLinks[0]).toHaveAttribute('href', '/consultations/consult-processing?from=history');
    expect(screen.getByRole('link', { name: 'Back to Welcome' })).toHaveAttribute('href', '/');
  });

  it('shows the empty state with illustration, headline, and Start a consultation', async () => {
    const { api } = makeApi({ listConsultations: async () => ({ consultations: [] }) });
    renderScreen(api);

    await expectState('ready');
    expect(screen.getByAltText('No saved consultations yet')).toBeVisible();
    expect(screen.getByRole('heading', { name: 'No saved consultations' })).toBeVisible();
    expect(
      screen.getByText('When you record a consultation, your summary and transcript will appear here.'),
    ).toBeVisible();
    expect(screen.getByRole('link', { name: 'Start a consultation' })).toHaveAttribute('href', '/');
  });

  it('shows an inline error with retry and loads on retry', async () => {
    let failed = true;
    const { api } = makeApi({
      listConsultations: async () => {
        if (failed) {
          failed = false;
          throw new Error('Server error');
        }
        return { consultations: [item()] };
      },
    });
    const user = userEvent.setup();
    renderScreen(api);

    await expectState('error');
    expect(screen.getByText("We couldn't load your past consultations")).toBeVisible();
    expect(screen.queryByRole('link', { name: 'Open consultation' })).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    await expectState('ready');
    expect(screen.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeVisible();
  });

  it('shows the offline banner with no rows, disables retry, and reloads on reconnect', async () => {
    const { api, listConsultations } = makeApi();
    setNavigatorOnline(false);
    renderScreen(api);

    await expectState('offline');
    expect(screen.getByText("You're offline")).toBeVisible();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeDisabled();
    expect(screen.queryByRole('link', { name: 'Open consultation' })).toBeNull();
    expect(listConsultations).not.toHaveBeenCalled();

    act(() => {
      emitConnectivity(true);
    });
    await expectState('ready');
    expect(screen.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeVisible();
  });

  it('keeps the consultation when the delete confirmation is cancelled', async () => {
    const { api, deleteConsultation } = makeApi();
    const user = userEvent.setup();
    renderScreen(api);
    await expectState('ready');

    await user.click(screen.getByRole('button', { name: /Delete consultation/ }));
    expect(screen.getByRole('heading', { name: 'Delete this consultation?' })).toBeVisible();
    expect(
      screen.getByText('The audio recording and transcript will be permanently deleted within 24 hours.'),
    ).toBeVisible();

    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(deleteConsultation).not.toHaveBeenCalled();
    expect(screen.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeVisible();
  });

  it('removes the consultation and shows the deleted notice after confirmed deletion', async () => {
    const { api, deleteConsultation } = makeApi();
    const user = userEvent.setup();
    renderScreen(api);
    await expectState('ready');

    await user.click(screen.getByRole('button', { name: /Delete consultation/ }));
    await user.click(screen.getByRole('button', { name: 'Delete' }));

    await waitFor(() => {
      expect(screen.queryByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeNull();
    });
    expect(deleteConsultation).toHaveBeenCalledWith(
      'consult-1',
      { sessionKey: 'session-key-test' },
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    expect(
      screen.getByText('Consultation deleted. Audio and transcript are removed within 24 hours.'),
    ).toBeVisible();
    expect(screen.getByRole('heading', { name: 'No saved consultations' })).toBeVisible();
  });

  it('keeps the row with an inline error and retry when deletion fails', async () => {
    let failed = true;
    const { api } = makeApi({
      deleteConsultation: async () => {
        if (failed) {
          failed = false;
          throw new Error('Delete failed');
        }
        return {
          id: 'consult-1',
          status: 'deleted' as const,
          createdAt: '2026-12-14T10:00:00Z',
          updatedAt: '2026-12-15T10:00:00Z',
          followUpDate: '2026-12-28',
          retentionExpiresAt: '2026-12-28T10:00:00Z',
        };
      },
    });
    const user = userEvent.setup();
    renderScreen(api);
    await expectState('ready');

    await user.click(screen.getByRole('button', { name: /Delete consultation/ }));
    await user.click(screen.getByRole('button', { name: 'Delete' }));

    expect(
      await screen.findByText("We couldn't delete this consultation. Check your connection and try again."),
    ).toBeVisible();
    expect(screen.getByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeVisible();

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => {
      expect(screen.queryByText('Medicines: Amlodipine 5 mg, Metformin 500 mg')).toBeNull();
    });
    expect(
      screen.getByText('Consultation deleted. Audio and transcript are removed within 24 hours.'),
    ).toBeVisible();
  });
});