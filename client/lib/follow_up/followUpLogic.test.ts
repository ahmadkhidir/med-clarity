import { describe, expect, it } from 'vitest';
import { ApiError } from '@/lib/api/client';
import type {
  AskFollowUpResponse,
  MessageCitation,
  MessageWithCitations,
  TranscriptSegment,
} from '@/lib/api/types';
import {
  FOLLOW_UP_CARD_HEADINGS,
  FOLLOW_UP_EMPTY_HINT,
  FOLLOW_UP_OFFLINE_ERROR,
  FOLLOW_UP_PROVIDER_ERROR,
  FOLLOW_UP_RATE_LIMIT_ERROR,
  FOLLOW_UP_TOO_LONG_ERROR,
} from './followUpCopy';
import {
  appendExchange,
  blockReasonForStatus,
  canRetryPending,
  createFollowUpRequestToken,
  failureForOffline,
  failureForProviderError,
  failureForRateLimit,
  followUpReducer,
  initialFollowUpState,
  mergeMessages,
  rateLimitWaitCopy,
  validateQuestionDraft,
  type FollowUpState,
  type PendingQuestion,
} from './followUpState';
import {
  clearDismissedEmergencyId,
  EMERGENCY_DISMISSED_STORAGE_KEY,
  loadDismissedEmergencyId,
  saveDismissedEmergencyId,
  type FollowUpStorage,
} from './followUpStorage';
import {
  emergencyBarLabel,
  emergencyCallHref,
  emergencyNumberFor,
  isEmergencyCardExpanded,
  latestEmergencyMessage,
  resolveMessageCitation,
} from './followUpView';

const segment: TranscriptSegment = {
  id: 'seg-1',
  consultationId: 'consult-1',
  recordingId: 'recording-1',
  speaker: 'clinician',
  startSeconds: 42,
  endSeconds: 55,
  text: 'Take one tablet after breakfast.',
  confidence: 0.91,
  unclear: false,
  createdAt: '2026-12-17T09:00:00Z',
};

const patientMessage = {
  id: 'msg-q',
  consultationId: 'consult-1',
  role: 'patient' as const,
  kind: 'question' as const,
  text: 'When should I take it?',
  language: 'en-NG' as const,
  classification: null,
  reason: null,
  nextStep: null,
  createdAt: '2026-12-17T10:00:00Z',
};

const answerReply = {
  id: 'msg-a',
  consultationId: 'consult-1',
  role: 'agent' as const,
  kind: 'answer' as const,
  text: 'Take one tablet after breakfast.',
  language: 'en-NG' as const,
  classification: 'answerable' as const,
  reason: 'Answered from this visit.',
  nextStep: null,
  createdAt: '2026-12-17T10:00:01Z',
};

const transcriptCitation: MessageCitation = {
  id: 'cit-1',
  messageId: 'msg-a',
  segmentId: 'seg-1',
  medicineReferenceId: null,
  referenceField: null,
  quote: 'Take one tablet after breakfast.',
  quoteTranslation: 'Ẹ jẹ́ ìtàbẹ́lẹ̀ kan lẹ́yìn oúnjẹ àárọ̀.',
  quoteLanguage: 'en-NG',
  createdAt: '2026-12-17T10:00:01Z',
  quoteStartSeconds: 42,
};

const referenceCitation: MessageCitation = {
  id: 'cit-2',
  messageId: 'msg-a',
  segmentId: null,
  medicineReferenceId: 'ref-1',
  referenceField: 'uses',
  quote: 'Take with food.',
  quoteTranslation: null,
  quoteLanguage: null,
  createdAt: '2026-12-17T10:00:01Z',
  quoteStartSeconds: null,
};

const emergencyMessage: MessageWithCitations = {
  id: 'msg-e',
  consultationId: 'consult-1',
  role: 'agent',
  kind: 'emergency',
  text: 'This could be an emergency.',
  language: 'en-NG',
  classification: 'emergency',
  reason: 'I cannot answer this from your visit.',
  nextStep: 'Call 112 now or go to the nearest emergency department.',
  createdAt: '2026-12-17T10:05:00Z',
  citations: [],
};

function seededState(): FollowUpState {
  return {
    ...initialFollowUpState,
    phase: 'ready',
    messages: [{ ...patientMessage, citations: [] }],
  };
}

describe('follow-up conversation state (FEAT-006, C-022, C-023)', () => {
  it('renders the empty conversation hint and keeps the settled error copy', () => {
    expect(FOLLOW_UP_EMPTY_HINT).toBe('Ask a question about what the clinician said.');
    expect(FOLLOW_UP_PROVIDER_ERROR).toBe(
      'We could not get an answer just now. Your question was not sent. Try again.',
    );
    expect(FOLLOW_UP_RATE_LIMIT_ERROR).toBe(
      'Too many questions at once. Wait a moment and try again.',
    );
    expect(FOLLOW_UP_OFFLINE_ERROR).toBe("You're offline. Reconnect to ask a question.");
    expect(failureForProviderError().message).toBe(FOLLOW_UP_PROVIDER_ERROR);
    expect(failureForOffline().message).toBe(FOLLOW_UP_OFFLINE_ERROR);
  });

  it('stores one exchange in oldest-to-newest order and deduplicates a retried request token', () => {
    const response: AskFollowUpResponse = {
      patientMessage,
      reply: answerReply,
      citations: [transcriptCitation],
    };
    const started = followUpReducer(initialFollowUpState, {
      type: 'load/ready',
      messages: [],
    });
    const requesting = followUpReducer(started, {
      type: 'ask/start',
      text: patientMessage.text,
      language: 'en-NG',
      requestToken: 'fu-token-1',
    });
    expect(requesting.pending).toMatchObject({
      status: 'submitting',
      requestToken: 'fu-token-1',
    });
    const succeeded = followUpReducer(requesting, {
      type: 'ask/succeeded',
      response,
    });
    expect(succeeded.pending).toBeNull();
    expect(succeeded.messages.map((message) => message.id)).toEqual(['msg-q', 'msg-a']);
    expect(succeeded.messages[1].citations).toEqual([transcriptCitation]);

    const retried = followUpReducer(succeeded, {
      type: 'ask/succeeded',
      response,
    });
    expect(retried.messages).toHaveLength(2);
  });

  it('keeps the pending question and same token across provider failure and retry', () => {
    const failing: FollowUpState = {
      ...initialFollowUpState,
      phase: 'ready',
      pending: {
        text: 'When should I take it?',
        language: 'en-NG',
        requestToken: 'fu-token-9',
        status: 'submitting',
        failure: null,
      },
    };
    const failed = followUpReducer(failing, {
      type: 'ask/failed',
      failure: failureForProviderError(),
    });
    expect(failed.pending).toMatchObject({
      status: 'failed',
      requestToken: 'fu-token-9',
      failure: { kind: 'provider', message: FOLLOW_UP_PROVIDER_ERROR },
    });
    expect(failed.messages).toEqual([]);
    expect(canRetryPending(failed.pending, 1000)).toBe(true);

    const retrying = followUpReducer(failed, { type: 'ask/retryStart' });
    expect(retrying.pending).toMatchObject({
      status: 'submitting',
      requestToken: 'fu-token-9',
      failure: null,
    });
    expect(canRetryPending(retrying.pending, 1000)).toBe(false);
  });

  it('waits out the Retry-After delay before allowing a rate-limited retry', () => {
    const error = new ApiError({
      kind: 'http',
      status: 429,
      code: 'rate_limited',
      message: 'Too many requests.',
      retryable: true,
      retryAfterSeconds: 5,
    });
    const pending: PendingQuestion = {
      text: 'Question',
      language: 'en-NG',
      requestToken: 'fu-token-10',
      status: 'failed',
      failure: failureForRateLimit(error, 1000),
    };
    expect(canRetryPending(pending, 1000)).toBe(false);
    expect(canRetryPending(pending, 5999)).toBe(false);
    expect(canRetryPending(pending, 6000)).toBe(true);
    expect(rateLimitWaitCopy(pending, 1000)).toContain('5 seconds');
    expect(rateLimitWaitCopy(pending, 6000)).toBeNull();

    const fallback = failureForRateLimit(
      new ApiError({
        kind: 'http',
        status: 429,
        message: 'Too many',
        retryable: true,
      }),
      0,
    );
    expect(fallback.retryAfterSeconds).toBe(1);
    expect(fallback.retryAvailableAt).toBe(1000);
  });

  it('validates draft length and restores the draft on a rejected question', () => {
    expect(validateQuestionDraft('   ')).toBe('');
    expect(validateQuestionDraft('What did the doctor say?')).toBeNull();
    expect(validateQuestionDraft('a'.repeat(4001))).toBe(FOLLOW_UP_TOO_LONG_ERROR);

    const rejected = followUpReducer(seededState(), {
      type: 'validation/failed',
      message: FOLLOW_UP_TOO_LONG_ERROR,
    });
    expect(rejected.composerError).toBe(FOLLOW_UP_TOO_LONG_ERROR);
    expect(rejected.pending).toBeNull();
    expect(
      followUpReducer(rejected, { type: 'composer/clearError' }).composerError,
    ).toBeNull();
  });

  it('maps blocking statuses and clears conversation content when blocked', () => {
    expect(blockReasonForStatus(401)).toBe('unauthorized');
    expect(blockReasonForStatus(403)).toBe('consent');
    expect(blockReasonForStatus(404)).toBe('not_found');
    expect(blockReasonForStatus(409)).toBe('not_ready');
    expect(blockReasonForStatus(500)).toBeNull();

    const blocked = followUpReducer(seededState(), {
      type: 'block',
      reason: 'consent',
    });
    expect(blocked.blocked).toBe('consent');
    expect(blocked.messages).toEqual([]);
    expect(blocked.pending).toBeNull();
  });

  it('keeps emergency dismissal state and re-expands for a new emergency', () => {
    const dismissed = followUpReducer(seededState(), {
      type: 'emergency/dismiss',
      messageId: 'msg-e',
    });
    expect(dismissed.emergencyDismissedId).toBe('msg-e');
    expect(isEmergencyCardExpanded(emergencyMessage, dismissed.emergencyDismissedId)).toBe(
      false,
    );
    expect(
      isEmergencyCardExpanded(
        { ...emergencyMessage, id: 'msg-new' },
        dismissed.emergencyDismissedId,
      ),
    ).toBe(true);
    expect(followUpReducer(dismissed, { type: 'emergency/reopen' }).emergencyDismissedId).toBeNull();
  });
});

describe('follow-up view, merge, and storage helpers', () => {
  it('resolves transcript and reference citations and reads configured emergency numbers', () => {
    const segmentMap = new Map([[segment.id, segment]]);
    const transcript = resolveMessageCitation(transcriptCitation, segmentMap);
    expect(transcript).toMatchObject({
      isReference: false,
      segment,
      timestampSeconds: 42,
    });
    const reference = resolveMessageCitation(referenceCitation, segmentMap);
    expect(reference).toMatchObject({
      isReference: true,
      segment: null,
      timestampSeconds: null,
    });
    expect(latestEmergencyMessage([emergencyMessage])?.id).toBe('msg-e');
    expect(emergencyNumberFor(emergencyMessage)).toBe('112');
    expect(
      emergencyNumberFor({
        text: 'This could be an emergency.',
        nextStep: 'Call 199 now or go to the nearest emergency department.',
      }),
    ).toBe('199');
    expect(
      emergencyNumberFor({
        text: 'Call 080 1234 5678 now.',
        nextStep: '',
      }),
    ).toBe('080 1234 5678');
    expect(emergencyCallHref('080 1234 5678')).toBe('tel:08012345678');
    expect(FOLLOW_UP_CARD_HEADINGS['en-NG'].refusal).toBe('Cannot answer that');
    expect(FOLLOW_UP_CARD_HEADINGS['en-NG'].escalation).toBe(
      'Ask the clinician or pharmacist',
    );
    expect(FOLLOW_UP_CARD_HEADINGS['en-NG'].emergency).toBe('Emergency help');
    expect(
      emergencyBarLabel('Emergency help', 'Call', '112', ' — '),
    ).toBe('Emergency help — Call 112');
  });

  it('merges late C-022 responses without duplicating exchanges and creates safe tokens', () => {
    const first: MessageWithCitations = { ...patientMessage, citations: [] };
    const second: MessageWithCitations = {
      ...answerReply,
      citations: [transcriptCitation],
    };
    expect(mergeMessages([first, second], [first]).map((m) => m.id)).toEqual([
      'msg-q',
      'msg-a',
    ]);
    expect(
      appendExchange([], patientMessage, answerReply, [transcriptCitation]).map(
        (message) => message.id,
      ),
    ).toEqual(['msg-q', 'msg-a']);
    const token = createFollowUpRequestToken();
    expect(token.length).toBeGreaterThan(0);
    expect(token.length).toBeLessThanOrEqual(128);
    expect(createFollowUpRequestToken()).not.toBe(token);
  });

  it('stores only the dismissed emergency id per consultation and clears it', () => {
    const map = new Map<string, string>();
    const storage: FollowUpStorage = {
      getItem: (key) => map.get(key) ?? null,
      setItem: (key, value) => {
        map.set(key, value);
      },
      removeItem: (key) => {
        map.delete(key);
      },
    };
    saveDismissedEmergencyId('consult-1', 'msg-e', storage);
    expect(loadDismissedEmergencyId('consult-1', storage)).toBe('msg-e');
    expect(loadDismissedEmergencyId('consult-2', storage)).toBeNull();
    expect(map.get(EMERGENCY_DISMISSED_STORAGE_KEY)).toBe(
      JSON.stringify({ 'consult-1': 'msg-e' }),
    );
    saveDismissedEmergencyId('consult-2', 'msg-e2', storage);
    clearDismissedEmergencyId('consult-1', storage);
    expect(loadDismissedEmergencyId('consult-1', storage)).toBeNull();
    expect(loadDismissedEmergencyId('consult-2', storage)).toBe('msg-e2');
    clearDismissedEmergencyId('consult-2', storage);
    expect(map.has(EMERGENCY_DISMISSED_STORAGE_KEY)).toBe(false);
  });
});
