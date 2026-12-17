'use client';

import type { TranscriptSegment } from '@/lib/api/types';
import {
  FOLLOW_UP_BLOCKED_COPY,
  FOLLOW_UP_EMPTY_HINT,
  FOLLOW_UP_LOAD_ERROR,
  FOLLOW_UP_LOADING_LABEL,
  FOLLOW_UP_RETRY_LABEL,
} from '@/lib/follow_up/followUpCopy';
import type { FollowUpState, PendingQuestion } from '@/lib/follow_up/followUpState';
import {
  isEmergencyCardExpanded,
  latestEmergencyMessage,
} from '@/lib/follow_up/followUpView';
import { AlertCircleIcon, RetryIcon } from './ChatIcons';
import { EmergencyCard } from './EmergencyCard';
import { MessageList } from './MessageList';
import type { MessageCitationSelection } from './MessageEvidencePanel';

/**
 * Follow-up conversation composition for FEAT-006 and FEAT-009 (screen 04-consultation-chat,
 * C-022, C-023): pinned emergency card, message list, refusal/escalation cards, citations,
 * empty hint, loading skeleton, and retryable load errors. The composer dock lives at the
 * screen level so Mobile and Phablet keep it pinned to the bottom.
 */

export interface FollowUpSectionProps {
  state: FollowUpState;
  pending: PendingQuestion | null;
  segmentsById: ReadonlyMap<string, TranscriptSegment>;
  selectedCitationId: string | null;
  retryEnabled: boolean;
  retryWaitCopy: string | null;
  onRetryLoad: () => void;
  onRetryPending: () => void;
  onOpenCitation: (selection: MessageCitationSelection) => void;
  onDismissEmergency: () => void;
  onReopenEmergency: () => void;
}

function followUpViewState(state: FollowUpState): string {
  if (state.blocked) return 'blocked';
  if (state.phase === 'error') return 'error';
  if (state.phase === 'loading') return 'loading';
  if (
    state.phase === 'ready' &&
    state.messages.length === 0 &&
    state.pending === null
  ) {
    return 'empty';
  }
  return state.phase;
}

export function FollowUpSection({
  state,
  pending,
  segmentsById,
  selectedCitationId,
  retryEnabled,
  retryWaitCopy,
  onRetryLoad,
  onRetryPending,
  onOpenCitation,
  onDismissEmergency,
  onReopenEmergency,
}: FollowUpSectionProps) {
  const latestEmergency = latestEmergencyMessage(state.messages);
  const expanded = isEmergencyCardExpanded(latestEmergency, state.emergencyDismissedId);
  const hasMessages = state.messages.length > 0;
  const hasPending = pending !== null;
  if (state.phase === 'idle' && !latestEmergency && !state.blocked) return null;
  const viewState = followUpViewState({ ...state, pending });
  const showEmpty =
    state.phase === 'ready' &&
    !state.blocked &&
    !hasMessages &&
    !hasPending &&
    state.loadFailure === null;

  return (
    <section
      aria-label="Follow-up conversation"
      data-follow-up-state={viewState}
      className="flex flex-col gap-space-3"
    >
      {latestEmergency && (
        <EmergencyCard
          message={latestEmergency}
          expanded={expanded}
          onDismiss={onDismissEmergency}
          onReopen={onReopenEmergency}
        />
      )}

      {state.blocked && (
        <div
          role="status"
          data-follow-up-blocked={state.blocked}
          className="rounded-lg border-1 border-warning-300 bg-warning-100 p-space-4 text-warning-900"
        >
          <p className="font-body text-body-md text-pretty">
            {FOLLOW_UP_BLOCKED_COPY[state.blocked]}
          </p>
        </div>
      )}

      {!state.blocked && state.phase === 'loading' && !hasMessages && !hasPending && (
        <div
          role="status"
          aria-live="polite"
          aria-busy="true"
          data-follow-up-loading="true"
          className="flex flex-col gap-space-3 rounded-lg border-1 border-neutral-300 bg-surface p-space-4 shadow-1"
        >
          <span className="font-body text-caption text-text-secondary">
            {FOLLOW_UP_LOADING_LABEL}
          </span>
          <div className="flex flex-col gap-space-2" aria-hidden="true">
            <div className="h-space-3 w-2/3 rounded-full bg-surface-secondary" />
            <div className="h-space-3 w-full rounded-full bg-surface-secondary" />
          </div>
        </div>
      )}

      {!state.blocked && state.phase === 'error' && (
        <div
          role="alert"
          className="flex flex-col gap-space-3 rounded-lg border-1 border-error-300 bg-error-100 p-space-4 text-error-900"
        >
          <div className="flex items-start gap-space-2">
            <AlertCircleIcon className="mt-space-1 size-icon shrink-0 text-error-700" />
            <p className="font-body text-body-md text-pretty">
              {state.loadFailure ?? FOLLOW_UP_LOAD_ERROR}
            </p>
          </div>
          <div>
            <button
              type="button"
              onClick={onRetryLoad}
              className="inline-flex min-h-control items-center justify-center gap-space-2 rounded-md border-1 border-error-500 bg-surface px-space-4 py-space-2 font-body text-label text-error-900 transition-colors hover:bg-error-300"
            >
              <RetryIcon className="size-icon shrink-0" />
              <span>{FOLLOW_UP_RETRY_LABEL}</span>
            </button>
          </div>
        </div>
      )}

      {showEmpty && (
        <div
          data-follow-up-empty="true"
          className="rounded-lg border-1 border-neutral-300 bg-surface p-space-4 shadow-1"
        >
          <p className="font-body text-body-md text-text-secondary text-pretty">
            {FOLLOW_UP_EMPTY_HINT}
          </p>
        </div>
      )}

      {!state.blocked && (hasMessages || hasPending) && (
        <MessageList
          messages={state.messages}
          pending={pending}
          segmentsById={segmentsById}
          selectedCitationId={selectedCitationId}
          pinnedEmergencyId={latestEmergency?.id ?? null}
          retryEnabled={retryEnabled}
          retryWaitCopy={retryWaitCopy}
          onRetryPending={onRetryPending}
          onOpenCitation={onOpenCitation}
        />
      )}
    </section>
  );
}
