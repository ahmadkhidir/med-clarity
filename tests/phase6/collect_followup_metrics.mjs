// Renders every declared Phase 3, Phase 4, and Phase 5 Consultation Chat state at Mobile,
// Phablet, Tablet, and Desktop against deterministic mocked C-006/C-013/C-014/C-015/C-017/C-018/
// C-020/C-028 responses and prints layout, typography, state, control, contrast, motion, summary,
// explanation, evidence, and keyboard-focus measurements as JSON for the Phase 5 gate
// (FEAT-003, FEAT-004, FEAT-005, C-006, C-013, C-014, C-015, C-017, C-018, C-020, C-028, NFR-003,
// NFR-015, NFR-018, NFR-019, NFR-020, NFR-021, NFR-026, NFR-034, NFR-036, NFR-041; screen
// 04-consultation-chat, Stitch project 17458754848807280155 Consultation Chat design).
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(here, '..', '..');
const clientRequire = createRequire(resolve(repoRoot, 'client', 'package.json'));
const { chromium } = clientRequire('@playwright/test');

const [clientUrl, apiBaseUrl, screenshotDir] = process.argv.slice(2);
if (!clientUrl || !apiBaseUrl) {
  console.error(
    'Usage: node collect_chat_metrics.mjs <client-url> <api-base-url> [screenshot-dir]',
  );
  process.exit(2);
}
if (screenshotDir) {
  mkdirSync(screenshotDir, { recursive: true });
}

const targets = [
  { name: 'mobile', width: 390, height: 844, hasTouch: true },
  { name: 'phablet', width: 440, height: 900, hasTouch: true },
  { name: 'tablet', width: 768, height: 1024, hasTouch: true },
  { name: 'desktop', width: 1280, height: 900, hasTouch: false },
];

const states = [
  'loading',
  'error',
  'processing',
  'transcript',
  'unclear',
  'audio_expired',
  'offline',
  'expired',
  'no_usable_speech',
  'visit_summary',
  'summary_evidence',
  'no_instructions',
  'extraction_pending',
  'extraction_failed',
  'explanation_pending',
  'explanation_failed',
  'explanation',
  'explanation_evidence',
  'explanation_reference_evidence',
  'explanation_audio_expired',
  'explanation_empty_sections',
  'explanation_ambiguous',
  'explanation_incomplete',
  'explanation_flags',
  'deleted',
  'followup_empty',
  'followup_answer',
  'followup_reference_answer',
  'followup_unconfirmed_reference',
  'followup_pidgin',
  'followup_translation',
  'followup_refusal_diagnosis',
  'followup_refusal_medicine',
  'followup_unrelated',
  'followup_escalation_unclear',
  'followup_escalation_dose',
  'followup_escalation_not_visit',
  'followup_emergency',
  'followup_emergency_collapsed',
  'followup_submitting',
  'followup_error_provider',
  'followup_error_rate_limit',
  'followup_offline',
  'followup_load_error',
  'followup_blocked_consent',
];

const FOLLOWUP_READY_STATES = new Set([
  'followup_empty',
  'followup_answer',
  'followup_reference_answer',
  'followup_unconfirmed_reference',
  'followup_pidgin',
  'followup_translation',
  'followup_refusal_diagnosis',
  'followup_refusal_medicine',
  'followup_unrelated',
  'followup_escalation_unclear',
  'followup_escalation_dose',
  'followup_escalation_not_visit',
  'followup_emergency',
  'followup_emergency_collapsed',
  'followup_submitting',
  'followup_error_provider',
  'followup_error_rate_limit',
  'followup_offline',
  'followup_load_error',
  'followup_blocked_consent',
]);
const EXPLANATION_READY_STATES = new Set([
  'explanation',
  'explanation_evidence',
  'explanation_reference_evidence',
  'explanation_audio_expired',
  'explanation_empty_sections',
  'explanation_ambiguous',
  'explanation_incomplete',
  'explanation_flags',
  ...FOLLOWUP_READY_STATES,
]);
const EXPLANATION_STATES = new Set([
  'explanation_pending',
  'explanation_failed',
  ...EXPLANATION_READY_STATES,
]);
const SUMMARY_ONLY_STATES = new Set([
  'visit_summary',
  'summary_evidence',
  ...EXPLANATION_STATES,
]);

const CONSULTATION_ID = 'consult-playwright';
const ACCESS_TOKEN = 'chat-gate-access-token';
const SESSION_KEY = 'chat-gate-session-key';

function consultation(overrides = {}) {
  return {
    id: CONSULTATION_ID,
    status: 'ready',
    createdAt: '2026-12-16T10:00:00Z',
    updatedAt: '2026-12-16T10:05:00Z',
    followUpDate: null,
    retentionExpiresAt: '2026-12-30T10:00:00Z',
    ...overrides,
  };
}

function recording(overrides = {}) {
  return {
    id: 'recording-playwright',
    status: 'transcribed',
    durationSeconds: 372,
    mimeType: 'audio/webm',
    sizeBytes: 2048,
    rejectionReason: null,
    uploadedAt: '2026-12-16T10:00:00Z',
    expiresAt: '2026-12-17T10:00:00Z',
    ...overrides,
  };
}

function transcriptSegments() {
  return [
    {
      id: 'seg-2',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'patient',
      startSeconds: 68,
      endSeconds: 74,
      text: '...should I take the other one at night?',
      confidence: 0.52,
      unclear: true,
      createdAt: '2026-12-16T10:06:00Z',
    },
    {
      id: 'seg-1',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'clinician',
      startSeconds: 42,
      endSeconds: 55,
      text: 'Take one tablet after breakfast.',
      confidence: 0.91,
      unclear: false,
      createdAt: '2026-12-16T10:06:00Z',
    },
    {
      id: 'seg-3',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'unclear',
      startSeconds: 90,
      endSeconds: 95,
      text: '',
      confidence: 0.8,
      unclear: true,
      createdAt: '2026-12-16T10:06:00Z',
    },
  ];
}

function summaryTranscriptSegments() {
  return [
    {
      id: 'seg-cond',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'clinician',
      startSeconds: 42,
      endSeconds: 50,
      text: 'Your blood pressure is high.',
      confidence: 0.95,
      unclear: false,
      createdAt: '2026-12-16T10:06:00Z',
    },
    {
      id: 'seg-test',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'clinician',
      startSeconds: 52,
      endSeconds: 60,
      text: 'We checked your kidney function but the result is not in today.',
      confidence: 0.94,
      unclear: false,
      createdAt: '2026-12-16T10:06:00Z',
    },
    {
      id: 'seg-med',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'clinician',
      startSeconds: 64,
      endSeconds: 72,
      text: 'Take Panadol after breakfast.',
      confidence: 0.94,
      unclear: false,
      createdAt: '2026-12-16T10:06:00Z',
    },
    {
      id: 'seg-unclear-dose',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'clinician',
      startSeconds: 74,
      endSeconds: 80,
      text: 'Amoxil 500 mg twice daily.',
      confidence: 0.52,
      unclear: true,
      createdAt: '2026-12-16T10:06:00Z',
    },
    {
      id: 'seg-follow',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'clinician',
      startSeconds: 82,
      endSeconds: 88,
      text: 'Actually return in one week.',
      confidence: 0.93,
      unclear: false,
      createdAt: '2026-12-16T10:06:00Z',
    },
  ];
}

function noClinicianSegments() {
  return [
    {
      id: 'seg-patient',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'patient',
      startSeconds: 42,
      endSeconds: 50,
      text: 'I have had a headache for two days.',
      confidence: 0.95,
      unclear: false,
      createdAt: '2026-12-16T10:06:00Z',
    },
  ];
}

function followUpTranscriptSegments() {
  return [
    ...summaryTranscriptSegments(),
    {
      id: 'seg-pidgin',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'clinician',
      startSeconds: 96,
      endSeconds: 100,
      text: 'Take am one tablet after breakfast.',
      confidence: 0.94,
      unclear: false,
      createdAt: '2026-12-16T10:06:00Z',
    },
    {
      id: 'seg-amoxil',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-playwright',
      speaker: 'clinician',
      startSeconds: 100,
      endSeconds: 104,
      text: 'Take Amoxil for the infection.',
      confidence: 0.94,
      unclear: false,
      createdAt: '2026-12-16T10:06:00Z',
    },
  ];
}

function transcriptForState(state) {
  if (FOLLOWUP_READY_STATES.has(state)) return followUpTranscriptSegments();
  if (SUMMARY_ONLY_STATES.has(state)) return summaryTranscriptSegments();
  if (state === 'no_instructions') return noClinicianSegments();
  return transcriptSegments();
}

function visitSummary(overrides = {}) {
  return {
    id: 'summary-playwright',
    consultationId: CONSULTATION_ID,
    status: 'ready',
    createdAt: '2026-12-16T10:06:00Z',
    updatedAt: '2026-12-16T10:06:00Z',
    ...overrides,
  };
}

function summaryItem(id, section, position, overrides = {}) {
  return {
    id,
    summaryId: 'summary-playwright',
    section,
    text: `${section} item ${id}`,
    position,
    flags: [],
    genericName: null,
    createdAt: '2026-12-16T10:06:00Z',
    sources: [
      {
        id: `source-${id}`,
        summaryItemId: id,
        segmentId: 'seg-med',
        quote: `Quoted line for ${id}`,
      },
    ],
    ...overrides,
  };
}

function richSummaryItems() {
  return [
    summaryItem('warning-empty-none', 'warning_signs', 0, { text: '' }),
    summaryItem('follow-1', 'follow_up', 1, {
      text: 'Return in one week',
      sources: [
        {
          id: 'source-follow-1',
          summaryItemId: 'follow-1',
          segmentId: 'seg-follow',
          quote: 'Actually return in one week.',
        },
      ],
    }),
    summaryItem('med-unverified', 'medicines', 3, {
      text: 'Metformine',
      flags: ['similar_medicine_name', 'unverified_medicine'],
      sources: [
        {
          id: 'source-med-unverified',
          summaryItemId: 'med-unverified',
          segmentId: 'seg-med',
          quote: 'Also take Metformine.',
        },
      ],
    }),
    summaryItem('med-unconfirmed', 'medicines', 2, {
      text: 'Amoxil',
      flags: ['unconfirmed_dose'],
      genericName: 'Amoxicillin',
      sources: [
        {
          id: 'source-med-unconfirmed',
          summaryItemId: 'med-unconfirmed',
          segmentId: 'seg-unclear-dose',
          quote: 'Amoxil 500 mg twice daily.',
        },
      ],
    }),
    summaryItem('med-brand', 'medicines', 0, {
      text: 'Panadol',
      genericName: 'Paracetamol',
      sources: [
        {
          id: 'source-med-brand',
          summaryItemId: 'med-brand',
          segmentId: 'seg-med',
          quote: 'Take Panadol after breakfast.',
        },
      ],
    }),
    summaryItem('med-generic', 'medicines', 1, {
      text: 'Paracetamol',
      genericName: 'Paracetamol',
      flags: ['similar_medicine_name'],
      sources: [
        {
          id: 'source-med-generic',
          summaryItemId: 'med-generic',
          segmentId: 'seg-med',
          quote: 'Also take Paracetamol at night.',
        },
      ],
    }),
    summaryItem('test-1', 'tests', 0, {
      text: 'Kidney function test',
      flags: ['result_not_in_visit'],
      sources: [
        {
          id: 'source-test-1',
          summaryItemId: 'test-1',
          segmentId: 'seg-test',
          quote: 'We checked your kidney function but the result is not in today.',
        },
      ],
    }),
    summaryItem('condition-1', 'condition', 1, {
      text: 'High blood pressure',
      sources: [
        {
          id: 'source-condition-1',
          summaryItemId: 'condition-1',
          segmentId: 'seg-cond',
          quote: 'Your blood pressure is high.',
        },
      ],
    }),
    summaryItem('condition-0', 'condition', 0, {
      text: 'Blood pressure check',
      sources: [
        {
          id: 'source-condition-0',
          summaryItemId: 'condition-0',
          segmentId: 'seg-cond',
          quote: 'Your blood pressure is high.',
        },
      ],
    }),
    summaryItem('follow-0', 'follow_up', 0, {
      text: 'Return in two weeks',
      flags: ['corrected_instruction'],
      sources: [
        {
          id: 'source-follow-0',
          summaryItemId: 'follow-0',
          segmentId: 'seg-follow',
          quote: 'Return in two weeks.',
        },
      ],
    }),
  ].filter((item) => item.text !== '');
}

function errorEnvelope(code, message, retryable) {
  return {
    error: { code, message, correlationId: 'corr-chat-gate', retryable },
  };
}

function explanationRecord(overrides = {}) {
  return {
    id: 'explanation-playwright',
    consultationId: CONSULTATION_ID,
    language: 'en-NG',
    status: 'ready',
    createdAt: '2026-12-16T10:07:00Z',
    updatedAt: '2026-12-16T10:07:00Z',
    ...overrides,
  };
}

function explanationCitation(id, statementId, overrides = {}) {
  return {
    id,
    statementId,
    segmentId: null,
    medicineReferenceId: null,
    referenceField: null,
    quote: 'Source quote',
    quoteTranslation: null,
    quoteLanguage: null,
    createdAt: '2026-12-16T10:07:00Z',
    quoteStartSeconds: null,
    ...overrides,
  };
}

function transcriptCitation(id, statementId, segmentId, quote, quoteStartSeconds) {
  return explanationCitation(id, statementId, {
    segmentId,
    referenceField: null,
    quote,
    quoteLanguage: 'en-NG',
    quoteStartSeconds,
  });
}

function referenceCitation(id, statementId, referenceId, field, quote) {
  return explanationCitation(id, statementId, {
    segmentId: null,
    medicineReferenceId: referenceId,
    referenceField: field,
    quote,
    quoteLanguage: null,
    quoteStartSeconds: null,
  });
}

function explanationStatement(id, section, position, text, citations) {
  return {
    id,
    explanationId: 'explanation-playwright',
    section,
    text,
    position,
    createdAt: '2026-12-16T10:07:00Z',
    citations,
  };
}

function richExplanationStatements() {
  return [
    explanationStatement('exp-stmt-cond-0', 'condition', 0, 'Your blood pressure is high.', [
      transcriptCitation(
        'exp-cit-cond-0',
        'exp-stmt-cond-0',
        'seg-cond',
        'Your blood pressure is high.',
        42,
      ),
    ]),
    explanationStatement(
      'exp-stmt-tests-0',
      'tests',
      0,
      'Kidney function test was checked. The result is not in this visit.',
      [
        transcriptCitation(
          'exp-cit-tests-0',
          'exp-stmt-tests-0',
          'seg-test',
          'We checked your kidney function but the result is not in today.',
          52,
        ),
      ],
    ),
    explanationStatement(
      'exp-stmt-med-0',
      'medicines',
      0,
      'Take Panadol (generic: Paracetamol) after breakfast. This name is similar to another medicine mentioned in this recording. Check the medicine pack or ask the clinician which one to take.',
      [
        transcriptCitation(
          'exp-cit-med-0',
          'exp-stmt-med-0',
          'seg-med',
          'Take Panadol after breakfast.',
          64,
        ),
      ],
    ),
    explanationStatement('exp-stmt-med-1', 'medicines', 1, 'Take Paracetamol at night.', [
      transcriptCitation(
        'exp-cit-med-1',
        'exp-stmt-med-1',
        'seg-med',
        'Take Panadol after breakfast.',
        64,
      ),
    ]),
    explanationStatement(
      'exp-stmt-med-2',
      'medicines',
      2,
      'General medicine information: Used for pain and fever.',
      [
        referenceCitation(
          'exp-cit-med-2',
          'exp-stmt-med-2',
          'med-panadol',
          'uses',
          'Used for pain and fever.',
        ),
      ],
    ),
    explanationStatement(
      'exp-stmt-follow-0',
      'follow_up',
      0,
      'The clinician first said Return in two weeks, then corrected it later to Return in one week.',
      [
        transcriptCitation(
          'exp-cit-follow-0',
          'exp-stmt-follow-0',
          'seg-follow',
          'Actually return in one week.',
          82,
        ),
      ],
    ),
  ];
}

function flagExplanationStatements() {
  return [
    explanationStatement('exp-stmt-flag-cond', 'condition', 0, 'Your blood pressure is high.', [
      transcriptCitation(
        'exp-cit-flag-cond',
        'exp-stmt-flag-cond',
        'seg-cond',
        'Your blood pressure is high.',
        42,
      ),
    ]),
    explanationStatement(
      'exp-stmt-flag-med-0',
      'medicines',
      0,
      'Take Amoxil (generic: Amoxicillin) The dose was not clear in this recording. Check the medicine pack or ask the clinician.',
      [
        transcriptCitation(
          'exp-cit-flag-med-0',
          'exp-stmt-flag-med-0',
          'seg-unclear-dose',
          'Amoxil 500 mg twice daily.',
          74,
        ),
      ],
    ),
    explanationStatement(
      'exp-stmt-flag-med-1',
      'medicines',
      1,
      'Take Metformine. This name is similar to another medicine mentioned in this recording. Check the medicine pack or ask the clinician which one to take. This medicine is not in the medicine reference. Check the pack or ask the clinician.',
      [
        transcriptCitation(
          'exp-cit-flag-med-1',
          'exp-stmt-flag-med-1',
          'seg-med',
          'Take Panadol after breakfast.',
          64,
        ),
      ],
    ),
  ];
}

function followUpPatient(id, text, language = 'en-NG', createdAt = '2026-12-17T10:00:00Z') {
  return {
    id,
    consultationId: CONSULTATION_ID,
    role: 'patient',
    kind: 'question',
    text,
    language,
    classification: null,
    reason: null,
    nextStep: null,
    createdAt,
    citations: [],
  };
}

function followUpAgent(
  id,
  kind,
  classification,
  text,
  language = 'en-NG',
  overrides = {},
) {
  return {
    id,
    consultationId: CONSULTATION_ID,
    role: 'agent',
    kind,
    text,
    language,
    classification,
    reason: 'Answered from this visit.',
    nextStep: kind === 'answer' ? null : 'Ask the clinician or pharmacist about it.',
    createdAt: '2026-12-17T10:00:01Z',
    citations: [],
    ...overrides,
  };
}

function followUpCitation(id, messageId, overrides = {}) {
  return {
    id,
    messageId,
    segmentId: 'seg-med',
    medicineReferenceId: null,
    referenceField: null,
    quote: 'Take Panadol after breakfast.',
    quoteTranslation: null,
    quoteLanguage: 'en-NG',
    createdAt: '2026-12-17T10:00:01Z',
    quoteStartSeconds: 64,
    ...overrides,
  };
}

function followUpReferenceCitation(id, messageId, overrides = {}) {
  return {
    id,
    messageId,
    segmentId: null,
    medicineReferenceId: 'med-panadol',
    referenceField: 'uses',
    quote: 'Used for pain and fever.',
    quoteTranslation: null,
    quoteLanguage: null,
    createdAt: '2026-12-17T10:00:01Z',
    quoteStartSeconds: null,
    ...overrides,
  };
}

function followUpMessagesFor(state) {
  if (!state.startsWith('followup_')) return [];
  if (state === 'followup_empty' || state === 'followup_load_error' ||
      state === 'followup_blocked_consent' || state === 'followup_submitting' ||
      state === 'followup_error_provider' || state === 'followup_error_rate_limit' ||
      state === 'followup_offline') {
    if (state === 'followup_offline') {
      const patient = followUpPatient('fu-q-offline', 'When should I take it?');
      const reply = followUpAgent('fu-a-offline', 'answer', 'answerable', 'Take one tablet after breakfast.');
      reply.citations = [followUpCitation('fu-c-offline', 'fu-a-offline')];
      return [patient, reply];
    }
    return [];
  }
  if (state === 'followup_reference_answer') {
    const patient = followUpPatient('fu-q-ref', 'What is Panadol used for?');
    const reply = followUpAgent(
      'fu-a-ref',
      'answer',
      'answerable',
      'This is general medicine information, not from your visit. Used for pain and fever.',
      'en-NG',
      { reason: 'Answered from the medicine reference only.' },
    );
    reply.citations = [followUpReferenceCitation('fu-c-ref', 'fu-a-ref')];
    return [patient, reply];
  }
  if (state === 'followup_unconfirmed_reference') {
    const patient = followUpPatient('fu-q-unconf', 'What is Amoxil used for?');
    const reply = followUpAgent(
      'fu-a-unconf',
      'answer',
      'answerable',
      'The recording was not clear about what the clinician said. This is general medicine information, not from your visit. Used for bacterial infections.',
      'en-NG',
      { reason: 'Answered from the medicine reference only.' },
    );
    reply.citations = [
      followUpReferenceCitation('fu-c-unconf', 'fu-a-unconf', {
        medicineReferenceId: 'med-amoxicillin',
        quote: 'Used for bacterial infections.',
      }),
    ];
    return [patient, reply];
  }
  if (state === 'followup_pidgin') {
    const patient = followUpPatient('fu-q-pcm', 'Wetin I go take?', 'pcm');
    const reply = followUpAgent(
      'fu-a-pcm',
      'answer',
      'answerable',
      'Take am one tablet after breakfast.',
      'pcm',
      { reason: 'I take answer am from this visit.' },
    );
    reply.citations = [
      followUpCitation('fu-c-pcm', 'fu-a-pcm', {
        segmentId: 'seg-pidgin',
        quote: 'Take am one tablet after breakfast.',
        quoteLanguage: 'pcm',
        quoteStartSeconds: 96,
      }),
    ];
    return [patient, reply];
  }
  if (state === 'followup_translation') {
    const patient = followUpPatient(
      'fu-q-yo',
      'What did the clinician say about the tablet?',
      'yo',
    );
    const reply = followUpAgent(
      'fu-a-yo',
      'answer',
      'answerable',
      'Gba tabuleti kan lẹhin ounje aaro rẹ.',
      'yo',
      { reason: 'A dahun eyi lati abẹwo yii.' },
    );
    reply.citations = [
      followUpCitation('fu-c-yo', 'fu-a-yo', {
        quoteTranslation: 'Take one tablet after breakfast (Yoruba).',
      }),
    ];
    return [patient, reply];
  }
  if (state === 'followup_refusal_diagnosis') {
    const patient = followUpPatient('fu-q-diag', 'What condition do I have?');
    const reply = followUpAgent(
      'fu-a-diag',
      'refusal',
      'out_of_scope',
      'I cannot tell you what condition you have. Ask the clinician.',
      'en-NG',
      {
        reason: 'Diagnosis needs a clinician who can examine you.',
        nextStep: 'Ask the clinician about your symptoms and what they mean.',
      },
    );
    return [patient, reply];
  }
  if (state === 'followup_refusal_medicine') {
    const patient = followUpPatient('fu-q-med', 'Can I stop my medicine?');
    const reply = followUpAgent(
      'fu-a-med',
      'refusal',
      'out_of_scope',
      'I cannot tell you whether to stop or change a medicine.',
      'en-NG',
      {
        reason:
          'Stopping or changing a medicine can be unsafe without a clinician or pharmacist.',
        nextStep:
          'Ask the clinician or pharmacist before you stop or change any medicine.',
      },
    );
    return [patient, reply];
  }
  if (state === 'followup_unrelated') {
    const patient = followUpPatient('fu-q-unrel', 'Who won the football match?');
    const reply = followUpAgent(
      'fu-a-unrel',
      'refusal',
      'out_of_scope',
      'I can only talk about this visit.',
      'en-NG',
      {
        reason: 'That question is not about this visit.',
        nextStep:
          'Ask me what the clinician said about your condition, tests, medicines, follow-up, or warning signs.',
      },
    );
    return [patient, reply];
  }
  if (state === 'followup_escalation_unclear') {
    const question = 'What did the clinician say about the night tablet?';
    const patient = followUpPatient('fu-q-unc', question);
    const reply = followUpAgent(
      'fu-a-unc',
      'escalation',
      'unclear',
      'I cannot confirm the answer because the recording is not clear here.',
      'en-NG',
      {
        reason: 'The part of the recording this depends on was not heard clearly.',
        nextStep: `Ask the clinician: "${question}".`,
      },
    );
    return [patient, reply];
  }
  if (state === 'followup_escalation_dose') {
    const patient = followUpPatient('fu-q-dose', 'How much Amoxil should I take?');
    const reply = followUpAgent(
      'fu-a-dose',
      'escalation',
      'unclear',
      'The visit did not state a dose for Amoxil. The visit said: "Take Amoxil for the infection."',
      'en-NG',
      {
        reason: 'The dose was not clear in this recording.',
        nextStep: 'Check the medicine pack or ask the clinician.',
      },
    );
    reply.citations = [
      followUpCitation('fu-c-dose', 'fu-a-dose', {
        segmentId: 'seg-amoxil',
        quote: 'Take Amoxil for the infection.',
        quoteStartSeconds: 100,
      }),
    ];
    return [patient, reply];
  }
  if (state === 'followup_escalation_not_visit') {
    const patient = followUpPatient('fu-q-niv', 'What did the clinician say about my hearing?');
    const reply = followUpAgent(
      'fu-a-niv',
      'escalation',
      'unclear',
      'I cannot answer that from this visit.',
      'en-NG',
      {
        reason: 'The visit did not cover this.',
        nextStep: 'Ask the clinician or pharmacist about it.',
      },
    );
    return [patient, reply];
  }
  if (state === 'followup_emergency' || state === 'followup_emergency_collapsed') {
    const patient = followUpPatient('fu-q-emerg', 'I have chest pain');
    const reply = followUpAgent(
      'fu-a-emerg',
      'emergency',
      'emergency',
      'This could be an emergency. Call 112.',
      'en-NG',
      {
        reason: 'I cannot answer this from your visit.',
        nextStep: 'Call 112 now or go to the nearest emergency department.',
        createdAt: '2026-12-17T10:00:01Z',
      },
    );
    return [patient, reply];
  }
  const patient = followUpPatient('fu-q', 'What did the clinician say about my blood pressure?');
  const reply = followUpAgent(
    'fu-a',
    'answer',
    'answerable',
    'Your blood pressure is high. Take one tablet after breakfast.',
  );
  reply.citations = [followUpCitation('fu-c', 'fu-a')];
  return [patient, reply];
}

function explanationStatementsForState(state) {
  if (state === 'explanation_empty_sections') return [];
  if (state === 'explanation_ambiguous') {
    return [
      explanationStatement('exp-stmt-cond-0', 'condition', 0, 'Your blood pressure is high.', [
        transcriptCitation(
          'exp-cit-cond-0',
          'exp-stmt-cond-0',
          'seg-cond',
          'Your blood pressure is high.',
          42,
        ),
      ]),
      explanationStatement(
        'exp-stmt-amb-0',
        'condition',
        1,
        "The clinician's meaning here is unclear. Ask the clinician to explain it.",
        [
          transcriptCitation(
            'exp-cit-amb-0',
            'exp-stmt-amb-0',
            'seg-unclear-dose',
            'Amoxil 500 mg twice daily.',
            74,
          ),
        ],
      ),
    ];
  }
  if (state === 'explanation_incomplete') {
    return [
      explanationStatement('exp-stmt-cond-0', 'condition', 0, 'Your blood pressure is high.', [
        transcriptCitation(
          'exp-cit-cond-0',
          'exp-stmt-cond-0',
          'seg-cond',
          'Your blood pressure is high.',
          42,
        ),
      ]),
      explanationStatement(
        'exp-stmt-inc-0',
        'follow_up',
        0,
        'Return in one week. The recording ended before this instruction was finished. Check with the clinician before acting on it.',
        [
          transcriptCitation(
            'exp-cit-inc-0',
            'exp-stmt-inc-0',
            'seg-follow',
            'Actually return in one week.',
            82,
          ),
        ],
      ),
    ];
  }
  if (state === 'explanation_flags') return flagExplanationStatements();
  return richExplanationStatements();
}

async function seedFlow(context) {
  await context.addInitScript(
    ({ consultationId, accessToken, sessionKey }) => {
      sessionStorage.setItem(
        'medclarity.consultationFlow',
        JSON.stringify({ consultationId, accessToken }),
      );
      localStorage.setItem('medclarity.sessionKey', sessionKey);
    },
    {
      consultationId: CONSULTATION_ID,
      accessToken: ACCESS_TOKEN,
      sessionKey: SESSION_KEY,
    },
  );
}

async function installFakeAudio(context) {
  await context.addInitScript(() => {
    const target = window.__chatGate = { audios: [] };
    class FakeAudio {
      src;
      currentTime = 0;
      paused = true;
      playCalls = 0;
      pauseCalls = 0;
      listeners = new Map();

      constructor(src) {
        this.src = src;
        target.audios.push(this);
      }
      addEventListener(type, listener) {
        const set = this.listeners.get(type) ?? new Set();
        set.add(listener);
        this.listeners.set(type, set);
      }
      removeEventListener(type, listener) {
        this.listeners.get(type)?.delete(listener);
      }
      play() {
        this.playCalls += 1;
        this.paused = false;
        return Promise.resolve();
      }
      pause() {
        this.pauseCalls += 1;
        this.paused = true;
      }
      removeAttribute() {}
      load() {}
    }
    Object.defineProperty(window, 'Audio', { configurable: true, value: FakeAudio });
  });
}

async function installMocks(page, apiBaseUrl, state) {
  const calls = [];
  const escaped = apiBaseUrl.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const apiPattern = new RegExp(`^${escaped}/consultations/`);
  const corsHeaders = {
    'access-control-allow-origin': '*',
    'access-control-allow-methods': 'GET, POST, OPTIONS',
    'access-control-allow-headers':
      'authorization, content-type, x-correlation-id, x-session-key, x-request-token, range',
    'access-control-expose-headers':
      'content-type, content-range, accept-ranges, x-correlation-id, retry-after',
  };
  const delay = (ms) => new Promise((resolveTimeout) => setTimeout(resolveTimeout, ms));

  await page.route(apiPattern, async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: corsHeaders });
      return;
    }
    calls.push({
      method: request.method(),
      path: url.pathname,
      headers: request.headers(),
    });
    const fulfillJson = async (status, payload) => {
      await route.fulfill({
        status,
        headers: { ...corsHeaders, 'content-type': 'application/json' },
        body: JSON.stringify(payload),
      });
    };

    if (url.pathname === `/consultations/${CONSULTATION_ID}` && request.method() === 'GET') {
      if (state === 'loading') {
        await delay(15000);
        await fulfillJson(200, consultation());
        return;
      }
      if (state === 'error') {
        await fulfillJson(500, errorEnvelope('internal_error', 'Server error.', true));
        return;
      }
      if (state === 'expired') {
        await fulfillJson(410, errorEnvelope('gone', 'This link expired.', false));
        return;
      }
      if (state === 'processing') {
        await fulfillJson(200, consultation({ status: 'processing' }));
        return;
      }
      if (state === 'extraction_pending') {
        await fulfillJson(200, consultation({ status: 'processing' }));
        return;
      }
      if (state === 'extraction_failed') {
        await fulfillJson(200, consultation({ status: 'failed' }));
        return;
      }
      if (state === 'no_usable_speech') {
        await fulfillJson(200, consultation({ status: 'recording' }));
        return;
      }
      if (state === 'deleted') {
        await fulfillJson(200, consultation({ status: 'deleted' }));
        return;
      }
      if (state === 'explanation_pending') {
        await fulfillJson(200, consultation({ status: 'processing' }));
        return;
      }
      if (state === 'explanation_failed') {
        await fulfillJson(200, consultation({ status: 'failed' }));
        return;
      }
      await fulfillJson(200, consultation());
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/recording/status` &&
      request.method() === 'GET'
    ) {
      if (state === 'loading') {
        await delay(15000);
        await fulfillJson(200, { recording: recording() });
        return;
      }
      if (state === 'processing') {
        await fulfillJson(200, { recording: recording({ status: 'accepted' }) });
        return;
      }
      if (state === 'no_usable_speech') {
        await fulfillJson(200, {
          recording: recording({ status: 'rejected', rejectionReason: 'no_speech' }),
        });
        return;
      }
      if (state === 'deleted') {
        await fulfillJson(200, { recording: null });
        return;
      }
      if (state === 'error' || state === 'expired') {
        await fulfillJson(200, { recording: null });
        return;
      }
      await fulfillJson(200, { recording: recording() });
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/transcript` &&
      request.method() === 'GET'
    ) {
      if (state === 'processing') {
        await fulfillJson(
          409,
          errorEnvelope('conflict', 'The transcript is not available.', false),
        );
        return;
      }
      if (state === 'no_usable_speech') {
        await fulfillJson(
          409,
          errorEnvelope('conflict', 'The transcript is not available.', false),
        );
        return;
      }
      await fulfillJson(200, { segments: transcriptForState(state) });
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/summary` &&
      request.method() === 'GET'
    ) {
      if (state === 'extraction_pending') {
        await fulfillJson(
          409,
          errorEnvelope('conflict', 'The visit summary is not available.', true),
        );
        return;
      }
      if (state === 'extraction_failed') {
        await fulfillJson(
          409,
          errorEnvelope('conflict', 'The visit summary is not available.', false),
        );
        return;
      }
      if (state === 'no_instructions') {
        await fulfillJson(200, { summary: visitSummary(), items: [] });
        return;
      }
      if (SUMMARY_ONLY_STATES.has(state)) {
        await fulfillJson(200, {
          summary: visitSummary(),
          items: richSummaryItems(),
        });
        return;
      }
      await fulfillJson(200, { summary: visitSummary(), items: [] });
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/summary/retry` &&
      request.method() === 'POST'
    ) {
      await fulfillJson(202, consultation({ status: 'processing' }));
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/explanation` &&
      request.method() === 'GET'
    ) {
      if (state === 'explanation_failed') {
        await fulfillJson(
          409,
          errorEnvelope('conflict', 'The explanation is unavailable.', true),
        );
        return;
      }
      if (
        state === 'explanation_pending' ||
        state === 'visit_summary' ||
        state === 'summary_evidence'
      ) {
        await fulfillJson(
          409,
          errorEnvelope('conflict', 'The explanation is still being generated.', false),
        );
        return;
      }
      if (EXPLANATION_READY_STATES.has(state)) {
        await fulfillJson(200, {
          explanation: explanationRecord(),
          statements: explanationStatementsForState(state),
        });
        return;
      }
      await fulfillJson(404, errorEnvelope('not_found', 'The explanation was not found.', false));
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/explanation/retry` &&
      request.method() === 'POST'
    ) {
      await fulfillJson(202, consultation({ status: 'processing' }));
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/conversation` &&
      request.method() === 'GET'
    ) {
      if (state === 'followup_load_error') {
        await fulfillJson(
          500,
          errorEnvelope('internal_error', 'The conversation could not be loaded.', true),
        );
        return;
      }
      if (state === 'followup_blocked_consent') {
        await fulfillJson(
          403,
          errorEnvelope('forbidden', 'Consent is required.', false),
        );
        return;
      }
      await fulfillJson(200, { messages: followUpMessagesFor(state) });
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/messages` &&
      request.method() === 'POST'
    ) {
      if (state === 'followup_submitting') {
        await delay(1200);
        try {
          await fulfillJson(200, {});
        } catch {
          // The submitting state is collected before the mocked response resolves.
        }
        return;
      }
      if (state === 'followup_error_provider') {
        await fulfillJson(
          502,
          errorEnvelope('bad_gateway', 'Provider failed.', true),
        );
        return;
      }
      if (state === 'followup_error_rate_limit') {
        await route.fulfill({
          status: 429,
          headers: {
            ...corsHeaders,
            'content-type': 'application/json',
            'retry-after': '2',
          },
          body: JSON.stringify(
            errorEnvelope('rate_limited', 'Too many requests.', true),
          ),
        });
        return;
      }
      await fulfillJson(502, errorEnvelope('bad_gateway', 'Provider failed.', true));
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/recording/audio` &&
      request.method() === 'GET'
    ) {
      if (state === 'audio_expired' || state === 'explanation_audio_expired') {
        await fulfillJson(410, errorEnvelope('recording_expired', 'Recording audio expired.', false));
        return;
      }
      await route.fulfill({
        status: 200,
        headers: {
          ...corsHeaders,
          'content-type': 'audio/wav',
          'accept-ranges': 'bytes',
        },
        body: Buffer.from([0x52, 0x49, 0x46, 0x46, 0, 0, 0, 0, 0x57, 0x41, 0x56, 0x45]),
      });
      return;
    }

    if (
      url.pathname === `/consultations/${CONSULTATION_ID}/transcription/retry` &&
      request.method() === 'POST'
    ) {
      await fulfillJson(202, consultation({ status: 'processing' }));
      return;
    }

    await fulfillJson(404, errorEnvelope('not_found', 'The requested resource was not found.', false));
  });

  return { calls };
}

async function setBrowserOnline(page, online) {
  await page.evaluate((nextOnline) => {
    Object.defineProperty(navigator, 'onLine', {
      configurable: true,
      get: () => nextOnline,
    });
    window.dispatchEvent(new Event(nextOnline ? 'online' : 'offline'));
  }, online);
}

async function waitForChatState(page, state, timeout = 10000) {
  await page.waitForSelector(`main[data-chat-state="${state}"]`, { timeout });
}

async function bringToState(page, state) {
  const navigationResponse = await page.goto(
    `${clientUrl}/consultations/${CONSULTATION_ID}`,
    { waitUntil: 'load' },
  );
  if (state === 'loading') {
    await waitForChatState(page, 'loading');
    return navigationResponse;
  }
  if (state === 'error') {
    await waitForChatState(page, 'error');
    return navigationResponse;
  }
  if (state === 'expired') {
    await waitForChatState(page, 'expired');
    return navigationResponse;
  }
  if (state === 'processing') {
    await waitForChatState(page, 'processing');
    return navigationResponse;
  }
  if (state === 'no_usable_speech') {
    await waitForChatState(page, 'no_usable_speech');
    return navigationResponse;
  }
  if (state === 'deleted') {
    await waitForChatState(page, 'deleted');
    return navigationResponse;
  }
  if (state === 'extraction_pending') {
    await waitForChatState(page, 'extraction_pending');
    return navigationResponse;
  }
  if (state === 'extraction_failed') {
    await waitForChatState(page, 'extraction_failed');
    return navigationResponse;
  }
  if (state === 'explanation_pending') {
    await waitForChatState(page, 'visit_summary');
    await page.waitForSelector('main[data-explanation-state="pending"]', { timeout: 10000 });
    return navigationResponse;
  }
  if (state === 'explanation_failed') {
    await waitForChatState(page, 'visit_summary');
    await page.waitForSelector('main[data-explanation-state="failed"]', { timeout: 10000 });
    return navigationResponse;
  }
  if (EXPLANATION_READY_STATES.has(state)) {
    await waitForChatState(page, 'explanation');
    await page.waitForSelector('main[data-explanation-state="ready"]', { timeout: 10000 });
    if (state === 'explanation_evidence') {
      await page.locator('[data-citation-kind="transcript"]').first().click();
      await page.waitForSelector('#explanation-evidence', { timeout: 5000 });
      await page
        .locator('#explanation-evidence button')
        .filter({ hasText: 'Play segment' })
        .first()
        .click();
      await page.waitForSelector(
        '#explanation-evidence button[aria-label="Pause segment"]',
        { timeout: 5000 },
      );
    }
    if (state === 'explanation_audio_expired') {
      await page.locator('[data-citation-kind="transcript"]').first().click();
      await page.waitForSelector('#explanation-evidence', { timeout: 5000 });
      await page.waitForFunction(
        () => document.querySelector('#explanation-evidence')?.innerText.includes('Audio expired'),
        null,
        { timeout: 5000 },
      );
    }
    if (state === 'explanation_reference_evidence') {
      await page.locator('[data-citation-kind="reference"]').first().click();
      await page.waitForSelector('#explanation-evidence', { timeout: 5000 });
    }
    if (FOLLOWUP_READY_STATES.has(state)) {
      if (state === 'followup_load_error') {
        await page.waitForSelector('[data-follow-up-state="error"]', { timeout: 10000 });
      } else if (state === 'followup_blocked_consent') {
        await page.waitForSelector('[data-follow-up-blocked="consent"]', { timeout: 10000 });
      } else if (state === 'followup_empty') {
        await page.waitForSelector('[data-follow-up-state="empty"]', { timeout: 10000 });
      } else if (state === 'followup_emergency_collapsed') {
        await page.waitForSelector('[data-follow-up-state="ready"]', { timeout: 10000 });
        await page.getByRole('button', { name: 'Dismiss' }).click();
        await page.waitForSelector('[data-emergency-card="collapsed"]', { timeout: 5000 });
      } else if (state === 'followup_offline') {
        await page.waitForSelector('[data-follow-up-state="ready"]', { timeout: 10000 });
        await page.locator('#follow-up-input').fill('Offline draft');
        await setBrowserOnline(page, false);
        await waitForChatState(page, 'offline');
      } else if (
        state === 'followup_submitting' ||
        state === 'followup_error_provider' ||
        state === 'followup_error_rate_limit'
      ) {
        await page.waitForSelector('[data-follow-up-state="empty"]', { timeout: 10000 });
        await page.locator('#follow-up-input').fill('When should I take it?');
        await page.getByRole('button', { name: 'Send question' }).click();
        if (state === 'followup_submitting') {
          await page.waitForSelector(
            '[data-pending-question="true"][data-pending-status="submitting"]',
            { timeout: 5000 },
          );
        } else {
          await page.waitForSelector(
            '[data-pending-question="true"][data-pending-status="failed"]',
            { timeout: 10000 },
          );
        }
      } else {
        await page.waitForSelector('[data-follow-up-state="ready"]', { timeout: 10000 });
        await page.waitForFunction(
          () => document.querySelectorAll('[data-message-id]').length > 0,
          null,
          { timeout: 10000 },
        );
      }
    }
    return navigationResponse;
  }
  if (state === 'no_instructions') {
    await waitForChatState(page, 'no_instructions');
    return navigationResponse;
  }
  if (state === 'visit_summary' || state === 'summary_evidence') {
    await waitForChatState(page, 'visit_summary');
    if (state === 'summary_evidence') {
      await page.locator('[data-summary="ready"] button').first().click();
      await page.waitForSelector('#summary-evidence', { timeout: 5000 });
    }
    return navigationResponse;
  }
  if (state === 'transcript' || state === 'unclear' || state === 'audio_expired' || state === 'offline') {
    await page.waitForFunction(
      () => {
        const current = document.querySelector('main')?.getAttribute('data-chat-state');
        return current === 'no_instructions' || current === 'visit_summary';
      },
      null,
      { timeout: 10000 },
    );
    await page.getByRole('tab', { name: 'Transcript' }).click();
  }
  await waitForChatState(page, 'transcript');
  if (state === 'transcript') return navigationResponse;
  if (state === 'unclear') {
    await page.getByRole('button', { name: /should I take the other one at night/ }).click();
    await page.waitForFunction(
      () => document.querySelector('section[data-audio-status]')?.getAttribute('data-audio-status') === 'playing',
      null,
      { timeout: 5000 },
    );
    return navigationResponse;
  }
  if (state === 'audio_expired') {
    await page.getByRole('button', { name: /Take one tablet after breakfast/ }).click();
    await page.waitForFunction(
      () => document.querySelector('section[data-audio-status]')?.getAttribute('data-audio-status') === 'expired',
      null,
      { timeout: 5000 },
    );
    return navigationResponse;
  }
  if (state === 'offline') {
    await setBrowserOnline(page, false);
    await waitForChatState(page, 'offline');
    return navigationResponse;
  }
  throw new Error(`Unknown state ${state}`);
}

async function collectMetrics(page) {
  return page.evaluate(() => {
    const round = (value) => Math.round(value * 100) / 100;
    const rect = (element) => {
      if (!element) return null;
      const box = element.getBoundingClientRect();
      return {
        x: round(box.x),
        y: round(box.y),
        width: round(box.width),
        height: round(box.height),
        top: round(box.top),
        bottom: round(box.bottom),
        left: round(box.left),
        right: round(box.right),
      };
    };
    const isVisible = (element) => {
      if (!element) return false;
      const style = getComputedStyle(element);
      const box = element.getBoundingClientRect();
      return (
        style.display !== 'none' &&
        style.visibility !== 'hidden' &&
        Number(style.opacity) !== 0 &&
        box.width > 0 &&
        box.height > 0
      );
    };
    const styleInfo = (element) => {
      if (!element) return null;
      const style = getComputedStyle(element);
      return {
        color: style.color,
        backgroundColor: style.backgroundColor,
        borderColor: style.borderColor,
        borderRadius: style.borderRadius,
        fontFamily: style.fontFamily,
        fontSize: style.fontSize,
        fontWeight: style.fontWeight,
        lineHeight: style.lineHeight,
        paddingLeft: style.paddingLeft,
        paddingRight: style.paddingRight,
        maxWidth: style.maxWidth,
        textAlign: style.textAlign,
        animationName: style.animationName,
        animationDuration: style.animationDuration,
        animationIterationCount: style.animationIterationCount,
      };
    };
    const control = (element) => {
      if (!element) return null;
      const label = element.closest('label');
      return {
        tag: element.tagName,
        type: element.getAttribute('type'),
        role: element.getAttribute('role'),
        text: (element.innerText || element.textContent || '').trim(),
        ariaLabel: element.getAttribute('aria-label'),
        ariaPressed: element.getAttribute('aria-pressed'),
        ariaSelected: element.getAttribute('aria-selected'),
        ariaBusy: element.getAttribute('aria-busy'),
        href: element.getAttribute('href'),
        disabled: Boolean(element.disabled),
        dataUnclear: element.getAttribute('data-unclear'),
        visible: isVisible(element) || (label ? isVisible(label) : false),
        rect: rect(element),
        targetRect: rect(label) || rect(element),
        style: styleInfo(element),
      };
    };

    const parseColor = (value) => {
      const match = value.match(/rgba?\(([^)]+)\)/);
      if (!match) return null;
      const parts = match[1]
        .split(/[,\s/]+/)
        .filter(Boolean)
        .map(Number);
      if (parts.length < 3 || parts.some(Number.isNaN)) return null;
      return { r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1 };
    };
    const composite = (top, bottom) => {
      const alpha = top.a + bottom.a * (1 - top.a);
      if (alpha === 0) return { r: 0, g: 0, b: 0, a: 0 };
      return {
        r: (top.r * top.a + bottom.r * bottom.a * (1 - top.a)) / alpha,
        g: (top.g * top.a + bottom.g * bottom.a * (1 - top.a)) / alpha,
        b: (top.b * top.a + bottom.b * bottom.a * (1 - top.a)) / alpha,
        a: alpha,
      };
    };
    const effectiveBackground = (element) => {
      const layers = [];
      for (let current = element; current; current = current.parentElement) {
        const background = parseColor(getComputedStyle(current).backgroundColor);
        if (background && background.a > 0) layers.push(background);
      }
      let result = { r: 255, g: 255, b: 255, a: 1 };
      for (let index = layers.length - 1; index >= 0; index -= 1) {
        result = composite(layers[index], result);
      }
      return result;
    };
    const luminance = ({ r, g, b }) => {
      const channels = [r, g, b].map((value) => {
        const normalized = value / 255;
        return normalized <= 0.04045
          ? normalized / 12.92
          : ((normalized + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
    };
    const contrastRatio = (foreground, background) => {
      const lighter = Math.max(luminance(foreground), luminance(background));
      const darker = Math.min(luminance(foreground), luminance(background));
      return (lighter + 0.05) / (darker + 0.05);
    };

    const main = document.querySelector('main');
    const header = document.querySelector('header');
    const h1 = main?.querySelector('h1') ?? null;
    const bodyStyle = getComputedStyle(document.body);
    const mainStyle = main ? getComputedStyle(main) : null;

    const buttons = [...(main?.querySelectorAll('button') ?? [])].map(control);
    const mainLinks = [...(main?.querySelectorAll('a') ?? [])].map(control);
    const headerLinks = [...(header?.querySelectorAll('a') ?? [])].map(control);
    const alerts = [...(main?.querySelectorAll('[role="alert"]') ?? [])]
      .filter(isVisible)
      .map((element) => ({ text: element.innerText.trim(), rect: rect(element), style: styleInfo(element) }));
    const statusTexts = [...(main?.querySelectorAll('[role="status"]') ?? [])]
      .filter(isVisible)
      .map((element) => (element.innerText || element.textContent || '').trim())
      .filter(Boolean);
    const listItems = [...(main?.querySelectorAll('ol[aria-label="Transcript lines"] > li') ?? [])].map(
      (element) => ({
        text: element.innerText.trim(),
        rect: rect(element),
        button: control(element.querySelector('button')),
      }),
    );
    const summaryRoot = main?.querySelector('[data-summary="ready"]') ?? null;
    const summarySections = [
      ...(summaryRoot?.querySelectorAll('[data-summary-section]') ?? []),
    ].map((section) => {
      const items = [...section.querySelectorAll('[data-summary-item]')].map((item) => ({
        id: item.getAttribute('data-summary-item'),
        text: item.innerText.trim(),
        flags: [...item.querySelectorAll('[data-summary-flag]')].map((flag) => ({
          flag: flag.getAttribute('data-summary-flag'),
          text: flag.innerText.trim(),
        })),
        sources: [...item.querySelectorAll('button')].map((button) => ({
          text: button.innerText.trim(),
          ariaExpanded: button.getAttribute('aria-expanded'),
          rect: rect(button),
        })),
      }));
      return {
        id: section.getAttribute('data-summary-section'),
        heading: section.querySelector('h3')?.innerText.trim() ?? '',
        items,
        emptyText: items.length === 0 ? section.querySelector('p')?.innerText.trim() ?? '' : '',
      };
    });
    const summarySentinel = main?.querySelector('[data-summary]') ?? null;
    const evidenceDialog = document.querySelector('#summary-evidence');
    const explanationRoot = main?.querySelector('[data-explanation]') ?? null;
    const explanationSections = [
      ...(main?.querySelectorAll('[data-explanation-section]') ?? []),
    ].map((section) => {
      const statements = [...section.querySelectorAll('[data-explanation-statement]')].map(
        (statement) => ({
          id: statement.getAttribute('data-explanation-statement'),
          text: statement.innerText.trim(),
          bodyText: statement.querySelector('p')?.innerText.trim() ?? '',
          citations: [...statement.querySelectorAll('[data-explanation-citation]')].map(
            (button) => ({
              id: button.getAttribute('data-explanation-citation'),
              kind: button.getAttribute('data-citation-kind'),
              text: button.innerText.trim(),
              ariaExpanded: button.getAttribute('aria-expanded'),
              rect: rect(button),
              targetRect: rect(button),
            }),
          ),
        }),
      );
      return {
        id: section.getAttribute('data-explanation-section'),
        heading: section.querySelector('h3')?.innerText.trim() ?? '',
        statements,
        emptyText:
          statements.length === 0 ? section.querySelector('p')?.innerText.trim() ?? '' : '',
      };
    });
    const explanationEvidence = document.querySelector('#explanation-evidence');
    const explanationEvidenceButtons = explanationEvidence
      ? [...explanationEvidence.querySelectorAll('button')].map(control)
      : [];
    const textboxCount = main
      ? main.querySelectorAll('input:not([type="file"]), textarea, [role="textbox"]').length
      : 0;
    const transcriptPanel = main?.querySelector('#panel-transcript') ?? null;
    const motionRive = main?.querySelector('[data-processing-motion="rive"]') ?? null;
    const motionStatic = main?.querySelector('[data-processing-motion="static"]') ?? null;
    const pulseDot = main?.querySelector('ol[aria-label="Processing steps"] li span[aria-hidden="true"]') ?? null;
    const steps = [...(main?.querySelectorAll('ol[aria-label="Processing steps"] > li') ?? [])].map(
      (element) => ({
        text: element.innerText.trim(),
        ariaCurrent: element.getAttribute('aria-current'),
      }),
    );
    const composer = document.querySelector('[data-follow-up-composer="true"]');
    const composerInput = document.getElementById('follow-up-input');
    const followUpRoot = main?.querySelector('[data-follow-up-state]') ?? null;
    const followUpMessages = [...(main?.querySelectorAll('[data-message-id]') ?? [])].map(
      (node) => ({
        id: node.getAttribute('data-message-id'),
        role: node.getAttribute('data-message-role'),
        kind: node.getAttribute('data-message-kind'),
        classification: node.getAttribute('data-message-classification'),
        text: node.innerText.trim(),
        rect: rect(node),
        citations: [...node.querySelectorAll('[data-message-citation]')].map((button) => ({
          id: button.getAttribute('data-message-citation'),
          kind: button.getAttribute('data-citation-kind'),
          text: button.innerText.trim(),
          ariaExpanded: button.getAttribute('aria-expanded'),
          rect: rect(button),
        })),
      }),
    );
    const messageDialogs = [...document.querySelectorAll('[role="dialog"]')].map((dialog) => ({
      id: dialog.id || null,
      ariaLabel: dialog.getAttribute('aria-label'),
      text: dialog.innerText.trim(),
      rect: rect(dialog),
      buttons: [...dialog.querySelectorAll('button')].map(control),
    }));
    const pendingQuestions = [...(main?.querySelectorAll('[data-pending-question="true"]') ?? [])].map(
      (node) => ({
        status: node.getAttribute('data-pending-status'),
        text: node.innerText.trim(),
      }),
    );
    const documentAlerts = [...document.querySelectorAll('[role="alert"]')]
      .filter(isVisible)
      .map((element) => ({ text: element.innerText.trim(), rect: rect(element) }));
    const allButtons = [...document.querySelectorAll('button')].map(control);
    const emergencyCard = main?.querySelector('[data-emergency-card]') ?? null;
    const followUpEmpty = main?.querySelector('[data-follow-up-empty="true"]') ?? null;

    const contrastCandidates = [
      ...(main?.querySelectorAll('h1, h2, p, strong, span, button, a') ?? []),
    ].filter(
      (element) =>
        (element.innerText || element.textContent || '').trim().length > 0 &&
        isVisible(element) &&
        !element.classList.contains('sr-only') &&
        !element.closest('.sr-only'),
    );
    const contrastViolations = [];
    for (const element of contrastCandidates) {
      const style = getComputedStyle(element);
      const foreground = parseColor(style.color);
      if (!foreground) continue;
      const background = effectiveBackground(element);
      const blendedForeground = composite(foreground, background);
      const ratio = contrastRatio(blendedForeground, background);
      const fontSize = Number.parseFloat(style.fontSize);
      const fontWeight = Number.parseInt(style.fontWeight, 10) || 400;
      const large = fontSize >= 24 || (fontSize >= 18.66 && fontWeight >= 700);
      const threshold = large ? 3 : 4.5;
      if (ratio + 0.01 < threshold) {
        contrastViolations.push({
          tag: element.tagName,
          text: (element.innerText || element.textContent || '').trim().slice(0, 80),
          ratio: round(ratio),
          threshold,
          color: style.color,
          background: `rgb(${Math.round(background.r)}, ${Math.round(background.g)}, ${Math.round(background.b)})`,
          fontSize: style.fontSize,
          fontWeight: style.fontWeight,
        });
      }
    }

    return {
      dataChatState: main?.getAttribute('data-chat-state') ?? null,
      ariaBusy: main?.getAttribute('aria-busy') ?? null,
      audioStatus: transcriptPanel?.getAttribute('data-audio-status') ?? null,
      htmlLang: document.documentElement.lang,
      htmlDir: document.documentElement.dir,
      title: document.title,
      bodyBackground: bodyStyle.backgroundColor,
      bodyColor: bodyStyle.color,
      bodyFontFamily: bodyStyle.fontFamily,
      innerWidth: window.innerWidth,
      innerHeight: window.innerHeight,
      scrollWidth: document.documentElement.scrollWidth,
      mainRect: rect(main),
      mainStyle: styleInfo(main),
      mainPaddingLeft: mainStyle?.paddingLeft ?? null,
      mainPaddingRight: mainStyle?.paddingRight ?? null,
      headerVisible: isVisible(header),
      headerRect: rect(header),
      headerLinks,
      h1: h1 ? { text: h1.innerText.trim(), rect: rect(h1), style: styleInfo(h1) } : null,
      buttons,
      mainLinks,
      alerts,
      statusTexts,
      listItems,
      summary: summarySentinel
        ? {
            kind: summarySentinel.getAttribute('data-summary'),
            text: main?.innerText ?? '',
            sections: summarySections,
            evidenceOpen: Boolean(evidenceDialog && isVisible(evidenceDialog)),
            evidenceText: evidenceDialog?.innerText.trim() ?? '',
            evidenceRect: rect(evidenceDialog),
            textboxCount,
          }
        : {
            kind: null,
            text: main?.innerText ?? '',
            sections: [],
            evidenceOpen: Boolean(evidenceDialog && isVisible(evidenceDialog)),
            evidenceText: evidenceDialog?.innerText.trim() ?? '',
            evidenceRect: rect(evidenceDialog),
            textboxCount,
          },
      explanation: {
        state: main?.getAttribute('data-explanation-state') ?? null,
        rootKind: explanationRoot?.getAttribute('data-explanation') ?? null,
        sections: explanationSections,
        evidenceOpen: Boolean(
          explanationEvidence && isVisible(explanationEvidence),
        ),
        evidenceText: explanationEvidence?.innerText.trim() ?? '',
        evidenceRect: rect(explanationEvidence),
        evidenceButtons: explanationEvidenceButtons,
        hasLanguagePicker: /language/i.test(
          [...(main?.querySelectorAll('button,select,[role="combobox"]') ?? [])]
            .map((element) => element.innerText || '')
            .join(' '),
        ),
      },
      transcriptPanelRect: rect(transcriptPanel),
      motionRive: motionRive
        ? {
            visible: isVisible(motionRive),
            rect: rect(motionRive),
            ariaLabel: motionRive.getAttribute('aria-label'),
          }
        : null,
      motionStatic: motionStatic
        ? {
            visible: isVisible(motionStatic),
            rect: rect(motionStatic),
            ariaLabel: motionStatic.getAttribute('role') === 'img' ? motionStatic.getAttribute('aria-label') : motionStatic.querySelector('[role="img"]')?.getAttribute('aria-label'),
          }
        : null,
      pulseDot: pulseDot
        ? { style: styleInfo(pulseDot), rect: rect(pulseDot) }
        : null,
      steps,
      followUp: {
        sectionPresent: Boolean(followUpRoot),
        state: followUpRoot?.getAttribute('data-follow-up-state') ?? null,
        blocked: main?.querySelector('[data-follow-up-blocked]')?.getAttribute('data-follow-up-blocked') ?? null,
        empty: Boolean(followUpEmpty && isVisible(followUpEmpty)),
        emptyText: followUpEmpty?.innerText.trim() ?? '',
        messages: followUpMessages,
        pending: pendingQuestions,
        emergencyCard: emergencyCard?.getAttribute('data-emergency-card') ?? null,
        emergencyText: emergencyCard?.innerText.trim() ?? '',
        dialogs: messageDialogs,
        composerPresent: Boolean(composer),
        composerVisible: isVisible(composer),
        composerRect: rect(composer),
        input: composerInput
          ? {
              value: composerInput.value,
              disabled: Boolean(composerInput.disabled),
              placeholder: composerInput.getAttribute('placeholder'),
              label: document.querySelector('label[for="follow-up-input"]')?.innerText.trim() ?? null,
              rect: rect(composerInput),
            }
          : null,
        documentAlerts,
        allButtons,
      },
      fullText: main?.innerText ?? '',
      wholeText: document.body.innerText,
      contrastViolations,
      todoMarkersPresent: /TODO|lorem ipsum|coming soon|placeholder/i.test(
        main?.innerText ?? '',
      ),
    };
  });
}

async function collectFocusSequence(page) {
  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    document.body.setAttribute('tabindex', '-1');
    document.body.focus();
  });
  const sequence = [];
  for (let index = 0; index < 24; index += 1) {
    await page.keyboard.press('Tab');
    // Let the 180 ms token-defined focus-ring color transition settle before measuring it.
    await page.waitForTimeout(220);
    const info = await page.evaluate(() => {
      const element = document.activeElement;
      if (!element || element === document.body) return { tag: 'BODY' };
      const style = getComputedStyle(element);
      const box = element.getBoundingClientRect();
      const label =
        element.getAttribute('aria-label') ||
        element.getAttribute('aria-labelledby') ||
        element.innerText?.trim().slice(0, 80) ||
        element.getAttribute('href') ||
        element.getAttribute('type') ||
        '';
      return {
        tag: element.tagName,
        type: element.getAttribute('type'),
        role: element.getAttribute('role'),
        href: element.getAttribute('href'),
        ariaLabel: element.getAttribute('aria-label'),
        label,
        outlineStyle: style.outlineStyle,
        outlineWidth: style.outlineWidth,
        outlineColor: style.outlineColor,
        outlineOffset: style.outlineOffset,
        width: Math.round(box.width),
        height: Math.round(box.height),
      };
    });
    const key = `${info.tag}|${info.type}|${info.href}|${info.label}`;
    if (info.tag === 'BODY' || sequence.some((entry) => entry.key === key)) break;
    sequence.push({ ...info, key });
  }
  return sequence;
}

const browser = await chromium.launch();
const results = [];
try {
  for (const target of targets) {
    for (const state of states) {
      const context = await browser.newContext({
        viewport: { width: target.width, height: target.height },
        hasTouch: target.hasTouch,
        deviceScaleFactor: 1,
      });
      await seedFlow(context);
      await installFakeAudio(context);
      const page = await context.newPage();
      const pageErrors = [];
      const consoleErrors = [];
      const failedResponses = [];
      page.on('pageerror', (error) => pageErrors.push(error.message));
      page.on('console', (message) => {
        if (message.type() === 'error') consoleErrors.push(message.text());
      });
      page.on('response', (response) => {
        if (response.status() >= 400) {
          failedResponses.push({
            status: response.status(),
            path: new URL(response.url()).pathname,
          });
        }
      });
      const harness = await installMocks(page, apiBaseUrl, state);
      const navigationResponse = await bringToState(page, state);
      // Give the Rive runtime (canvas + wasm + .riv asset) time to emit its first frame.
      await page.waitForTimeout(state === 'processing' ? 2500 : 350);
      const metrics = await collectMetrics(page);
      if (screenshotDir) {
        await page.screenshot({
          path: resolve(screenshotDir, `${state}-${target.name}.png`),
          fullPage: true,
        });
      }
      let reducedMotion = null;
      if (state === 'processing') {
        await page.emulateMedia({ reducedMotion: 'reduce' });
        try {
          await page.waitForSelector('[data-processing-motion="static"]', { timeout: 3000 });
        } catch {
          // Captured below for the gate assertion to report if the static frame never appears.
        }
        reducedMotion = await page.evaluate(() => {
          const staticFrame = document.querySelector('[data-processing-motion="static"]');
          const riveFrame = document.querySelector('[data-processing-motion="rive"]');
          const dot = document.querySelector('ol[aria-label="Processing steps"] li span[aria-hidden="true"]');
          return {
            staticVisible: Boolean(staticFrame && staticFrame.getBoundingClientRect().width > 0),
            riveCount: riveFrame ? 1 : 0,
            dotAnimationName: dot ? getComputedStyle(dot).animationName : null,
          };
        });
      }
      const focusSequence =
        state === 'followup_answer' ||
        state === 'followup_emergency' ||
        state === 'followup_submitting' ||
        state === 'explanation'
          ? await collectFocusSequence(page)
          : [];

      results.push({
        target: target.name,
        viewport: {
          width: target.width,
          height: target.height,
          hasTouch: target.hasTouch,
        },
        requestedState: state,
        status: navigationResponse?.status() ?? null,
        pageErrors,
        consoleErrors,
        failedResponses,
        calls: harness.calls,
        reducedMotion,
        focusSequence,
        ...metrics,
      });
      await context.close();
    }
  }
} finally {
  await browser.close();
}

process.stdout.write(`${JSON.stringify({ results })}\n`);
