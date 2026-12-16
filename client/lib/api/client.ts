import type {
  AcceptedAudioMimeType,
  CaptureClinicianConsentInput,
  ClientRecording,
  ClinicianConsentMethod,
  ConsentRecord,
  Consultation,
  ConsultationAuth,
  ConsultationStatus,
  Explanation,
  ExplanationCitation,
  ExplanationLanguage,
  ExplanationReferenceField,
  ExplanationStatementWithCitations,
  ExplanationStatus,
  GetConsentResponse,
  GetExplanationResponse,
  GetRecordingStatusResponse,
  GetTranscriptResponse,
  GetVisitSummaryResponse,
  StartConsultationResponse,
  SummaryFlag,
  SummarySection,
  SummarySource,
  TranscriptSegment,
  TranscriptSpeaker,
  UploadRecordingInput,
  UploadRecordingResponse,
  VisitSummary,
  VisitSummaryItem,
} from './types';

/**
 * Typed HTTP client for the frozen MedClarity contracts used by the consent, recording,
 * transcript, visit summary, and grounded explanation flows.
 *
 * Anchors: C-004, C-006, C-008-C-018, C-020, C-028, FEAT-001, FEAT-002, FEAT-003, FEAT-004,
 * FEAT-005, NFR-015, NFR-020, NFR-021, NFR-035.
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
const EXPLANATION_STATUSES = ['pending', 'ready', 'failed'] as const;
const EXPLANATION_REFERENCE_FIELDS = ['uses', 'warnings', 'dose'] as const;
const MAX_EXPLANATION_TEXT_LENGTH = 4000;
const MAX_EXPLANATION_QUOTE_LENGTH = 2000;
const MAX_SUMMARY_TEXT_LENGTH = 2000;
const MAX_SUMMARY_GENERIC_NAME_LENGTH = 200;
const MAX_TRANSCRIPT_SECONDS = 600;
const MAX_TRANSCRIPT_TEXT_LENGTH = 4000;
const MAX_RECORDING_DURATION_SECONDS = 600;
const MAX_RECORDING_SIZE_BYTES = 26214400;

export type ApiErrorKind = 'http' | 'network' | 'invalid-response';

export interface ApiErrorInit {
  kind: ApiErrorKind;
  message: string;
  status?: number | null;
  code?: string | null;
  correlationId?: string | null;
  retryable?: boolean;
}

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  readonly code: string | null;
  readonly correlationId: string | null;
  readonly retryable: boolean;

  constructor(init: ApiErrorInit) {
    super(init.message);
    this.name = 'ApiError';
    this.kind = init.kind;
    this.status = init.status ?? null;
    this.code = init.code ?? null;
    this.correlationId = init.correlationId ?? null;
    this.retryable = init.retryable ?? false;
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

/** Grounded explanation routes from C-018 and C-020 (FEAT-005). */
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
  if (status === 422) return 'The recording request was missing or invalid.';
  if (status === 429) return 'Too many requests. Please try again shortly.';
  return 'The server could not complete the request. Please try again.';
}

function toHttpError(status: number, body: unknown): ApiError {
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
  });
}

export class MedClarityApiClient
  implements MedClarityApi, RecordingApi, SummaryApi, ExplanationApi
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

  private consultationHeaders(auth: ConsultationAuth): Record<string, string> {
    const headers: Record<string, string> = {
      ...this.baseHeaders(),
      Authorization: `Bearer ${auth.accessToken}`,
    };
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
  ): Promise<{ status: number; ok: boolean; body: unknown }> {
    const response = await this.fetchResponse(path, init, signal);
    const body = await readJson(response);
    return { status: response.status, ok: response.ok, body };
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
}

export function createApiClient(options?: MedClarityApiClientOptions): MedClarityApiClient {
  return new MedClarityApiClient(options);
}
