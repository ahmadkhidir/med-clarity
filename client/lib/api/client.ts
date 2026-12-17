import type {
  AcceptedAudioMimeType,
  AskFollowUpInput,
  AskFollowUpResponse,
  CaptureClinicianConsentInput,
  ClientRecording,
  ClinicianConsentMethod,
  ConsentRecord,
  Consultation,
  ConsultationAuth,
  ConsultationListItem,
  ConsultationStatus,
  Explanation,
  ExplanationAudioPart,
  ExplanationCitation,
  ExplanationLanguage,
  ExplanationReferenceField,
  ExplanationStatementWithCitations,
  ExplanationStatus,
  GetConsentResponse,
  GetConversationResponse,
  GetExplanationAudioInput,
  GetExplanationResponse,
  GetPreferencesResponse,
  GetRecordingStatusResponse,
  GetTranscriptResponse,
  CheckPrescriptionPhotoInput,
  CheckPrescriptionPhotoResponse,
  ConfirmMedicineCheckInput,
  CreateManualMedicineCheckInput,
  GetVisitSummaryResponse,
  ListConsultationsResponse,
  ListMedicineChecksResponse,
  MedicineCheck,
  MedicineCheckFieldsInput,
  Message,
  MessageCitation,
  MessageClassification,
  MessageKind,
  MessageRole,
  MessageWithCitations,
  Preference,
  PreferenceTextSize,
  SavePreferencesInput,
  StartConsultationResponse,
  SummaryFlag,
  SummarySection,
  SummarySource,
  TranscriptSegment,
  TranscriptSpeaker,
  TranslateExplanationInput,
  TranslateExplanationResponse,
  UploadRecordingInput,
  UploadRecordingResponse,
  VisitSummary,
  VisitSummaryItem,
} from './types';

/**
 * Typed HTTP client for the frozen MedClarity contracts used by the consent, recording,
 * transcript, visit summary, and grounded explanation flows.
 *
 * Anchors: C-004-C-007, C-008-C-018, C-020-C-021, C-022-C-023, C-024-C-027, C-028,
 * FEAT-001, FEAT-002, FEAT-003, FEAT-004, FEAT-005, FEAT-006, FEAT-008, FEAT-009, FEAT-010,
 * NFR-015, NFR-020, NFR-021, NFR-035.
 */

export const DEFAULT_API_BASE_URL = 'http://localhost:8000';
export const RECORDING_AUDIO_EXPIRED_MESSAGE = 'Audio expired. The transcript is kept for 14 days.';

const ACCEPTED_AUDIO_MIME_TYPES = [
  'audio/webm',
  'audio/mp4',
  'audio/mpeg',
  'audio/wav',
] as const;
const RECORDING_STATUSES = [
  'uploaded',
  'accepted',
  'rejected',
  'transcribed',
  'deleted',
] as const;
const RECORDING_REJECTION_REASONS = [
  'microphone_denied',
  'no_speech',
  'too_long',
  'unsupported_format',
  'upload_failed',
] as const;
const CONSULTATION_STATUSES = [
  'consent_pending',
  'recording',
  'processing',
  'ready',
  'failed',
  'deleted',
] as const;
const TRANSCRIPT_SPEAKERS = ['clinician', 'patient', 'unclear'] as const;
const VISIT_SUMMARY_STATUSES = ['pending', 'ready', 'failed'] as const;
const SUMMARY_SECTIONS = [
  'condition',
  'tests',
  'medicines',
  'follow_up',
  'warning_signs',
] as const;
const SUMMARY_FLAGS = [
  'unconfirmed_dose',
  'corrected_instruction',
  'result_not_in_visit',
  'similar_medicine_name',
  'unverified_medicine',
] as const;
const EXPLANATION_LANGUAGES = ['en-NG', 'pcm', 'ha', 'yo', 'ig'] as const;
const PREFERENCE_TEXT_SIZES = ['default', 'large', 'xlarge'] as const;
const EXPLANATION_STATUSES = ['pending', 'ready', 'failed'] as const;
const EXPLANATION_REFERENCE_FIELDS = ['uses', 'warnings', 'dose'] as const;
const MESSAGE_ROLES = ['patient', 'agent'] as const;
const MESSAGE_KINDS = ['question', 'answer', 'refusal', 'escalation', 'emergency'] as const;
const MESSAGE_CLASSIFICATIONS = [
  'answerable',
  'unclear',
  'out_of_scope',
  'emergency',
] as const;
const MAX_MESSAGE_TEXT_LENGTH = 4000;
const MAX_MESSAGE_REASON_LENGTH = 1000;
const MAX_MESSAGE_NEXT_STEP_LENGTH = 1000;
const MAX_MESSAGE_CITATION_QUOTE_LENGTH = 2000;
const MAX_REQUEST_TOKEN_LENGTH = 128;
const MAX_EXPLANATION_TEXT_LENGTH = 4000;
const MAX_EXPLANATION_QUOTE_LENGTH = 2000;
const MAX_SUMMARY_TEXT_LENGTH = 2000;
const MAX_SUMMARY_GENERIC_NAME_LENGTH = 200;
const MAX_TRANSCRIPT_SECONDS = 600;
const MAX_TRANSCRIPT_TEXT_LENGTH = 4000;
const MAX_RECORDING_DURATION_SECONDS = 600;
const MAX_RECORDING_SIZE_BYTES = 26214400;
const MEDICINE_CHECK_STATUSES = [
  'pending',
  'confirmed',
  'mismatch',
  'unverified',
] as const;
const ACCEPTED_PHOTO_MIME_TYPES = ['image/jpeg', 'image/png', 'image/webp'] as const;
const MAX_PHOTO_SIZE_BYTES = 10485760;
const MAX_MEDICINE_NAME_LENGTH = 200;
const MAX_MEDICINE_STRENGTH_LENGTH = 100;
const MAX_MEDICINE_PRINTED_DOSE_LENGTH = 200;
const MAX_PHOTO_OBJECT_KEY_LENGTH = 256;

export type ApiErrorKind = 'http' | 'network' | 'invalid-response';

export interface ApiErrorInit {
  kind: ApiErrorKind;
  message: string;
  status?: number | null;
  code?: string | null;
  correlationId?: string | null;
  retryable?: boolean;
  retryAfterSeconds?: number | null;
}

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  readonly code: string | null;
  readonly correlationId: string | null;
  readonly retryable: boolean;
  /** Transport-only Retry-After delay from a 429 response, in seconds. */
  readonly retryAfterSeconds: number | null;

  constructor(init: ApiErrorInit) {
    super(init.message);
    this.name = 'ApiError';
    this.kind = init.kind;
    this.status = init.status ?? null;
    this.code = init.code ?? null;
    this.correlationId = init.correlationId ?? null;
    this.retryable = init.retryable ?? false;
    this.retryAfterSeconds = init.retryAfterSeconds ?? null;
  }
}

export interface RequestOptions {
  signal?: AbortSignal;
}

export interface GetConsentOptions extends RequestOptions {
  auth: ConsultationAuth;
}

export interface GetConsultationOptions extends RequestOptions {
  auth: ConsultationAuth;
}

export interface GetRecordingStatusOptions extends RequestOptions {
  auth: ConsultationAuth;
}

export interface GetTranscriptOptions extends RequestOptions {
  auth: ConsultationAuth;
}

export interface GetVisitSummaryOptions extends RequestOptions {
  auth: ConsultationAuth;
}

export interface GetExplanationOptions extends RequestOptions {
  auth: ConsultationAuth;
  /** Language version to read; omitted requests the initial en-NG version (C-018). */
  language?: ExplanationLanguage;
}

export interface GetRecordingAudioOptions extends RequestOptions {
  auth: ConsultationAuth;
  /** Optional byte range (for example `bytes=0-1023`) for C-014 seeking. */
  range?: string;
}

export interface GetConversationOptions extends RequestOptions {
  auth: ConsultationAuth;
}

export interface RecordingAudio {
  status: 200 | 206;
  blob: Blob;
  mimeType: AcceptedAudioMimeType;
  acceptRanges: string | null;
  contentRange: string | null;
}

/** Recording routes from C-012, C-013, and C-014. */
export interface RecordingApi {
  uploadRecording(
    consultationId: string,
    auth: ConsultationAuth,
    input: UploadRecordingInput,
    options?: RequestOptions,
  ): Promise<UploadRecordingResponse>;
  getRecordingStatus(
    consultationId: string,
    options: GetRecordingStatusOptions,
  ): Promise<GetRecordingStatusResponse>;
  getRecordingAudio(
    consultationId: string,
    options: GetRecordingAudioOptions,
  ): Promise<RecordingAudio>;
}

export interface MedClarityApiClientOptions {
  baseUrl?: string;
  fetchImpl?: typeof fetch;
  createCorrelationId?: () => string;
}

export interface GetMedicineChecksOptions extends RequestOptions {
  auth: ConsultationAuth;
}

/** Medicine-check routes from C-024, C-025, C-026, and C-027 (FEAT-010). */
export interface MedicineChecksApi {
  listMedicineChecks(
    consultationId: string,
    options: GetMedicineChecksOptions,
  ): Promise<ListMedicineChecksResponse>;
  checkPrescriptionPhoto(
    consultationId: string,
    auth: ConsultationAuth,
    input: CheckPrescriptionPhotoInput,
    options?: RequestOptions,
  ): Promise<CheckPrescriptionPhotoResponse>;
  createManualMedicineCheck(
    consultationId: string,
    auth: ConsultationAuth,
    input: CreateManualMedicineCheckInput,
    options?: RequestOptions,
  ): Promise<MedicineCheck>;
  confirmMedicineCheck(
    consultationId: string,
    auth: ConsultationAuth,
    medicineCheckId: string,
    input: ConfirmMedicineCheckInput,
    options?: RequestOptions,
  ): Promise<MedicineCheck>;
}

export interface ConversationApi {
  getConversation(
    consultationId: string,
    options: GetConversationOptions,
  ): Promise<GetConversationResponse>;
  askFollowUp(
    consultationId: string,
    auth: ConsultationAuth,
    input: AskFollowUpInput,
    options?: RequestOptions,
  ): Promise<AskFollowUpResponse>;
}

export interface MedClarityApi {
  startConsultation(sessionKey: string, options?: RequestOptions): Promise<StartConsultationResponse>;
  getConsultation(
    consultationId: string,
    options: GetConsultationOptions,
  ): Promise<Consultation>;
  deleteConsultation(
    consultationId: string,
    auth: ConsultationAuth,
    options?: RequestOptions,
  ): Promise<Consultation>;
  getConsent(
    consultationId: string,
    options: GetConsentOptions,
  ): Promise<GetConsentResponse>;
  capturePatientConsent(
    consultationId: string,
    auth: ConsultationAuth,
    options?: RequestOptions,
  ): Promise<ConsentRecord>;
  captureClinicianConsent(
    consultationId: string,
    auth: ConsultationAuth,
    input: CaptureClinicianConsentInput,
    options?: RequestOptions,
  ): Promise<ConsentRecord>;
  revokeConsent(
    consultationId: string,
    auth: ConsultationAuth,
    options?: RequestOptions,
  ): Promise<ConsentRecord>;
  getTranscript(
    consultationId: string,
    options: GetTranscriptOptions,
  ): Promise<GetTranscriptResponse>;
  retryTranscription(
    consultationId: string,
    auth: ConsultationAuth,
    options?: RequestOptions,
  ): Promise<Consultation>;
  getExplanation(
    consultationId: string,
    options: GetExplanationOptions,
  ): Promise<GetExplanationResponse>;
  retryExplanation(
    consultationId: string,
    auth: ConsultationAuth,
    options?: RequestOptions,
  ): Promise<Consultation>;
  translateExplanation(
    consultationId: string,
    auth: ConsultationAuth,
    input: TranslateExplanationInput,
    options?: RequestOptions,
  ): Promise<TranslateExplanationResponse>;
  getExplanationAudio(
    consultationId: string,
    auth: ConsultationAuth,
    input: GetExplanationAudioInput,
    options?: RequestOptions,
  ): Promise<ExplanationAudioPart>;
  getConversation(
    consultationId: string,
    options: GetConversationOptions,
  ): Promise<GetConversationResponse>;
  askFollowUp(
    consultationId: string,
    auth: ConsultationAuth,
    input: AskFollowUpInput,
    options?: RequestOptions,
  ): Promise<AskFollowUpResponse>;
  listMedicineChecks(
    consultationId: string,
    options: GetMedicineChecksOptions,
  ): Promise<ListMedicineChecksResponse>;
  checkPrescriptionPhoto(
    consultationId: string,
    auth: ConsultationAuth,
    input: CheckPrescriptionPhotoInput,
    options?: RequestOptions,
  ): Promise<CheckPrescriptionPhotoResponse>;
  createManualMedicineCheck(
    consultationId: string,
    auth: ConsultationAuth,
    input: CreateManualMedicineCheckInput,
    options?: RequestOptions,
  ): Promise<MedicineCheck>;
  confirmMedicineCheck(
    consultationId: string,
    auth: ConsultationAuth,
    medicineCheckId: string,
    input: ConfirmMedicineCheckInput,
    options?: RequestOptions,
  ): Promise<MedicineCheck>;
}

/** Visit summary routes from C-017 and C-028 (FEAT-004). */
export interface SummaryApi {
  getVisitSummary(
    consultationId: string,
    options: GetVisitSummaryOptions,
  ): Promise<GetVisitSummaryResponse>;
  retrySummary(
    consultationId: string,
    auth: ConsultationAuth,
    options?: RequestOptions,
  ): Promise<Consultation>;
}

/**
 * Grounded explanation routes from C-018, C-019, C-020, and C-021 (FEAT-005, FEAT-007, FEAT-008).
 */
export interface ExplanationApi {
  getExplanation(
    consultationId: string,
    options: GetExplanationOptions,
  ): Promise<GetExplanationResponse>;
  retryExplanation(
    consultationId: string,
    auth: ConsultationAuth,
    options?: RequestOptions,
  ): Promise<Consultation>;
  translateExplanation(
    consultationId: string,
    auth: ConsultationAuth,
    input: TranslateExplanationInput,
    options?: RequestOptions,
  ): Promise<TranslateExplanationResponse>;
  getExplanationAudio(
    consultationId: string,
    auth: ConsultationAuth,
    input: GetExplanationAudioInput,
    options?: RequestOptions,
  ): Promise<ExplanationAudioPart>;
}

/**
 * Session preference routes from C-002 and C-003 (FEAT-001, FEAT-012). Preferences are bound
 * to the browser session key sent in `X-Session-Key`; no bearer token is involved.
 */
export interface PreferencesApi {
  getPreferences(
    sessionKey: string,
    options?: RequestOptions,
  ): Promise<GetPreferencesResponse>;
  savePreferences(
    sessionKey: string,
    input: SavePreferencesInput,
    options?: RequestOptions,
  ): Promise<Preference>;
}

/**
 * History routes from C-005 and C-007 (FEAT-011). Listing is bound to the browser session
 * key in `X-Session-Key`; deletion presents that same session key with no bearer token, so
 * a consultation from another session is never listed or deletable from History.
 */
export interface HistoryApi {
  listConsultations(
    sessionKey: string,
    options?: RequestOptions,
  ): Promise<ListConsultationsResponse>;
  deleteConsultation(
    consultationId: string,
    auth: ConsultationAuth,
    options?: RequestOptions,
  ): Promise<Consultation>;
}

function normalizeBaseUrl(baseUrl: string): string {
  return baseUrl.replace(/\/+$/, '');
}

function createCorrelationId(): string {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return globalThis.crypto.randomUUID();
  }
  return `corr-${Date.now().toString(36)}`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isConsentRecord(value: unknown): value is ConsentRecord {
  if (!isRecord(value)) return false;
  return (
    typeof value.id === 'string' &&
    typeof value.consultationId === 'string' &&
    typeof value.patientConsented === 'boolean' &&
    typeof value.clinicianConsented === 'boolean' &&
    (value.patientConsentedAt === null || typeof value.patientConsentedAt === 'string') &&
    (value.clinicianConsentedAt === null || typeof value.clinicianConsentedAt === 'string') &&
    (value.consentMethod === 'screen' ||
      value.consentMethod === 'spoken' ||
      value.consentMethod === 'mixed') &&
    (value.declinedAt === null || typeof value.declinedAt === 'string') &&
    (value.revokedAt === null || typeof value.revokedAt === 'string') &&
    typeof value.createdAt === 'string'
  );
}

function invalidResponse(message: string): ApiError {
  return new ApiError({
    kind: 'invalid-response',
    message,
    retryable: true,
  });
}

function parseConsentRecord(value: unknown): ConsentRecord {
  if (!isConsentRecord(value)) {
    throw invalidResponse('The consent response did not match the contract.');
  }
  return value;
}

function isConsultationStatus(value: unknown): value is ConsultationStatus {
  return (
    typeof value === 'string' &&
    (CONSULTATION_STATUSES as readonly string[]).includes(value)
  );
}

function isConsultation(value: unknown): value is Consultation {
  if (!isRecord(value)) return false;
  return (
    typeof value.id === 'string' &&
    isConsultationStatus(value.status) &&
    typeof value.createdAt === 'string' &&
    typeof value.updatedAt === 'string' &&
    (value.followUpDate === null || typeof value.followUpDate === 'string') &&
    typeof value.retentionExpiresAt === 'string'
  );
}

function parseConsultation(value: unknown): Consultation {
  if (!isConsultation(value)) {
    throw invalidResponse('The consultation response did not match the contract.');
  }
  return value;
}

function isConsultationListItem(value: unknown): value is ConsultationListItem {
  if (!isRecord(value)) return false;
  return (
    typeof value.id === 'string' &&
    isConsultationStatus(value.status) &&
    typeof value.createdAt === 'string' &&
    (value.followUpDate === null || typeof value.followUpDate === 'string') &&
    typeof value.retentionExpiresAt === 'string' &&
    Array.isArray(value.medicines) &&
    value.medicines.every(
      (medicine) => typeof medicine === 'string' && medicine.length <= MAX_SUMMARY_TEXT_LENGTH,
    )
  );
}

function parseListConsultationsResponse(value: unknown): ListConsultationsResponse {
  if (
    !isRecord(value) ||
    !Array.isArray(value.consultations) ||
    !value.consultations.every(isConsultationListItem)
  ) {
    throw invalidResponse('The consultations list response did not match the contract.');
  }
  return { consultations: value.consultations };
}

function parseStartResponse(value: unknown): StartConsultationResponse {
  if (!isRecord(value) || !isConsultation(value.consultation) || typeof value.accessToken !== 'string') {
    throw invalidResponse('The consultation start response did not match the contract.');
  }
  return { consultation: value.consultation, accessToken: value.accessToken };
}

function isTranscriptSpeaker(value: unknown): value is TranscriptSpeaker {
  return (
    typeof value === 'string' &&
    (TRANSCRIPT_SPEAKERS as readonly string[]).includes(value)
  );
}

function isTranscriptSegment(value: unknown): value is TranscriptSegment {
  if (!isRecord(value)) return false;
  return (
    typeof value.id === 'string' &&
    typeof value.consultationId === 'string' &&
    typeof value.recordingId === 'string' &&
    isTranscriptSpeaker(value.speaker) &&
    typeof value.startSeconds === 'number' &&
    Number.isFinite(value.startSeconds) &&
    value.startSeconds >= 0 &&
    value.startSeconds <= MAX_TRANSCRIPT_SECONDS &&
    typeof value.endSeconds === 'number' &&
    Number.isFinite(value.endSeconds) &&
    value.endSeconds >= 0 &&
    value.endSeconds <= MAX_TRANSCRIPT_SECONDS &&
    typeof value.text === 'string' &&
    value.text.length <= MAX_TRANSCRIPT_TEXT_LENGTH &&
    typeof value.confidence === 'number' &&
    Number.isFinite(value.confidence) &&
    value.confidence >= 0 &&
    value.confidence <= 1 &&
    typeof value.unclear === 'boolean' &&
    typeof value.createdAt === 'string'
  );
}

function parseGetTranscriptResponse(value: unknown): GetTranscriptResponse {
  if (!isRecord(value) || !Array.isArray(value.segments)) {
    throw invalidResponse('The transcript response did not match the contract.');
  }
  if (!value.segments.every(isTranscriptSegment)) {
    throw invalidResponse('The transcript response did not match the contract.');
  }
  // The contract orders segments by startSeconds ascending; keep that guarantee for display
  // even if a proxy or test double returns ties or reordered items.
  const segments = [...value.segments].sort((left, right) => left.startSeconds - right.startSeconds);
  return { segments };
}

function parseGetConsentResponse(value: unknown): GetConsentResponse {
  if (!isRecord(value) || !('consent' in value)) {
    throw invalidResponse('The consent response did not match the contract.');
  }
  if (value.consent === null) return { consent: null };
  return { consent: parseConsentRecord(value.consent) };
}

function isPreferenceTextSize(value: unknown): value is PreferenceTextSize {
  return (
    typeof value === 'string' &&
    (PREFERENCE_TEXT_SIZES as readonly string[]).includes(value)
  );
}

function isPreference(value: unknown): value is Preference {
  if (!isRecord(value)) return false;
  return (
    typeof value.id === 'string' &&
    typeof value.sessionKey === 'string' &&
    value.sessionKey.length <= 128 &&
    isExplanationLanguage(value.language) &&
    isPreferenceTextSize(value.textSize) &&
    typeof value.highContrast === 'boolean' &&
    typeof value.autoplay === 'boolean' &&
    typeof value.reduceMotion === 'boolean' &&
    isValidDateTime(value.updatedAt)
  );
}

function parsePreference(value: unknown): Preference {
  if (!isPreference(value)) {
    throw invalidResponse('The preference response did not match the contract.');
  }
  return value;
}

function parseGetPreferencesResponse(value: unknown): GetPreferencesResponse {
  if (!isRecord(value) || !('preference' in value)) {
    throw invalidResponse('The preference response did not match the contract.');
  }
  if (value.preference === null) return { preference: null };
  return { preference: parsePreference(value.preference) };
}

function isVisitSummaryStatus(value: unknown): value is VisitSummary['status'] {
  return (
    typeof value === 'string' &&
    (VISIT_SUMMARY_STATUSES as readonly string[]).includes(value)
  );
}

function isSummarySection(value: unknown): value is SummarySection {
  return (
    typeof value === 'string' &&
    (SUMMARY_SECTIONS as readonly string[]).includes(value)
  );
}

function isSummaryFlag(value: unknown): value is SummaryFlag {
  return (
    typeof value === 'string' &&
    (SUMMARY_FLAGS as readonly string[]).includes(value)
  );
}

function isVisitSummary(value: unknown): value is VisitSummary {
  if (!isRecord(value)) return false;
  return (
    typeof value.id === 'string' &&
    typeof value.consultationId === 'string' &&
    isVisitSummaryStatus(value.status) &&
    typeof value.createdAt === 'string' &&
    typeof value.updatedAt === 'string'
  );
}

function isSummarySource(value: unknown): value is SummarySource {
  if (!isRecord(value)) return false;
  return (
    typeof value.id === 'string' &&
    typeof value.summaryItemId === 'string' &&
    typeof value.segmentId === 'string' &&
    typeof value.quote === 'string' &&
    value.quote.length <= MAX_SUMMARY_TEXT_LENGTH
  );
}

function isVisitSummaryItem(value: unknown): value is VisitSummaryItem {
  if (!isRecord(value)) return false;
  if (typeof value.id !== 'string' || value.id.length === 0) return false;
  if (typeof value.summaryId !== 'string') return false;
  if (!isSummarySection(value.section)) return false;
  if (typeof value.text !== 'string' || value.text.length > MAX_SUMMARY_TEXT_LENGTH) return false;
  if (
    typeof value.position !== 'number' ||
    !Number.isInteger(value.position) ||
    value.position < 0
  ) {
    return false;
  }
  if (!Array.isArray(value.flags) || !value.flags.every(isSummaryFlag)) return false;
  if (new Set(value.flags).size !== value.flags.length) return false;
  if (
    value.genericName !== null &&
    (typeof value.genericName !== 'string' ||
      value.genericName.length > MAX_SUMMARY_GENERIC_NAME_LENGTH)
  ) {
    return false;
  }
  if (typeof value.createdAt !== 'string') return false;
  if (!Array.isArray(value.sources) || !value.sources.every(isSummarySource)) return false;
  return true;
}

function parseGetVisitSummaryResponse(value: unknown): GetVisitSummaryResponse {
  if (
    !isRecord(value) ||
    !isVisitSummary(value.summary) ||
    !Array.isArray(value.items) ||
    !value.items.every(isVisitSummaryItem)
  ) {
    throw invalidResponse('The visit summary response did not match the contract.');
  }
  return {
    summary: value.summary,
    items: value.items,
  };
}

function isExplanationLanguage(value: unknown): value is ExplanationLanguage {
  return (
    typeof value === 'string' &&
    (EXPLANATION_LANGUAGES as readonly string[]).includes(value)
  );
}

function isExplanationStatus(value: unknown): value is ExplanationStatus {
  return (
    typeof value === 'string' &&
    (EXPLANATION_STATUSES as readonly string[]).includes(value)
  );
}

function isExplanationReferenceField(
  value: unknown,
): value is ExplanationReferenceField {
  return (
    typeof value === 'string' &&
    (EXPLANATION_REFERENCE_FIELDS as readonly string[]).includes(value)
  );
}

function isExplanation(value: unknown): value is Explanation {
  if (!isRecord(value)) return false;
  return (
    typeof value.id === 'string' &&
    typeof value.consultationId === 'string' &&
    isExplanationLanguage(value.language) &&
    isExplanationStatus(value.status) &&
    typeof value.createdAt === 'string' &&
    typeof value.updatedAt === 'string'
  );
}

function isExplanationCitation(value: unknown): value is ExplanationCitation {
  if (!isRecord(value)) return false;
  if (typeof value.id !== 'string' || typeof value.statementId !== 'string') return false;
  const hasSegment = typeof value.segmentId === 'string' && value.segmentId.length > 0;
  const hasReference =
    typeof value.medicineReferenceId === 'string' && value.medicineReferenceId.length > 0;
  if (hasSegment === hasReference) return false;
  if (value.segmentId !== null && typeof value.segmentId !== 'string') return false;
  if (
    value.medicineReferenceId !== null &&
    typeof value.medicineReferenceId !== 'string'
  ) {
    return false;
  }
  if (
    value.referenceField !== null &&
    !isExplanationReferenceField(value.referenceField)
  ) {
    return false;
  }
  if (typeof value.quote !== 'string' || value.quote.length > MAX_EXPLANATION_QUOTE_LENGTH) {
    return false;
  }
  if (
    value.quoteTranslation !== null &&
    (typeof value.quoteTranslation !== 'string' ||
      value.quoteTranslation.length > MAX_EXPLANATION_QUOTE_LENGTH)
  ) {
    return false;
  }
  if (
    value.quoteLanguage !== null &&
    !isExplanationLanguage(value.quoteLanguage)
  ) {
    return false;
  }
  if (typeof value.createdAt !== 'string') return false;
  if (hasReference) {
    // Reference field citations carry no timestamp, quote language, or transcript segment
    // (C-018, FEAT-005).
    if (value.referenceField === null) return false;
    if (value.quoteStartSeconds !== null) return false;
    if (value.quoteLanguage !== null) return false;
    return true;
  }
  if (value.referenceField !== null) return false;
  if (
    typeof value.quoteStartSeconds !== 'number' ||
    !Number.isFinite(value.quoteStartSeconds) ||
    value.quoteStartSeconds < 0 ||
    value.quoteStartSeconds > MAX_TRANSCRIPT_SECONDS
  ) {
    return false;
  }
  return true;
}

function isExplanationStatementWithCitations(
  value: unknown,
): value is ExplanationStatementWithCitations {
  if (!isRecord(value)) return false;
  if (typeof value.id !== 'string' || value.id.length === 0) return false;
  if (typeof value.explanationId !== 'string') return false;
  if (!isSummarySection(value.section)) return false;
  if (typeof value.text !== 'string' || value.text.length > MAX_EXPLANATION_TEXT_LENGTH) {
    return false;
  }
  if (
    typeof value.position !== 'number' ||
    !Number.isInteger(value.position) ||
    value.position < 0
  ) {
    return false;
  }
  if (typeof value.createdAt !== 'string') return false;
  if (
    !Array.isArray(value.citations) ||
    value.citations.length === 0 ||
    !value.citations.every(isExplanationCitation)
  ) {
    return false;
  }
  // Every citation belongs to the statement it is listed under (C-018).
  return value.citations.every((citation) => citation.statementId === value.id);
}

function parseGetExplanationResponse(value: unknown): GetExplanationResponse {
  if (
    !isRecord(value) ||
    !isExplanation(value.explanation) ||
    value.explanation.status !== 'ready' ||
    !Array.isArray(value.statements) ||
    !value.statements.every(isExplanationStatementWithCitations)
  ) {
    throw invalidResponse('The explanation response did not match the contract.');
  }
  const explanation = value.explanation;
  if (!value.statements.every((statement) => statement.explanationId === explanation.id)) {
    throw invalidResponse('The explanation response did not match the contract.');
  }
  return {
    explanation,
    statements: value.statements,
  };
}

function isMessageRole(value: unknown): value is MessageRole {
  return typeof value === 'string' && (MESSAGE_ROLES as readonly string[]).includes(value);
}

function isMessageKind(value: unknown): value is MessageKind {
  return typeof value === 'string' && (MESSAGE_KINDS as readonly string[]).includes(value);
}

function isMessageClassification(value: unknown): value is MessageClassification {
  return (
    typeof value === 'string' &&
    (MESSAGE_CLASSIFICATIONS as readonly string[]).includes(value)
  );
}

function isValidDateTime(value: unknown): value is string {
  return typeof value === 'string' && !Number.isNaN(Date.parse(value));
}

function classificationMatchesKind(
  classification: MessageClassification,
  kind: MessageKind,
): boolean {
  if (classification === 'answerable') return kind === 'answer';
  if (classification === 'out_of_scope') return kind === 'refusal';
  if (classification === 'unclear') return kind === 'escalation';
  return kind === 'emergency';
}

function isMessageCitation(value: unknown): value is MessageCitation {
  if (!isRecord(value)) return false;
  if (typeof value.id !== 'string' || value.id.length === 0) return false;
  if (typeof value.messageId !== 'string' || value.messageId.length === 0) return false;
  if (
    value.segmentId !== null &&
    (typeof value.segmentId !== 'string' || value.segmentId.length === 0)
  ) {
    return false;
  }
  if (
    value.medicineReferenceId !== null &&
    (typeof value.medicineReferenceId !== 'string' || value.medicineReferenceId.length === 0)
  ) {
    return false;
  }
  const hasSegment = typeof value.segmentId === 'string';
  const hasReference = typeof value.medicineReferenceId === 'string';
  if (hasSegment === hasReference) return false;
  if (
    value.referenceField !== null &&
    !isExplanationReferenceField(value.referenceField)
  ) {
    return false;
  }
  if (
    typeof value.quote !== 'string' ||
    value.quote.length > MAX_MESSAGE_CITATION_QUOTE_LENGTH
  ) {
    return false;
  }
  if (
    value.quoteTranslation !== null &&
    (typeof value.quoteTranslation !== 'string' ||
      value.quoteTranslation.length > MAX_MESSAGE_CITATION_QUOTE_LENGTH)
  ) {
    return false;
  }
  if (value.quoteLanguage !== null && !isExplanationLanguage(value.quoteLanguage)) {
    return false;
  }
  if (!isValidDateTime(value.createdAt)) return false;
  if (hasReference) {
    // Reference citations carry no segment, timestamp, or quote language (C-022, C-023).
    if (value.referenceField === null) return false;
    if (value.quoteStartSeconds !== null) return false;
    if (value.quoteLanguage !== null) return false;
    return true;
  }
  if (value.referenceField !== null) return false;
  if (value.quoteLanguage === null) return false;
  return (
    typeof value.quoteStartSeconds === 'number' &&
    Number.isFinite(value.quoteStartSeconds) &&
    value.quoteStartSeconds >= 0 &&
    value.quoteStartSeconds <= MAX_TRANSCRIPT_SECONDS
  );
}

function isMessage(value: unknown): value is Message {
  if (!isRecord(value)) return false;
  if (typeof value.id !== 'string' || value.id.length === 0) return false;
  if (typeof value.consultationId !== 'string' || value.consultationId.length === 0) {
    return false;
  }
  if (!isMessageRole(value.role) || !isMessageKind(value.kind)) return false;
  if (
    typeof value.text !== 'string' ||
    value.text.length > MAX_MESSAGE_TEXT_LENGTH
  ) {
    return false;
  }
  if (!isExplanationLanguage(value.language)) return false;
  if (
    value.reason !== null &&
    (typeof value.reason !== 'string' || value.reason.length > MAX_MESSAGE_REASON_LENGTH)
  ) {
    return false;
  }
  if (
    value.nextStep !== null &&
    (typeof value.nextStep !== 'string' ||
      value.nextStep.length > MAX_MESSAGE_NEXT_STEP_LENGTH)
  ) {
    return false;
  }
  if (!isValidDateTime(value.createdAt)) return false;
  if (value.role === 'patient') {
    return (
      value.kind === 'question' &&
      value.classification === null &&
      value.reason === null &&
      value.nextStep === null
    );
  }
  if (value.kind === 'question') return false;
  if (!isMessageClassification(value.classification)) return false;
  if (!classificationMatchesKind(value.classification, value.kind)) return false;
  if (value.reason === null) return false;
  if (value.kind === 'answer') return value.nextStep === null;
  return value.nextStep !== null;
}

function validateCitationsForMessage(
  message: Pick<Message, 'id' | 'role' | 'kind'>,
  citations: unknown,
): citations is MessageCitation[] {
  if (!Array.isArray(citations) || !citations.every(isMessageCitation)) return false;
  if (!citations.every((citation) => citation.messageId === message.id)) return false;
  if (message.role === 'patient') return citations.length === 0;
  if (message.kind === 'answer') return citations.length > 0;
  if (message.kind === 'refusal' || message.kind === 'emergency') {
    return citations.length === 0;
  }
  // Escalations carry no citation except the dose-not-stated clear-quote transcript citation.
  return (
    citations.length === 0 ||
    (citations.length === 1 && citations[0].segmentId !== null)
  );
}

function messageWithCitationsFrom(value: unknown): MessageWithCitations | null {
  if (!isRecord(value) || !isMessage(value)) return null;
  if (!validateCitationsForMessage(value, value.citations)) return null;
  return { ...value, citations: [...value.citations] };
}

function sortConversationMessages(
  messages: readonly MessageWithCitations[],
): MessageWithCitations[] {
  return messages
    .map((message, index) => ({ message, index, time: Date.parse(message.createdAt) }))
    .sort((left, right) => {
      const timeDiff = left.time - right.time;
      if (timeDiff !== 0) return timeDiff;
      if (left.message.role !== right.message.role) {
        return left.message.role === 'patient' ? -1 : 1;
      }
      return left.index - right.index;
    })
    .map(({ message }) => message);
}

function parseGetConversationResponse(value: unknown): GetConversationResponse {
  if (!isRecord(value) || !Array.isArray(value.messages)) {
    throw invalidResponse('The conversation response did not match the contract.');
  }
  const messages: MessageWithCitations[] = [];
  for (const item of value.messages) {
    const message = messageWithCitationsFrom(item);
    if (!message) {
      throw invalidResponse('The conversation response did not match the contract.');
    }
    messages.push(message);
  }
  return { messages: sortConversationMessages(messages) };
}

function parseAskFollowUpResponse(value: unknown): AskFollowUpResponse {
  if (
    !isRecord(value) ||
    !isMessage(value.patientMessage) ||
    !isMessage(value.reply) ||
    !Array.isArray(value.citations)
  ) {
    throw invalidResponse('The follow-up response did not match the contract.');
  }
  if (
    value.patientMessage.role !== 'patient' ||
    value.patientMessage.kind !== 'question' ||
    value.reply.role !== 'agent' ||
    value.reply.kind === 'question'
  ) {
    throw invalidResponse('The follow-up response did not match the contract.');
  }
  if (!validateCitationsForMessage(value.reply, value.citations)) {
    throw invalidResponse('The follow-up response did not match the contract.');
  }
  return {
    patientMessage: value.patientMessage,
    reply: value.reply,
    citations: [...value.citations],
  };
}

function isMedicineCheckStatus(value: unknown): value is MedicineCheck['status'] {
  return (
    typeof value === 'string' &&
    (MEDICINE_CHECK_STATUSES as readonly string[]).includes(value)
  );
}

function isMedicineCheck(value: unknown): value is MedicineCheck {
  if (!isRecord(value)) return false;
  if (typeof value.id !== 'string' || value.id.length === 0) return false;
  if (typeof value.consultationId !== 'string' || value.consultationId.length === 0) {
    return false;
  }
  if (typeof value.belongsToConsultation !== 'boolean') return false;
  if (
    value.photoObjectKey !== null &&
    (typeof value.photoObjectKey !== 'string' ||
      value.photoObjectKey.length > MAX_PHOTO_OBJECT_KEY_LENGTH)
  ) {
    return false;
  }
  if (
    typeof value.medicineName !== 'string' ||
    value.medicineName.length === 0 ||
    value.medicineName.length > MAX_MEDICINE_NAME_LENGTH
  ) {
    return false;
  }
  if (
    typeof value.strength !== 'string' ||
    value.strength.length === 0 ||
    value.strength.length > MAX_MEDICINE_STRENGTH_LENGTH
  ) {
    return false;
  }
  if (
    typeof value.printedDose !== 'string' ||
    value.printedDose.length === 0 ||
    value.printedDose.length > MAX_MEDICINE_PRINTED_DOSE_LENGTH
  ) {
    return false;
  }
  if (
    value.confidence !== null &&
    (typeof value.confidence !== 'number' ||
      !Number.isFinite(value.confidence) ||
      value.confidence < 0 ||
      value.confidence > 1)
  ) {
    return false;
  }
  if (!isMedicineCheckStatus(value.status)) return false;
  if (
    value.medicineReferenceId !== null &&
    (typeof value.medicineReferenceId !== 'string' ||
      value.medicineReferenceId.length === 0)
  ) {
    return false;
  }
  if (typeof value.uploadedAt !== 'string' || !isValidDateTime(value.uploadedAt)) {
    return false;
  }
  if (value.expiresAt !== null && !isValidDateTime(value.expiresAt)) return false;
  if (value.confirmedAt !== null && !isValidDateTime(value.confirmedAt)) return false;
  return true;
}

function parseMedicineCheck(value: unknown): MedicineCheck {
  if (!isMedicineCheck(value)) {
    throw invalidResponse('The medicine check response did not match the contract.');
  }
  return value;
}

function parseMedicineCheckList(
  value: unknown,
  minimumItems: number,
): MedicineCheck[] {
  if (!isRecord(value) || !Array.isArray(value.checks) || value.checks.length < minimumItems) {
    throw invalidResponse('The medicine check response did not match the contract.');
  }
  if (!value.checks.every(isMedicineCheck)) {
    throw invalidResponse('The medicine check response did not match the contract.');
  }
  const checks = [...value.checks].sort(
    (left, right) => Date.parse(left.uploadedAt) - Date.parse(right.uploadedAt),
  );
  return checks;
}

function parseListMedicineChecksResponse(value: unknown): ListMedicineChecksResponse {
  return { checks: parseMedicineCheckList(value, 0) };
}

function parseCheckPrescriptionPhotoResponse(
  value: unknown,
): CheckPrescriptionPhotoResponse {
  // C-025 returns one check per medicine read; an empty list would guess at fields.
  return { checks: parseMedicineCheckList(value, 1) };
}

/**
 * Guards the chosen medicine fields before C-026/C-027 are sent (FEAT-010): confirmation is
 * blocked unless the user confirmed the medicine belongs to this consultation, and empty or
 * over-long fields never reach the server.
 */
function assertMedicineCheckFields(input: MedicineCheckFieldsInput): {
  medicineName: string;
  strength: string;
  printedDose: string;
} {
  const medicineName = input.medicineName.trim();
  const strength = input.strength.trim();
  const printedDose = input.printedDose.trim();
  if (
    input.belongsToConsultation !== true ||
    medicineName.length === 0 ||
    medicineName.length > MAX_MEDICINE_NAME_LENGTH ||
    strength.length === 0 ||
    strength.length > MAX_MEDICINE_STRENGTH_LENGTH ||
    printedDose.length === 0 ||
    printedDose.length > MAX_MEDICINE_PRINTED_DOSE_LENGTH
  ) {
    throw new ApiError({
      kind: 'http',
      status: 422,
      code: 'invalid_medicine_check',
      message: 'The medicine details were missing or invalid.',
      retryable: false,
    });
  }
  return { medicineName, strength, printedDose };
}

/**
 * Parses the required C-021 part headers (FEAT-008). A missing or out-of-range part is a
 * contract violation, so the caller surfaces it as an invalid response rather than
 * guessing playback metadata.
 */
function parseExplanationAudioPartHeaders(
  headers: Headers,
  requestedPart: number,
): { durationSeconds: number; partIndex: number; partCount: number } {
  const durationRaw = headers.get('X-Audio-Duration-Seconds');
  const indexRaw = headers.get('X-Audio-Part-Index');
  const countRaw = headers.get('X-Audio-Part-Count');
  const durationSeconds = durationRaw === null ? NaN : Number(durationRaw);
  const partIndex = indexRaw === null ? NaN : Number(indexRaw);
  const partCount = countRaw === null ? NaN : Number(countRaw);
  if (
    !Number.isFinite(durationSeconds) ||
    durationSeconds < 0 ||
    !Number.isInteger(partIndex) ||
    partIndex < 0 ||
    !Number.isInteger(partCount) ||
    partCount < 1 ||
    partIndex !== requestedPart ||
    partIndex >= partCount
  ) {
    throw invalidResponse('The explanation audio response did not match the contract.');
  }
  return { durationSeconds, partIndex, partCount };
}

function parseRetryAfterSeconds(value: string | null): number | null {
  if (value === null) return null;
  const trimmed = value.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const seconds = Number(trimmed);
  return Number.isSafeInteger(seconds) && seconds >= 0 ? seconds : null;
}

function isAcceptedAudioMimeType(value: unknown): value is AcceptedAudioMimeType {
  return (
    typeof value === 'string' &&
    (ACCEPTED_AUDIO_MIME_TYPES as readonly string[]).includes(value)
  );
}

function isClientRecording(value: unknown): value is ClientRecording {
  if (!isRecord(value)) return false;
  return (
    typeof value.id === 'string' &&
    typeof value.status === 'string' &&
    (RECORDING_STATUSES as readonly string[]).includes(value.status) &&
    typeof value.durationSeconds === 'number' &&
    Number.isInteger(value.durationSeconds) &&
    value.durationSeconds >= 0 &&
    value.durationSeconds <= MAX_RECORDING_DURATION_SECONDS &&
    isAcceptedAudioMimeType(value.mimeType) &&
    typeof value.sizeBytes === 'number' &&
    Number.isInteger(value.sizeBytes) &&
    value.sizeBytes >= 0 &&
    value.sizeBytes <= MAX_RECORDING_SIZE_BYTES &&
    (value.rejectionReason === null ||
      (typeof value.rejectionReason === 'string' &&
        (RECORDING_REJECTION_REASONS as readonly string[]).includes(value.rejectionReason))) &&
    typeof value.uploadedAt === 'string' &&
    typeof value.expiresAt === 'string'
  );
}

function parseUploadRecordingResponse(value: unknown): UploadRecordingResponse {
  if (!isRecord(value) || !isClientRecording(value.recording)) {
    throw invalidResponse('The recording upload response did not match the contract.');
  }
  return { recording: value.recording };
}

function parseGetRecordingStatusResponse(value: unknown): GetRecordingStatusResponse {
  if (!isRecord(value) || !('recording' in value)) {
    throw invalidResponse('The recording status response did not match the contract.');
  }
  if (value.recording === null) return { recording: null };
  if (!isClientRecording(value.recording)) {
    throw invalidResponse('The recording status response did not match the contract.');
  }
  return { recording: value.recording };
}

function normalizeMimeType(value: string | null): string | null {
  if (!value) return null;
  return value.split(';')[0]?.trim().toLowerCase() ?? null;
}

function defaultPhotoFilename(mimeType: string): string {
  switch (mimeType) {
    case 'image/png':
      return 'prescription.png';
    case 'image/webp':
      return 'prescription.webp';
    default:
      return 'prescription.jpg';
  }
}

function defaultRecordingFilename(mimeType: AcceptedAudioMimeType): string {
  switch (mimeType) {
    case 'audio/webm':
      return 'recording.webm';
    case 'audio/mp4':
      return 'recording.m4a';
    case 'audio/mpeg':
      return 'recording.mp3';
    case 'audio/wav':
      return 'recording.wav';
  }
}

function errorEnvelopeFrom(value: unknown): {
  code: string | null;
  message: string | null;
  correlationId: string | null;
  retryable: boolean | null;
} {
  if (!isRecord(value) || !isRecord(value.error)) {
    return { code: null, message: null, correlationId: null, retryable: null };
  }
  const error = value.error;
  return {
    code: typeof error.code === 'string' ? error.code : null,
    message: typeof error.message === 'string' ? error.message : null,
    correlationId: typeof error.correlationId === 'string' ? error.correlationId : null,
    retryable: typeof error.retryable === 'boolean' ? error.retryable : null,
  };
}

async function readJson(response: Response): Promise<unknown> {
  try {
    const text = await response.text();
    if (!text) return null;
    return JSON.parse(text) as unknown;
  } catch {
    return null;
  }
}

function defaultHttpMessage(status: number): string {
  if (status === 401) return 'This consultation session is not valid anymore.';
  if (status === 403) return 'Both patient and clinician consent must be captured before recording.';
  if (status === 404) return 'This consultation could not be found.';
  if (status === 409) return 'This consent can no longer be changed.';
  if (status === 410) return 'This consultation link has expired.';
  if (status === 413) return 'The audio file is larger than the 25 MB limit.';
  if (status === 415) return 'That audio format is not accepted.';
  if (status === 422) return 'The request was missing or invalid.';
  if (status === 429) return 'Too many requests. Please try again shortly.';
  if (status === 502) return 'The service is temporarily unavailable. Please try again.';
  return 'The server could not complete the request. Please try again.';
}

function toHttpError(
  status: number,
  body: unknown,
  retryAfterSeconds: number | null = null,
): ApiError {
  const envelope = errorEnvelopeFrom(body);
  const retryable =
    envelope.retryable ?? (status === 429 || status >= 500);
  return new ApiError({
    kind: 'http',
    status,
    code: envelope.code,
    correlationId: envelope.correlationId,
    message: envelope.message ?? defaultHttpMessage(status),
    retryable,
    retryAfterSeconds,
  });
}

export class MedClarityApiClient
  implements
    MedClarityApi,
    RecordingApi,
    SummaryApi,
    ExplanationApi,
    ConversationApi,
    MedicineChecksApi,
    PreferencesApi,
    HistoryApi
{
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;
  private readonly createCorrelationId: () => string;

  constructor(options: MedClarityApiClientOptions = {}) {
    this.baseUrl = normalizeBaseUrl(
      options.baseUrl ?? process.env.NEXT_PUBLIC_API_BASE_URL ?? DEFAULT_API_BASE_URL,
    );
    this.fetchImpl = options.fetchImpl ?? ((...args) => fetch(...args));
    this.createCorrelationId = options.createCorrelationId ?? createCorrelationId;
  }

  private baseHeaders(): Record<string, string> {
    return { 'X-Correlation-ID': this.createCorrelationId() };
  }

  private sessionHeaders(sessionKey: string): Record<string, string> {
    return {
      ...this.baseHeaders(),
      'X-Session-Key': sessionKey,
    };
  }

  private consultationHeaders(auth: ConsultationAuth): Record<string, string> {
    const headers: Record<string, string> = {
      ...this.baseHeaders(),
    };
    // Session-only authorization (FEAT-011 History restore) omits the bearer entirely:
    // the server resolves signed-link access whenever an Authorization header is present
    // and owning-session access only when it is absent (C-006, C-007).
    if (auth.accessToken) {
      headers.Authorization = `Bearer ${auth.accessToken}`;
    }
    if (auth.sessionKey) {
      headers['X-Session-Key'] = auth.sessionKey;
    }
    return headers;
  }

  private async fetchResponse(
    path: string,
    init: RequestInit,
    signal?: AbortSignal,
  ): Promise<Response> {
    try {
      return await this.fetchImpl(`${this.baseUrl}${path}`, {
        ...init,
        signal,
      });
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        throw error;
      }
      throw new ApiError({
        kind: 'network',
        message: 'The network request failed.',
        retryable: true,
      });
    }
  }

  private async send(
    path: string,
    init: RequestInit,
    signal?: AbortSignal,
  ): Promise<{ status: number; ok: boolean; body: unknown; headers: Headers }> {
    const response = await this.fetchResponse(path, init, signal);
    const body = await readJson(response);
    return { status: response.status, ok: response.ok, body, headers: response.headers };
  }

  async startConsultation(
    sessionKey: string,
    options: RequestOptions = {},
  ): Promise<StartConsultationResponse> {
    const result = await this.send(
      '/consultations/start',
      {
        method: 'POST',
        headers: {
          ...this.baseHeaders(),
          'X-Session-Key': sessionKey,
        },
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseStartResponse(result.body);
  }

  async getPreferences(
    sessionKey: string,
    options: RequestOptions = {},
  ): Promise<GetPreferencesResponse> {
    const result = await this.send(
      '/preferences',
      {
        method: 'GET',
        headers: this.sessionHeaders(sessionKey),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseGetPreferencesResponse(result.body);
  }

  async savePreferences(
    sessionKey: string,
    input: SavePreferencesInput,
    options: RequestOptions = {},
  ): Promise<Preference> {
    if (
      !isExplanationLanguage(input.language) ||
      !isPreferenceTextSize(input.textSize) ||
      typeof input.highContrast !== 'boolean' ||
      typeof input.autoplay !== 'boolean' ||
      typeof input.reduceMotion !== 'boolean'
    ) {
      throw new ApiError({
        kind: 'http',
        status: 422,
        code: 'invalid_preference',
        message: 'The preference was missing or invalid.',
        retryable: false,
      });
    }
    const result = await this.send(
      '/preferences/current',
      {
        method: 'PUT',
        headers: {
          ...this.sessionHeaders(sessionKey),
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          language: input.language,
          textSize: input.textSize,
          highContrast: input.highContrast,
          autoplay: input.autoplay,
          reduceMotion: input.reduceMotion,
        }),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parsePreference(result.body);
  }

  async listConsultations(
    sessionKey: string,
    options: RequestOptions = {},
  ): Promise<ListConsultationsResponse> {
    const result = await this.send(
      '/consultations',
      {
        method: 'GET',
        headers: this.sessionHeaders(sessionKey),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseListConsultationsResponse(result.body);
  }

  async getConsultation(
    consultationId: string,
    options: GetConsultationOptions,
  ): Promise<Consultation> {
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}`,
      {
        method: 'GET',
        headers: this.consultationHeaders(options.auth),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseConsultation(result.body);
  }

  async deleteConsultation(
    consultationId: string,
    auth: ConsultationAuth,
    options: RequestOptions = {},
  ): Promise<Consultation> {
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/content`,
      {
        method: 'DELETE',
        headers: this.consultationHeaders(auth),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseConsultation(result.body);
  }

  async getTranscript(
    consultationId: string,
    options: GetTranscriptOptions,
  ): Promise<GetTranscriptResponse> {
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/transcript`,
      {
        method: 'GET',
        headers: this.consultationHeaders(options.auth),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseGetTranscriptResponse(result.body);
  }

  async retryTranscription(
    consultationId: string,
    auth: ConsultationAuth,
    options: RequestOptions = {},
  ): Promise<Consultation> {
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/transcription/retry`,
      {
        method: 'POST',
        headers: this.consultationHeaders(auth),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseConsultation(result.body);
  }

  async getVisitSummary(
    consultationId: string,
    options: GetVisitSummaryOptions,
  ): Promise<GetVisitSummaryResponse> {
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/summary`,
      {
        method: 'GET',
        headers: this.consultationHeaders(options.auth),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseGetVisitSummaryResponse(result.body);
  }

  async retrySummary(
    consultationId: string,
    auth: ConsultationAuth,
    options: RequestOptions = {},
  ): Promise<Consultation> {
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/summary/retry`,
      {
        method: 'POST',
        headers: this.consultationHeaders(auth),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseConsultation(result.body);
  }

  async getExplanation(
    consultationId: string,
    options: GetExplanationOptions,
  ): Promise<GetExplanationResponse> {
    const language = options.language ?? 'en-NG';
    const query = new URLSearchParams({ language }).toString();
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/explanation?${query}`,
      {
        method: 'GET',
        headers: this.consultationHeaders(options.auth),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    const parsed = parseGetExplanationResponse(result.body);
    if (parsed.explanation.language !== language) {
      throw invalidResponse('The explanation response did not match the contract.');
    }
    return parsed;
  }

  async translateExplanation(
    consultationId: string,
    auth: ConsultationAuth,
    input: TranslateExplanationInput,
    options: RequestOptions = {},
  ): Promise<TranslateExplanationResponse> {
    // C-019 rejects the initial en-NG version as a target; the client disables that
    // choice and must never send it (FEAT-007).
    if (input.language === 'en-NG') {
      throw new ApiError({
        kind: 'http',
        status: 422,
        code: 'unsupported_language',
        message: 'The en-NG explanation is the initial version, not a translation target.',
        retryable: false,
      });
    }
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/explanation/translations`,
      {
        method: 'POST',
        headers: {
          ...this.consultationHeaders(auth),
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ language: input.language }),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    const parsed = parseGetExplanationResponse(result.body);
    if (parsed.explanation.language !== input.language) {
      throw invalidResponse('The explanation response did not match the contract.');
    }
    return parsed;
  }

  async retryExplanation(
    consultationId: string,
    auth: ConsultationAuth,
    options: RequestOptions = {},
  ): Promise<Consultation> {
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/explanation/retry`,
      {
        method: 'POST',
        headers: this.consultationHeaders(auth),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseConsultation(result.body);
  }

  async getConversation(
    consultationId: string,
    options: GetConversationOptions,
  ): Promise<GetConversationResponse> {
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/conversation`,
      {
        method: 'GET',
        headers: this.consultationHeaders(options.auth),
      },
      options.signal,
    );
    if (!result.ok) {
      throw toHttpError(
        result.status,
        result.body,
        parseRetryAfterSeconds(result.headers.get('Retry-After')),
      );
    }
    return parseGetConversationResponse(result.body);
  }

  async askFollowUp(
    consultationId: string,
    auth: ConsultationAuth,
    input: AskFollowUpInput,
    options: RequestOptions = {},
  ): Promise<AskFollowUpResponse> {
    if (
      input.requestToken.length === 0 ||
      input.requestToken.length > MAX_REQUEST_TOKEN_LENGTH
    ) {
      throw new ApiError({
        kind: 'http',
        status: 422,
        code: 'invalid_request_token',
        message: 'The follow-up request token was missing or too long.',
        retryable: false,
      });
    }
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/messages`,
      {
        method: 'POST',
        headers: {
          ...this.consultationHeaders(auth),
          'Content-Type': 'application/json',
          'X-Request-Token': input.requestToken,
        },
        body: JSON.stringify({ text: input.text, language: input.language }),
      },
      options.signal,
    );
    if (!result.ok) {
      throw toHttpError(
        result.status,
        result.body,
        parseRetryAfterSeconds(result.headers.get('Retry-After')),
      );
    }
    const parsed = parseAskFollowUpResponse(result.body);
    if (
      parsed.patientMessage.consultationId !== consultationId ||
      parsed.reply.consultationId !== consultationId ||
      parsed.patientMessage.language !== input.language ||
      parsed.patientMessage.text !== input.text
    ) {
      throw invalidResponse('The follow-up response did not match the contract.');
    }
    return parsed;
  }

  async listMedicineChecks(
    consultationId: string,
    options: GetMedicineChecksOptions,
  ): Promise<ListMedicineChecksResponse> {
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/medicine-checks`,
      {
        method: 'GET',
        headers: this.consultationHeaders(options.auth),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    const parsed = parseListMedicineChecksResponse(result.body);
    if (!parsed.checks.every((check) => check.consultationId === consultationId)) {
      throw invalidResponse('The medicine check response did not match the contract.');
    }
    return parsed;
  }

  async checkPrescriptionPhoto(
    consultationId: string,
    auth: ConsultationAuth,
    input: CheckPrescriptionPhotoInput,
    options: RequestOptions = {},
  ): Promise<CheckPrescriptionPhotoResponse> {
    if (
      !(ACCEPTED_PHOTO_MIME_TYPES as readonly string[]).includes(input.photo.type) ||
      input.photo.size === 0 ||
      input.photo.size > MAX_PHOTO_SIZE_BYTES
    ) {
      throw new ApiError({
        kind: 'http',
        status: 422,
        code: 'invalid_photo',
        message: 'The photo was missing or invalid.',
        retryable: false,
      });
    }
    const form = new FormData();
    form.append('photo', input.photo, input.filename ?? defaultPhotoFilename(input.photo.type));
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/medicine-checks/photo`,
      {
        method: 'POST',
        headers: this.consultationHeaders(auth),
        body: form,
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    const parsed = parseCheckPrescriptionPhotoResponse(result.body);
    if (!parsed.checks.every((check) => check.consultationId === consultationId)) {
      throw invalidResponse('The medicine check response did not match the contract.');
    }
    return parsed;
  }

  async createManualMedicineCheck(
    consultationId: string,
    auth: ConsultationAuth,
    input: CreateManualMedicineCheckInput,
    options: RequestOptions = {},
  ): Promise<MedicineCheck> {
    const fields = assertMedicineCheckFields(input);
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/medicine-checks/manual`,
      {
        method: 'POST',
        headers: {
          ...this.consultationHeaders(auth),
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ ...fields, belongsToConsultation: true }),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    const parsed = parseMedicineCheck(result.body);
    if (parsed.consultationId !== consultationId) {
      throw invalidResponse('The medicine check response did not match the contract.');
    }
    return parsed;
  }

  async confirmMedicineCheck(
    consultationId: string,
    auth: ConsultationAuth,
    medicineCheckId: string,
    input: ConfirmMedicineCheckInput,
    options: RequestOptions = {},
  ): Promise<MedicineCheck> {
    const fields = assertMedicineCheckFields(input);
    if (medicineCheckId.length === 0) {
      throw new ApiError({
        kind: 'http',
        status: 422,
        code: 'invalid_medicine_check',
        message: 'The medicine check was missing.',
        retryable: false,
      });
    }
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/medicine-checks/${encodeURIComponent(medicineCheckId)}/confirm`,
      {
        method: 'POST',
        headers: {
          ...this.consultationHeaders(auth),
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ ...fields, belongsToConsultation: true }),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    const parsed = parseMedicineCheck(result.body);
    if (parsed.id !== medicineCheckId || parsed.consultationId !== consultationId) {
      throw invalidResponse('The medicine check response did not match the contract.');
    }
    return parsed;
  }

  async getConsent(
    consultationId: string,
    options: GetConsentOptions,
  ): Promise<GetConsentResponse> {
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/consent`,
      {
        method: 'GET',
        headers: this.consultationHeaders(options.auth),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseGetConsentResponse(result.body);
  }

  async capturePatientConsent(
    consultationId: string,
    auth: ConsultationAuth,
    options: RequestOptions = {},
  ): Promise<ConsentRecord> {
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/consent/patient`,
      {
        method: 'POST',
        headers: this.consultationHeaders(auth),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseConsentRecord(result.body);
  }

  async captureClinicianConsent(
    consultationId: string,
    auth: ConsultationAuth,
    input: CaptureClinicianConsentInput,
    options: RequestOptions = {},
  ): Promise<ConsentRecord> {
    const method: ClinicianConsentMethod = input.method;
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/consent/clinician`,
      {
        method: 'POST',
        headers: {
          ...this.consultationHeaders(auth),
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ approved: input.approved, method }),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseConsentRecord(result.body);
  }

  async revokeConsent(
    consultationId: string,
    auth: ConsultationAuth,
    options: RequestOptions = {},
  ): Promise<ConsentRecord> {
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/consent/revoke`,
      {
        method: 'POST',
        headers: this.consultationHeaders(auth),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseConsentRecord(result.body);
  }

  async uploadRecording(
    consultationId: string,
    auth: ConsultationAuth,
    input: UploadRecordingInput,
    options: RequestOptions = {},
  ): Promise<UploadRecordingResponse> {
    const form = new FormData();
    form.append(
      'file',
      input.file,
      input.filename ?? defaultRecordingFilename(input.mimeType),
    );
    form.append('durationSeconds', String(input.durationSeconds));
    form.append('mimeType', input.mimeType);

    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/recording`,
      {
        method: 'POST',
        headers: this.consultationHeaders(auth),
        body: form,
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseUploadRecordingResponse(result.body);
  }

  async getRecordingStatus(
    consultationId: string,
    options: GetRecordingStatusOptions,
  ): Promise<GetRecordingStatusResponse> {
    const result = await this.send(
      `/consultations/${encodeURIComponent(consultationId)}/recording/status`,
      {
        method: 'GET',
        headers: this.consultationHeaders(options.auth),
      },
      options.signal,
    );
    if (!result.ok) throw toHttpError(result.status, result.body);
    return parseGetRecordingStatusResponse(result.body);
  }

  async getRecordingAudio(
    consultationId: string,
    options: GetRecordingAudioOptions,
  ): Promise<RecordingAudio> {
    const headers: Record<string, string> = this.consultationHeaders(options.auth);
    if (options.range) headers.Range = options.range;

    const response = await this.fetchResponse(
      `/consultations/${encodeURIComponent(consultationId)}/recording/audio`,
      {
        method: 'GET',
        headers,
      },
      options.signal,
    );
    if (!response.ok) {
      const body = await readJson(response);
      const error = toHttpError(response.status, body);
      if (response.status === 410) {
        throw new ApiError({
          kind: error.kind,
          status: error.status,
          code: error.code,
          correlationId: error.correlationId,
          retryable: error.retryable,
          message: RECORDING_AUDIO_EXPIRED_MESSAGE,
        });
      }
      throw error;
    }
    if (response.status !== 200 && response.status !== 206) {
      throw invalidResponse('The recording audio response did not match the contract.');
    }
    const mimeType = normalizeMimeType(response.headers.get('content-type'));
    if (!isAcceptedAudioMimeType(mimeType)) {
      throw invalidResponse('The recording audio response did not match the contract.');
    }
    const blob = await response.blob();
    return {
      status: response.status,
      blob,
      mimeType,
      acceptRanges: response.headers.get('accept-ranges'),
      contentRange: response.headers.get('content-range'),
    };
  }

  async getExplanationAudio(
    consultationId: string,
    auth: ConsultationAuth,
    input: GetExplanationAudioInput,
    options: RequestOptions = {},
  ): Promise<ExplanationAudioPart> {
    const part = input.part ?? 0;
    const response = await this.fetchResponse(
      `/consultations/${encodeURIComponent(consultationId)}/explanation/audio`,
      {
        method: 'POST',
        headers: {
          ...this.consultationHeaders(auth),
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ language: input.language, part }),
      },
      options.signal,
    );
    if (!response.ok) {
      const body = await readJson(response);
      throw toHttpError(response.status, body);
    }
    const mimeType = normalizeMimeType(response.headers.get('content-type'));
    if (mimeType !== 'audio/mpeg') {
      throw invalidResponse('The explanation audio response did not match the contract.');
    }
    const headers = parseExplanationAudioPartHeaders(response.headers, part);
    const blob = await response.blob();
    return { blob, mimeType: 'audio/mpeg', ...headers };
  }
}

export function createApiClient(options?: MedClarityApiClientOptions): MedClarityApiClient {
  return new MedClarityApiClient(options);
}
