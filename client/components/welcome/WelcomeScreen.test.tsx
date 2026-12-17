import type { AnchorHTMLAttributes, ReactNode } from 'react';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, type PreferencesApi } from '@/lib/api/client';
import type { Preference } from '@/lib/api/types';
import {
  WELCOME_BOUNDARY_NOTICE,
  WELCOME_ILLUSTRATION_ALT,
  WELCOME_LANGUAGE_LABEL,
  WELCOME_LOAD_ERROR_MESSAGE,
  WELCOME_LOADING_MESSAGE,
  WELCOME_OFFLINE_MESSAGE,
  WELCOME_PAST_LABEL,
  WELCOME_RETRY_LABEL,
  WELCOME_SAVE_ERROR_MESSAGE,
  WELCOME_SETTINGS_LABEL,
  WELCOME_START_LABEL,
  WELCOME_TITLE,
} from './welcomeCopy';
import { CONSENT_ROUTE, HISTORY_ROUTE, SETTINGS_ROUTE, WelcomeScreen } from './WelcomeScreen';

/**
 * Welcome screen logic (screen 01-welcome, FEAT-001, FEAT-012, C-002, C-003): state
 * transitions across the declared Empty, Returning, Error, Offline, and Language saved
 * states. Appearance is covered by the Playwright rendered checks, not by this file.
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

const savedPreference: Preference = {
  id: 'pref-1',
  sessionKey: 'session-key-1',
  language: 'yo',
  textSize: 'large',
  highContrast: true,
  autoplay: true,
  reduceMotion: true,
  updatedAt: '2026-12-15T10:00:00Z',
};

function createMockApi() {
  const getPreferences = vi.fn();
  const savePreferences = vi.fn();
  const api: PreferencesApi = { getPreferences, savePreferences };
  return { api, getPreferences, savePreferences };
}

function setNavigatorOnline(online: boolean): void {
  Object.defineProperty(window.navigator, 'onLine', {
    configurable: true,
    get: () => online,
  });
}

function serverError(): ApiError {
  return new ApiError({
    kind: 'http',
    status: 500,
    code: 'server_error',
    message: 'Preferences failed.',
    retryable: true,
  });
}

describe('WelcomeScreen logic (screen 01-welcome)', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    setNavigatorOnline(true);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('shows the illustration, promise, boundary, language, and Start on a first visit (Empty)', async () => {
    const mockApi = createMockApi();
    mockApi.getPreferences.mockResolvedValue({ preference: null });

    render(<WelcomeScreen api={mockApi.api} />);

    expect(await screen.findByRole('heading', { level: 1, name: WELCOME_TITLE })).toBeVisible();
    expect(screen.getByText(WELCOME_BOUNDARY_NOTICE)).toBeVisible();
    expect(screen.getByAltText(WELCOME_ILLUSTRATION_ALT)).toBeVisible();
    expect(mockApi.getPreferences).toHaveBeenCalledTimes(1);
    expect(mockApi.getPreferences.mock.calls[0][0]).toEqual(expect.any(String));

    const start = screen.getByRole('link', { name: WELCOME_START_LABEL });
    expect(start).toHaveAttribute('href', CONSENT_ROUTE);
    expect(start).not.toHaveAttribute('aria-disabled');
    expect(screen.queryByRole('link', { name: WELCOME_PAST_LABEL })).toBeNull();
    expect(screen.getByRole('link', { name: WELCOME_SETTINGS_LABEL })).toHaveAttribute(
      'href',
      SETTINGS_ROUTE,
    );

    const select = screen.getByLabelText(WELCOME_LANGUAGE_LABEL);
    expect(select).toHaveValue('en-NG');
    expect(
      screen.getByText('Audio playback is available in English and Hausa.'),
    ).toBeVisible();
  });

  it('adds Past consultations and drops the illustration on a returning visit', async () => {
    const mockApi = createMockApi();
    mockApi.getPreferences.mockResolvedValue({ preference: savedPreference });

    render(<WelcomeScreen api={mockApi.api} />);

    const select = await screen.findByLabelText(WELCOME_LANGUAGE_LABEL);
    expect(select).toHaveValue('yo');
    expect(screen.queryByAltText(WELCOME_ILLUSTRATION_ALT)).toBeNull();
    expect(screen.getByRole('link', { name: WELCOME_PAST_LABEL })).toHaveAttribute(
      'href',
      HISTORY_ROUTE,
    );
    expect(
      screen.getByText('Yoruba is text only. Audio playback is available in English and Hausa.'),
    ).toBeVisible();
    expect(screen.getByRole('main')).toHaveAttribute('data-welcome-state', 'returning');
  });

  it('keeps Start available with the default language when preferences cannot load (Error)', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.getPreferences
      .mockRejectedValueOnce(serverError())
      .mockResolvedValueOnce({ preference: savedPreference });

    render(<WelcomeScreen api={mockApi.api} />);

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(WELCOME_LOAD_ERROR_MESSAGE);
    expect(screen.getByLabelText(WELCOME_LANGUAGE_LABEL)).toHaveValue('en-NG');
    const start = screen.getByRole('link', { name: WELCOME_START_LABEL });
    expect(start).toHaveAttribute('href', CONSENT_ROUTE);
    expect(start).not.toHaveAttribute('aria-disabled');

    await user.click(within(alert).getByRole('button', { name: WELCOME_RETRY_LABEL }));

    expect(await screen.findByLabelText(WELCOME_LANGUAGE_LABEL)).toHaveValue('yo');
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
  });

  it('saves a language change preserving the other saved fields (Language saved)', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.getPreferences.mockResolvedValue({ preference: savedPreference });
    mockApi.savePreferences.mockResolvedValue({ ...savedPreference, language: 'ha' });

    render(<WelcomeScreen api={mockApi.api} />);

    const select = await screen.findByLabelText(WELCOME_LANGUAGE_LABEL);
    await user.selectOptions(select, 'ha');

    await waitFor(() =>
      expect(mockApi.savePreferences).toHaveBeenCalledWith(expect.any(String), {
        language: 'ha',
        textSize: 'large',
        highContrast: true,
        autoplay: true,
        reduceMotion: true,
      }),
    );
    expect(await screen.findByText('Saved')).toBeVisible();
    expect(screen.getByLabelText(WELCOME_LANGUAGE_LABEL)).toHaveValue('ha');
  });

  it('saves the first language with default fields and becomes a returning visit', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.getPreferences.mockResolvedValue({ preference: null });
    mockApi.savePreferences.mockResolvedValue({
      ...savedPreference,
      language: 'pcm',
      textSize: 'default',
      highContrast: false,
      autoplay: false,
      reduceMotion: false,
    });

    render(<WelcomeScreen api={mockApi.api} />);

    const select = await screen.findByLabelText(WELCOME_LANGUAGE_LABEL);
    await user.selectOptions(select, 'pcm');

    await waitFor(() =>
      expect(mockApi.savePreferences).toHaveBeenCalledWith(expect.any(String), {
        language: 'pcm',
        textSize: 'default',
        highContrast: false,
        autoplay: false,
        reduceMotion: false,
      }),
    );
    await waitFor(() =>
      expect(screen.queryByAltText(WELCOME_ILLUSTRATION_ALT)).toBeNull(),
    );
    expect(screen.getByRole('link', { name: WELCOME_PAST_LABEL })).toHaveAttribute(
      'href',
      HISTORY_ROUTE,
    );
  });

  it('keeps the chosen language selected on a save error and retries the save', async () => {
    const user = userEvent.setup();
    const mockApi = createMockApi();
    mockApi.getPreferences.mockResolvedValue({ preference: savedPreference });
    mockApi.savePreferences
      .mockRejectedValueOnce(serverError())
      .mockResolvedValueOnce({ ...savedPreference, language: 'ha' });

    render(<WelcomeScreen api={mockApi.api} />);

    const select = await screen.findByLabelText(WELCOME_LANGUAGE_LABEL);
    await user.selectOptions(select, 'ha');

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(WELCOME_SAVE_ERROR_MESSAGE);
    expect(screen.getByLabelText(WELCOME_LANGUAGE_LABEL)).toHaveValue('ha');

    await user.click(within(alert).getByRole('button', { name: WELCOME_RETRY_LABEL }));

    await waitFor(() => expect(mockApi.savePreferences).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
    expect(screen.getByLabelText(WELCOME_LANGUAGE_LABEL)).toHaveValue('ha');
  });

  it('disables Start and Past consultations while offline and re-enables them online (Offline)', async () => {
    const mockApi = createMockApi();
    mockApi.getPreferences.mockResolvedValue({ preference: savedPreference });

    render(<WelcomeScreen api={mockApi.api} />);
    await screen.findByLabelText(WELCOME_LANGUAGE_LABEL);

    act(() => {
      setNavigatorOnline(false);
      window.dispatchEvent(new Event('offline'));
    });

    expect(await screen.findByRole('alert')).toHaveTextContent(WELCOME_OFFLINE_MESSAGE);
    expect(screen.getByRole('main')).toHaveAttribute('data-welcome-state', 'offline');
    expect(screen.getByRole('link', { name: WELCOME_START_LABEL })).toHaveAttribute(
      'aria-disabled',
      'true',
    );
    expect(screen.getByRole('link', { name: WELCOME_PAST_LABEL })).toHaveAttribute(
      'aria-disabled',
      'true',
    );
    expect(screen.getByLabelText(WELCOME_LANGUAGE_LABEL)).toBeDisabled();

    act(() => {
      setNavigatorOnline(true);
      window.dispatchEvent(new Event('online'));
    });

    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
    expect(screen.getByRole('link', { name: WELCOME_START_LABEL })).not.toHaveAttribute(
      'aria-disabled',
    );
  });

  it('does not read preferences while offline at first load and offers a retry (Offline)', async () => {
    const mockApi = createMockApi();
    mockApi.getPreferences.mockResolvedValue({ preference: null });
    setNavigatorOnline(false);

    render(<WelcomeScreen api={mockApi.api} />);

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(WELCOME_OFFLINE_MESSAGE);
    expect(mockApi.getPreferences).not.toHaveBeenCalled();
    expect(screen.getByRole('link', { name: WELCOME_START_LABEL })).toHaveAttribute(
      'aria-disabled',
      'true',
    );
    expect(screen.getByRole('link', { name: WELCOME_PAST_LABEL })).toHaveAttribute(
      'aria-disabled',
      'true',
    );
    expect(screen.getByLabelText(WELCOME_LANGUAGE_LABEL)).toHaveValue('en-NG');
  });

  it('shows the loading skeleton while preferences are being read (Loading)', async () => {
    const mockApi = createMockApi();
    mockApi.getPreferences.mockReturnValue(new Promise(() => undefined));

    render(<WelcomeScreen api={mockApi.api} />);

    expect(await screen.findByText(WELCOME_LOADING_MESSAGE)).toBeVisible();
    expect(screen.getByRole('main')).toHaveAttribute('data-welcome-state', 'loading');
    expect(screen.getByRole('main')).toHaveAttribute('aria-busy', 'true');
    expect(screen.queryByRole('link', { name: WELCOME_START_LABEL })).toBeNull();
  });
});