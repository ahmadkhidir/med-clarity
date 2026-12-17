import type { AnchorHTMLAttributes, ReactNode } from 'react';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/lib/api/client';
import type { Preference, SavePreferencesInput } from '@/lib/api/types';
import {
  SETTINGS_BACK_LABEL,
  SETTINGS_BACK_WELCOME_LABEL,
  SETTINGS_DELETE_DIALOG_TITLE,
  SETTINGS_LANGUAGE_LABEL,
  SETTINGS_LOAD_ERROR_MESSAGE,
  SETTINGS_OFFLINE_MESSAGE,
  SETTINGS_PREVIEW_TITLE,
  SETTINGS_RETRY_LABEL,
  SETTINGS_REVOKE_LABEL,
  SETTINGS_SAVE_ERROR_MESSAGE,
  SETTINGS_TITLE,
} from './settingsCopy';
import { SettingsScreen, type SettingsApi } from './SettingsScreen';

/**
 * Settings screen logic (screen 06-settings, FEAT-012, C-002, C-003, C-011):
 * Empty/Default controls, live preview lines, save failure keeping the
 * previous preference applied, load error retry, offline unsavable changes,
 * and revoke only with consultation context. Appearance is covered by the
 * Playwright rendered checks, not by this file.
 */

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

const savedPreference: Preference = {
  id: 'pref-1',
  sessionKey: 'session-key-1',
  language: 'yo',
  textSize: 'large',
  highContrast: false,
  autoplay: false,
  reduceMotion: false,
  updatedAt: '2026-12-15T10:00:00Z',
};

function serverError(): ApiError {
  return new ApiError({
    kind: 'http',
    status: 500,
    code: 'server_error',
    message: 'Preferences failed.',
    retryable: true,
  });
}

function createMockApi() {
  const getPreferences = vi.fn();
  const savePreferences = vi.fn(
    async (_sessionKey: string, input: SavePreferencesInput): Promise<Preference> => ({
      ...savedPreference,
      ...input,
    }),
  );
  const revokeConsent = vi.fn();
  const api: SettingsApi = { getPreferences, savePreferences, revokeConsent };
  return { api, getPreferences, savePreferences, revokeConsent };
}

function setNavigatorOnline(online: boolean): void {
  Object.defineProperty(window.navigator, 'onLine', {
    configurable: true,
    get: () => online,
  });
}

function previewCard(): HTMLElement {
  const heading = screen.getByRole('heading', { name: SETTINGS_PREVIEW_TITLE });
  const card = heading.closest('[data-preview-text-size]');
  expect(card).not.toBeNull();
  return card as HTMLElement;
}

describe('SettingsScreen logic (screen 06-settings)', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    routerPush.mockClear();
    delete document.documentElement.dataset.highContrast;
    delete document.documentElement.dataset.textSize;
    delete document.documentElement.dataset.reduceMotion;
    setNavigatorOnline(true);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('shows default controls and preview on a first visit (Empty)', async () => {
    const mockApi = createMockApi();
    mockApi.getPreferences.mockResolvedValue({ preference: null });

    render(<SettingsScreen api={mockApi.api} />);

    expect(await screen.findByRole('heading', { level: 1, name: SETTINGS_TITLE })).toBeVisible();
    expect(screen.getByRole('main')).toHaveAttribute('data-settings-state', 'empty');
    expect(screen.getByLabelText(SETTINGS_LANGUAGE_LABEL)).toHaveValue('en-NG');
    expect(screen.getByRole('radio', { name: 'Default' })).toBeChecked();
    expect(screen.getByRole('switch', { name: /High contrast/ })).not.toBeChecked();
    expect(screen.getByRole('switch', { name: /Autoplay audio/ })).not.toBeChecked();
    expect(screen.getByRole('switch', { name: /Reduce motion/ })).not.toBeChecked();
    expect(previewCard()).toHaveAttribute('data-preview-text-size', 'default');
    expect(screen.getByText('Audio: Tap Play to listen in English (Nigeria).')).toBeVisible();
    expect(screen.getByText('Motion: Standard gentle transitions.')).toBeVisible();
    // No consultation context: revoke is hidden and Back returns to Welcome.
    expect(screen.queryByRole('button', { name: SETTINGS_REVOKE_LABEL })).toBeNull();
    expect(screen.getByRole('link', { name: SETTINGS_BACK_WELCOME_LABEL })).toHaveAttribute(
      'href',
      '/',
    );
  });

  it('reflects saved values, previews language/audio changes, and saves each change (C-003)', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.getPreferences.mockResolvedValue({ preference: savedPreference });

    render(<SettingsScreen api={mockApi.api} />);

    const select = await screen.findByLabelText(SETTINGS_LANGUAGE_LABEL);
    expect(select).toHaveValue('yo');
    expect(screen.getByRole('radio', { name: 'Large' })).toBeChecked();
    expect(screen.getByRole('main')).toHaveAttribute('data-settings-state', 'default');
    expect(
      screen.getByText('Audio: Not available in Yoruba. You can listen in English instead.'),
    ).toBeVisible();

    await user.selectOptions(select, 'ha');
    await waitFor(() =>
      expect(mockApi.savePreferences).toHaveBeenCalledWith(expect.any(String), {
        ...savedPreference,
        language: 'ha',
        id: undefined,
        sessionKey: undefined,
        updatedAt: undefined,
      }),
    );
    expect(mockApi.savePreferences.mock.calls.at(-1)?.[1]).toEqual({
      language: 'ha',
      textSize: 'large',
      highContrast: false,
      autoplay: false,
      reduceMotion: false,
    });
    expect(await screen.findByText('Audio: Tap Play to listen in Hausa.')).toBeVisible();

    await user.click(screen.getByRole('radio', { name: 'Extra large' }));
    await waitFor(() =>
      expect(mockApi.savePreferences.mock.calls.at(-1)?.[1].textSize).toBe('xlarge'),
    );
    expect(previewCard()).toHaveAttribute('data-preview-text-size', 'xlarge');
    expect(document.documentElement.dataset.textSize).toBe('xlarge');

    await user.click(screen.getByRole('switch', { name: /Autoplay audio/ }));
    await waitFor(() =>
      expect(mockApi.savePreferences.mock.calls.at(-1)?.[1].autoplay).toBe(true),
    );
    expect(
      screen.getByText('Audio: Autoplay on — starts after the explanation is visible.'),
    ).toBeVisible();

    await user.click(screen.getByRole('switch', { name: /Reduce motion/ }));
    await waitFor(() =>
      expect(mockApi.savePreferences.mock.calls.at(-1)?.[1].reduceMotion).toBe(true),
    );
    expect(previewCard()).toHaveAttribute('data-reduce-motion', 'true');
    expect(screen.getByText('Motion: Reduced — loops paused and transitions off.')).toBeVisible();
  });

  it('keeps the previous preference applied on a save error and retries the pending change', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.getPreferences.mockResolvedValue({ preference: savedPreference });
    mockApi.savePreferences
      .mockRejectedValueOnce(serverError())
      .mockImplementation(async (_key: string, input: SavePreferencesInput) => ({
        ...savedPreference,
        ...input,
      }));

    render(<SettingsScreen api={mockApi.api} />);

    const contrastSwitch = await screen.findByRole('switch', { name: /High contrast/ });
    await user.click(contrastSwitch);

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(SETTINGS_SAVE_ERROR_MESSAGE);
    expect(contrastSwitch).toBeChecked();
    // Previous saved preference stays applied app-wide until a save succeeds.
    expect(document.documentElement.dataset.highContrast).toBe('false');
    expect(previewCard()).toHaveAttribute('data-high-contrast', 'true');

    await user.click(within(alert).getByRole('button', { name: SETTINGS_RETRY_LABEL }));

    await waitFor(() =>
      expect(mockApi.savePreferences).toHaveBeenCalledTimes(2),
    );
    await waitFor(() =>
      expect(document.documentElement.dataset.highContrast).toBe('true'),
    );
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
  });

  it('keeps shown values with a retry when preferences cannot load (Error)', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.getPreferences
      .mockRejectedValueOnce(serverError())
      .mockResolvedValueOnce({ preference: savedPreference });

    render(<SettingsScreen api={mockApi.api} />);

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(SETTINGS_LOAD_ERROR_MESSAGE);
    expect(screen.getByLabelText(SETTINGS_LANGUAGE_LABEL)).toHaveValue('en-NG');
    expect(screen.getByLabelText(SETTINGS_LANGUAGE_LABEL)).toBeDisabled();

    await user.click(within(alert).getByRole('button', { name: SETTINGS_RETRY_LABEL }));

    expect(await screen.findByLabelText(SETTINGS_LANGUAGE_LABEL)).toHaveValue('yo');
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
  });

  it('shows the offline banner and leaves changes unsavable (Offline)', async () => {
    setNavigatorOnline(false);
    const mockApi = createMockApi();
    mockApi.getPreferences.mockResolvedValue({ preference: savedPreference });

    render(<SettingsScreen api={mockApi.api} />);

    expect((await screen.findAllByRole('alert')).length).toBeGreaterThan(0);
    expect(screen.getByText(SETTINGS_OFFLINE_MESSAGE)).toBeVisible();
    expect(screen.getByRole('main')).toHaveAttribute('data-settings-state', 'offline');
    expect(screen.getByLabelText(SETTINGS_LANGUAGE_LABEL)).toBeDisabled();
    expect(mockApi.savePreferences).not.toHaveBeenCalled();
  });

  it('offers Back to consultation and revokes consent with consultation context (C-011)', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.getPreferences.mockResolvedValue({ preference: savedPreference });
    mockApi.revokeConsent.mockResolvedValue({ id: 'consent-1' });

    render(<SettingsScreen api={mockApi.api} consultationId="cons-1" />);

    expect(
      await screen.findByRole('link', { name: SETTINGS_BACK_LABEL }),
    ).toHaveAttribute('href', '/consultations/cons-1?from=history');

    await user.click(screen.getByRole('button', { name: SETTINGS_REVOKE_LABEL }));
    expect(screen.getByRole('dialog')).toHaveTextContent(SETTINGS_DELETE_DIALOG_TITLE);

    await user.click(screen.getByRole('button', { name: 'Delete' }));

    await waitFor(() =>
      expect(mockApi.revokeConsent).toHaveBeenCalledWith('cons-1', {
        sessionKey: expect.any(String),
      }),
    );
    await waitFor(() => expect(routerPush).toHaveBeenCalledWith('/'));
  });

  it('keeps the consultation and dialog on a revoke failure, then retries (Delete Error)', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.getPreferences.mockResolvedValue({ preference: savedPreference });
    mockApi.revokeConsent
      .mockRejectedValueOnce(serverError())
      .mockResolvedValueOnce({ id: 'consent-1' });

    render(<SettingsScreen api={mockApi.api} consultationId="cons-1" />);

    await screen.findByRole('button', { name: SETTINGS_REVOKE_LABEL });
    await user.click(screen.getByRole('button', { name: SETTINGS_REVOKE_LABEL }));
    await user.click(screen.getByRole('button', { name: 'Delete' }));

    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByRole('alert')).toBeVisible();
    expect(routerPush).not.toHaveBeenCalled();

    await user.click(within(dialog).getByRole('button', { name: SETTINGS_RETRY_LABEL }));

    await waitFor(() => expect(mockApi.revokeConsent).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(routerPush).toHaveBeenCalledWith('/'));
  });
});