'use client';

import Link from 'next/link';
import { useCallback, useEffect, useMemo, useReducer, useRef } from 'react';
import { createApiClient, type HistoryApi } from '@/lib/api/client';
import { TrashIcon } from '@/components/consultation-chat/ChatIcons';
import { AlertCircleIcon, WifiOffIcon } from '@/components/welcome/WelcomeIcons';
import { useOnlineStatus } from '@/components/consent/useOnlineStatus';
import { getOrCreateSessionKey } from '@/lib/session/sessionKey';
import {
  HISTORY_BACK_LABEL,
  HISTORY_DELETED_NOTICE,
  HISTORY_DELETE_ERROR_MESSAGE,
  HISTORY_DELETE_LABEL,
  HISTORY_EMPTY_ILLUSTRATION_ALT,
  HISTORY_EMPTY_ILLUSTRATION_SRC,
  HISTORY_EMPTY_MESSAGE,
  HISTORY_EMPTY_TITLE,
  HISTORY_LOAD_ERROR_MESSAGE,
  HISTORY_LOAD_ERROR_TITLE,
  HISTORY_OFFLINE_MESSAGE,
  HISTORY_OFFLINE_TITLE,
  HISTORY_OPEN_LABEL,
  HISTORY_RETENTION_NOTICE,
  HISTORY_RETRY_LABEL,
  HISTORY_START_LABEL,
  HISTORY_SUBTITLE,
  HISTORY_TITLE,
  HISTORY_WELCOME_HREF,
} from '@/lib/history/historyCopy';
import {
  historyReducer,
  initialHistoryState,
  toHistoryRow,
} from '@/lib/history/historyState';
import { HistoryDeleteDialog } from './HistoryDeleteDialog';
import { CheckCircleIcon } from './HistoryIcons';
import { HistoryLoadingSkeleton } from './HistoryLoadingSkeleton';

/** History route `/consultations` (screen 05-history, FEAT-011 entry from Welcome and Chat). */
export const HISTORY_WELCOME_ROUTE = HISTORY_WELCOME_HREF;

export interface HistoryScreenProps {
  /** Injectable history client for deterministic component tests; defaults to the typed HTTP client. */
  api?: HistoryApi;
}

const OPEN_LINK_CLASS =
  'inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md bg-primary-700 px-space-5 py-space-3 font-body text-label text-primary-100 transition-colors hover:bg-primary-900';
const START_LINK_CLASS =
  'inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md border-1 border-primary-300 bg-primary-100 px-space-5 py-space-3 font-body text-label text-primary-900 transition-colors hover:bg-primary-300';
const BACK_LINK_CLASS =
  'inline-flex min-h-touch-target w-full items-center justify-center gap-space-2 rounded-md px-space-4 py-space-2 font-body text-label text-primary-700 transition-colors hover:bg-primary-100';
const BANNER_ACTION_CLASS =
  'inline-flex min-h-touch-target items-center justify-center rounded-md border-1 border-neutral-500 bg-surface px-space-3 py-space-2 font-body text-label text-text-primary transition-colors hover:bg-primary-100 disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary';
const DELETE_BUTTON_CLASS =
  'inline-flex min-h-touch-target min-w-touch-target shrink-0 items-center justify-center rounded-full text-text-secondary transition-colors hover:bg-error-100 hover:text-error-700';

/**
 * History screen composition and orchestration (screen 05-history, route `/consultations`).
 *
 * The consultation list owns the screen (FEAT-011): C-005 rows newest-first with date,
 * medicines, follow-up and in-flight status, the retention notice below, and Back to
 * Welcome. Loading shows skeleton rows; Error and Offline show a banner with retry and no
 * rows; Empty shows the empty-history illustration with Start a consultation. A row opens
 * the Consultation Chat restored through same-session authorization (C-006), and deletion
 * goes through the delete confirmation with C-007 session authorization.
 */
export function HistoryScreen({ api: injectedApi }: HistoryScreenProps) {
  const api = useMemo(() => injectedApi ?? createApiClient(), [injectedApi]);
  const [state, dispatch] = useReducer(historyReducer, initialHistoryState);
  const isOnline = useOnlineStatus();

  const mountedRef = useRef(true);
  const loadPromiseRef = useRef<Promise<void> | null>(null);
  const loadSeqRef = useRef(0);
  const loadAbortRef = useRef<AbortController | null>(null);
  const deleteAbortRef = useRef<AbortController | null>(null);
  const deletingRef = useRef(false);
  const sessionKeyRef = useRef<string | null>(null);
  const previousOnlineRef = useRef(true);
  const stateRef = useRef(state);
  stateRef.current = state;

  const getSessionKey = useCallback((): string => {
    if (!sessionKeyRef.current) {
      sessionKeyRef.current = getOrCreateSessionKey();
    }
    return sessionKeyRef.current;
  }, []);

  const runLoad = useCallback(async (): Promise<void> => {
    const seq = (loadSeqRef.current += 1);
    const controller = new AbortController();
    loadAbortRef.current = controller;
    dispatch({ type: 'load/start' });
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      if (mountedRef.current && seq === loadSeqRef.current) {
        dispatch({ type: 'load/failed', message: HISTORY_LOAD_ERROR_MESSAGE });
      }
      return;
    }
    try {
      const loaded = await api.listConsultations(getSessionKey(), { signal: controller.signal });
      if (!mountedRef.current || seq !== loadSeqRef.current) return;
      dispatch({ type: 'load/succeeded', consultations: loaded.consultations });
    } catch (error) {
      if (!mountedRef.current || seq !== loadSeqRef.current) return;
      if (error instanceof DOMException && error.name === 'AbortError') return;
      dispatch({ type: 'load/failed', message: HISTORY_LOAD_ERROR_MESSAGE });
    }
  }, [api, getSessionKey]);

  const startLoad = useCallback((): void => {
    if (loadPromiseRef.current) return;
    loadPromiseRef.current = runLoad().finally(() => {
      loadPromiseRef.current = null;
    });
  }, [runLoad]);

  useEffect(() => {
    mountedRef.current = true;
    startLoad();
    return () => {
      mountedRef.current = false;
      // Defer abort so the development StrictMode remount reuses the same in-flight list
      // request instead of aborting it and then deduping the retry against the aborted
      // promise; a real unmount still aborts in-flight loads and deletes.
      window.setTimeout(() => {
        if (mountedRef.current) return;
        loadSeqRef.current += 1;
        loadAbortRef.current?.abort();
        deleteAbortRef.current?.abort();
      }, 0);
    };
  }, [startLoad]);

  // Going offline aborts in-flight work and closes the delete confirmation; reconnecting
  // reloads the list once through the same session key (screen 05-history Offline state).
  useEffect(() => {
    const wasOnline = previousOnlineRef.current;
    previousOnlineRef.current = isOnline;
    if (!isOnline) {
      loadAbortRef.current?.abort();
      deleteAbortRef.current?.abort();
      if (stateRef.current.phase === 'loading') {
        dispatch({ type: 'load/failed', message: HISTORY_LOAD_ERROR_MESSAGE });
      }
      if (!deletingRef.current) {
        dispatch({ type: 'delete/cancelled' });
      }
      return;
    }
    if (!wasOnline) {
      startLoad();
    }
  }, [isOnline, startLoad]);

  const confirmDelete = async (): Promise<void> => {
    const targetId = stateRef.current.deleteTargetId;
    if (!targetId || deletingRef.current || !isOnline) return;
    deletingRef.current = true;
    dispatch({ type: 'delete/start' });
    const controller = new AbortController();
    deleteAbortRef.current = controller;
    try {
      await api.deleteConsultation(targetId, { sessionKey: getSessionKey() }, {
        signal: controller.signal,
      });
      if (!mountedRef.current) return;
      dispatch({ type: 'delete/succeeded', consultationId: targetId });
    } catch (error) {
      if (!mountedRef.current) return;
      if (error instanceof DOMException && error.name === 'AbortError') return;
      dispatch({ type: 'delete/failed', message: HISTORY_DELETE_ERROR_MESSAGE });
    } finally {
      deletingRef.current = false;
    }
  };

  const handleRetryLoad = (): void => {
    startLoad();
  };

  const isOffline = !isOnline;
  const showSkeleton = state.phase === 'loading' && !isOffline;
  const viewState = showSkeleton ? 'loading' : isOffline ? 'offline' : state.phase;
  const showError = !showSkeleton && !isOffline && state.phase === 'error';
  const rows = useMemo(() => state.consultations.map(toHistoryRow), [state.consultations]);

  return (
    <main
      id="main-content"
      data-history-state={viewState}
      aria-busy={showSkeleton}
      className="mx-auto flex w-full max-w-tablet flex-1 flex-col gap-space-5 px-screen-margin py-space-6 desktop:py-space-8"
    >
      <div className="flex flex-col gap-space-2">
        <h1 className="font-display text-heading-lg text-primary-900">{HISTORY_TITLE}</h1>
        <p className="font-body text-body-md text-text-secondary">{HISTORY_SUBTITLE}</p>
      </div>

      {showSkeleton && <HistoryLoadingSkeleton />}

      {!showSkeleton && isOffline && (
        <div
          role="note"
          data-failure-kind="offline"
          className="flex flex-col gap-space-3 rounded-lg border-1 border-warning-500 bg-warning-100 p-space-4 text-warning-900"
        >
          <div className="flex items-start gap-space-3">
            <WifiOffIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
            <div className="flex flex-col gap-space-1">
              <p className="font-body text-body-md font-medium">{HISTORY_OFFLINE_TITLE}</p>
              <p className="font-body text-body-md">{HISTORY_OFFLINE_MESSAGE}</p>
            </div>
          </div>
          <div>
            <button
              type="button"
              onClick={handleRetryLoad}
              disabled={isOffline}
              className={BANNER_ACTION_CLASS}
            >
              {HISTORY_RETRY_LABEL}
            </button>
          </div>
        </div>
      )}

      {showError && (
        <div
          role="alert"
          data-failure-kind="error"
          className="flex flex-col gap-space-3 rounded-lg border-1 border-error-500 bg-error-100 p-space-4 text-error-900"
        >
          <div className="flex items-start gap-space-3">
            <AlertCircleIcon className="mt-space-1 size-icon shrink-0 text-error-700" />
            <div className="flex flex-col gap-space-1">
              <p className="font-body text-body-md font-medium">{HISTORY_LOAD_ERROR_TITLE}</p>
              <p className="font-body text-body-md">{HISTORY_LOAD_ERROR_MESSAGE}</p>
            </div>
          </div>
          <div>
            <button type="button" onClick={handleRetryLoad} className={BANNER_ACTION_CLASS}>
              {HISTORY_RETRY_LABEL}
            </button>
          </div>
        </div>
      )}

      {!showSkeleton && !isOffline && state.phase === 'ready' && (
        <>
          {state.deletedNotice && (
            <div
              role="status"
              className="flex items-center gap-space-2 rounded-md border-1 border-primary-300 bg-primary-100 p-space-3 text-primary-900"
            >
              <CheckCircleIcon className="size-icon shrink-0 text-primary-700" />
              <p className="font-body text-caption">{HISTORY_DELETED_NOTICE}</p>
            </div>
          )}

          {rows.length === 0 ? (
            <section className="flex flex-col items-center gap-space-4 py-space-6 text-center">
              <img
                src={HISTORY_EMPTY_ILLUSTRATION_SRC}
                alt={HISTORY_EMPTY_ILLUSTRATION_ALT}
                width={280}
                height={140}
                className="h-auto w-4/5 tablet:w-1/2"
              />
              <h2 className="font-display text-heading-md text-text-primary">
                {HISTORY_EMPTY_TITLE}
              </h2>
              <p className="max-w-sm font-body text-body-md text-text-secondary">
                {HISTORY_EMPTY_MESSAGE}
              </p>
              <Link href={HISTORY_WELCOME_HREF} className={START_LINK_CLASS}>
                {HISTORY_START_LABEL}
              </Link>
            </section>
          ) : (
            <ul className="flex flex-col gap-space-4">
              {rows.map((row) => (
                <li
                  key={row.id}
                  className="flex flex-col gap-space-3 rounded-lg border-1 border-neutral-300 bg-surface p-space-4 shadow-1"
                >
                  <div className="flex items-start justify-between gap-space-3">
                    <div className="flex min-w-0 flex-col gap-space-2">
                      <h2 className="font-display text-heading-md text-text-primary">
                        {row.dateLabel}
                      </h2>
                      {row.statusLabel && (
                        <p>
                          <span
                            className={
                              row.status === 'failed'
                                ? 'inline-flex rounded-full border-1 border-error-500 bg-error-100 px-space-2 py-space-1 font-body text-caption text-error-900'
                                : 'inline-flex rounded-full border-1 border-primary-300 bg-primary-100 px-space-2 py-space-1 font-body text-caption text-primary-900'
                            }
                          >
                            {row.statusLabel}
                          </span>
                        </p>
                      )}
                    </div>
                    <button
                      type="button"
                      aria-label={`${HISTORY_DELETE_LABEL} ${row.dateLabel}`}
                      onClick={() => dispatch({ type: 'delete/open', consultationId: row.id })}
                      className={DELETE_BUTTON_CLASS}
                    >
                      <TrashIcon className="size-icon shrink-0" />
                    </button>
                  </div>

                  <p className="font-body text-body-md text-text-secondary">
                    {row.medicinesLabel}
                  </p>
                  <p
                    className={`font-body text-caption tabular-nums ${
                      row.hasFollowUp ? 'text-primary-700' : 'text-text-secondary'
                    }`}
                  >
                    {row.followUpLabel}
                  </p>

                  <Link href={row.openHref} className={OPEN_LINK_CLASS}>
                    {HISTORY_OPEN_LABEL}
                  </Link>
                </li>
              ))}
            </ul>
          )}

          <div className="rounded-lg border-1 border-primary-300 bg-primary-100 p-space-4">
            <p className="font-body text-caption text-primary-900">{HISTORY_RETENTION_NOTICE}</p>
          </div>

          {rows.length > 0 && (
            <Link href={HISTORY_WELCOME_HREF} className={START_LINK_CLASS}>
              {HISTORY_START_LABEL}
            </Link>
          )}
        </>
      )}

      {!showSkeleton && (
        <Link href={HISTORY_WELCOME_HREF} className={BACK_LINK_CLASS}>
          {HISTORY_BACK_LABEL}
        </Link>
      )}

      {state.deleteTargetId && isOnline && (
        <HistoryDeleteDialog
          busy={state.deleting}
          error={state.deleteFailure}
          onCancel={() => dispatch({ type: 'delete/cancelled' })}
          onConfirm={() => {
            void confirmDelete();
          }}
        />
      )}
    </main>
  );
}