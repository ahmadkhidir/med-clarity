/**
 * Contract-derived types for the HTTP/JSON boundary (`.contracts/api/openapi.yaml`).
 *
 * Entity shapes mirror `.contracts/schemas/*.json` and are never extended locally; every
 * transport-only envelope is kept explicit next to the contract it comes from.
 * Anchors: C-004, C-008-C-017, C-024-C-028, FEAT-001, FEAT-002, FEAT-003, FEAT-004,
 * FEAT-010, NFR-015, NFR-020, NFR-021.
 */

export type ConsultationStatus =
  | 'consent_pending'
  | 'recording'
  | 'processing'
  | 'ready'
  | 'failed'
  | 'deleted';

/** `Consultation` entity (C-004, C-006, C-007, C-011). */
export interface Consultation {
  id: string;
  status: ConsultationStatus;
  createdAt: string;
  updatedAt: string;
  followUpDate: string | null;
  retentionExpiresAt: string;
}

/** C-005 list row: Consultation lifecycle fields plus medicine names from the visit summary medicines section (FEAT-011). Deleted and expired consultations are absent server-side. */
export interface ConsultationListItem {
  id: string;
  status: ConsultationStatus;
  createdAt: string;
  followUpDate: string | null;
  retentionExpiresAt: string;
  medicines: string[];
}

/** C-005 response envelope; consultations are ordered newest `createdAt` first. */
export interface ListConsultationsResponse {
  consultations: ConsultationListItem[];
}

/** `ConsentRecord.consentMethod` stored by the server (C-008-C-011). */
export type ConsentMethod = 'screen' | 'spoken' | 'mixed';

/** `ConsentRecord` entity (C-008, C-009, C-010, C-011). */
export interface ConsentRecord {
  id: string;
  consultationId: string;
  patientConsented: boolean;
  clinicianConsented: boolean;
  patientConsentedAt: string | null;
  clinicianConsentedAt: string | null;
  consentMethod: ConsentMethod;
  declinedAt: string | null;
  revokedAt: string | null;
  createdAt: string;
}

/** Request-only method for C-010; the stored record becomes `mixed` after spoken approval. */
export type ClinicianConsentMethod = 'screen' | 'spoken';

/** C-004 response envelope. `accessToken` is transport-only and shown once. */
export interface StartConsultationResponse {
  consultation: Consultation;
  accessToken: string;
}

/** C-008 response envelope; `consent` is null before any consent action. */
export interface GetConsentResponse {
  consent: ConsentRecord | null;
}

/** C-010 request body. */
export interface CaptureClinicianConsentInput {
  approved: boolean;
  method: ClinicianConsentMethod;
}

/** Error envelope shared by every contract path (`ErrorResponse`). */
export interface ErrorEnvelope {
  error: {
    code: string;
    message: string;
    correlationId: string;
    retryable?: boolean;
  };
}

/**
 * Credentials accepted by consultation-scoped routes (C-005-C-007, C-006, C-008-C-014).
 * `accessToken` is the signed-link bearer; when it is omitted the owning browser session
 * key in `X-Session-Key` authorizes the request instead (FEAT-011 History restore).
 */
export interface ConsultationAuth {
  accessToken?: string;
  sessionKey?: string;
}

/** Audio MIME types accepted by C-012, C-013, and C-014 (NFR-020). */
export type AcceptedAudioMimeType = 'audio/webm' | 'audio/mp4' | 'audio/mpeg' | 'audio/wav';

/** `Recording.status` from `.contracts/schemas/Recording.json`. */
export type RecordingStatus = 'uploaded' | 'accepted' | 'rejected' | 'transcribed' | 'deleted';

/** `Recording.rejectionReason` from `.contracts/schemas/Recording.json`. */
export type RecordingRejectionReason =
  | 'microphone_denied'
  | 'no_speech'
  | 'too_long'
  | 'unsupported_format'
  | 'upload_failed';

/**
 * Client-visible `Recording` fields returned by C-012 and C-013. `objectKey` is deliberately
 * absent because the contract keeps it server-side.
 */
export interface ClientRecording {
  id: string;
  status: RecordingStatus;
  durationSeconds: number;
  mimeType: AcceptedAudioMimeType;
  sizeBytes: number;
  rejectionReason: RecordingRejectionReason | null;
  uploadedAt: string;
  expiresAt: string;
}

/** C-012 request input; `file` is sent as the multipart `file` part. */
export interface UploadRecordingInput {
  file: Blob;
  filename?: string;
  durationSeconds: number;
  mimeType: AcceptedAudioMimeType;
}

/** C-012 response envelope. */
export interface UploadRecordingResponse {
  recording: ClientRecording;
}

/** C-013 response envelope; `recording` is null before upload. */
export interface GetRecordingStatusResponse {
  recording: ClientRecording | null;
}

/** `TranscriptSegment.speaker` from `.contracts/schemas/TranscriptSegment.json`. */
export type TranscriptSpeaker = 'clinician' | 'patient' | 'unclear';

/**
 * `TranscriptSegment` entity (C-015). Sensitive health data: raw recognized words with an
 * unclear marker when confidence is below 0.70 or speakers overlap (FEAT-003).
 */
export interface TranscriptSegment {
  id: string;
  consultationId: string;
  recordingId: string;
  speaker: TranscriptSpeaker;
  startSeconds: number;
  endSeconds: number;
  text: string;
  confidence: number;
  unclear: boolean;
  createdAt: string;
}

/** C-015 response envelope; segments are ordered by `startSeconds` ascending. */
export interface GetTranscriptResponse {
  segments: TranscriptSegment[];
}

/** `VisitSummary.status` from `.contracts/schemas/VisitSummary.json` (C-017, FEAT-004). */
export type VisitSummaryStatus = 'pending' | 'ready' | 'failed';

/** `SummaryItem.section` from `.contracts/schemas/SummaryItem.json` (FEAT-004). */
export type SummarySection =
  | 'condition'
  | 'tests'
  | 'medicines'
  | 'follow_up'
  | 'warning_signs';

/** `SummaryItem.flags` values driving patient-visible labels and notes (FEAT-004). */
export type SummaryFlag =
  | 'unconfirmed_dose'
  | 'corrected_instruction'
  | 'result_not_in_visit'
  | 'similar_medicine_name'
  | 'unverified_medicine';

/** `VisitSummary` entity (C-017). Sensitive health data. */
export interface VisitSummary {
  id: string;
  consultationId: string;
  status: VisitSummaryStatus;
  createdAt: string;
  updatedAt: string;
}

/** `SummaryItem` entity (C-017). Sensitive health data. */
export interface SummaryItem {
  id: string;
  summaryId: string;
  section: SummarySection;
  text: string;
  position: number;
  flags: SummaryFlag[];
  genericName: string | null;
  createdAt: string;
}

/** `SummarySource` entity (C-017); transcript segment quote only. */
export interface SummarySource {
  id: string;
  summaryItemId: string;
  segmentId: string;
  quote: string;
}

/** C-017 response item: the SummaryItem fields with its SummarySource records. */
export interface VisitSummaryItem extends SummaryItem {
  sources: SummarySource[];
}

/** C-017 response envelope; `items` is ordered by section then position. */
export interface GetVisitSummaryResponse {
  summary: VisitSummary;
  items: VisitSummaryItem[];
}

/** Credentials accepted by consultation-scoped routes (C-006, C-008-C-018, C-020, C-028). */
export type ConsultationScopedAuth = ConsultationAuth;

/** Explanation.language from .contracts/schemas/Explanation.json (C-018, C-019, FEAT-005). */
export type ExplanationLanguage = 'en-NG' | 'pcm' | 'ha' | 'yo' | 'ig';

/** Explanation.status (C-018, C-020). */
export type ExplanationStatus = 'pending' | 'ready' | 'failed';

/** ExplanationCitation.referenceField values (C-018, FEAT-005). */
export type ExplanationReferenceField = 'uses' | 'warnings' | 'dose';

/** Explanation entity (C-018, C-020). Sensitive health data. */
export interface Explanation {
  id: string;
  consultationId: string;
  language: ExplanationLanguage;
  status: ExplanationStatus;
  createdAt: string;
  updatedAt: string;
}

/**
 * ExplanationCitation entity (C-018). Sensitive health data. Exactly one of segmentId and
 * medicineReferenceId is set; reference citations carry null timestamp and no audio.
 */
export interface ExplanationCitation {
  id: string;
  statementId: string;
  segmentId: string | null;
  medicineReferenceId: string | null;
  referenceField: ExplanationReferenceField | null;
  quote: string;
  quoteTranslation: string | null;
  quoteLanguage: ExplanationLanguage | null;
  createdAt: string;
  quoteStartSeconds: number | null;
}

/** ExplanationStatement entity (C-018); flags and caveats live in the statement text. */
export interface ExplanationStatement {
  id: string;
  explanationId: string;
  section: SummarySection;
  text: string;
  position: number;
  createdAt: string;
}

/** C-018 response item: the ExplanationStatement fields with its citations. */
export interface ExplanationStatementWithCitations extends ExplanationStatement {
  citations: ExplanationCitation[];
}

/** C-018 response envelope; statements are ordered by section then position. */
export interface GetExplanationResponse {
  explanation: Explanation;
  statements: ExplanationStatementWithCitations[];
}

/** C-019 request body; the initial en-NG version is not a valid translation target. */
export interface TranslateExplanationInput {
  language: ExplanationLanguage;
}

/** C-019 response envelope; same shape as C-018 for the requested language version. */
export type TranslateExplanationResponse = GetExplanationResponse;

/** C-021 request body (FEAT-008); `part` is a transport-only zero-based part index. */
export interface GetExplanationAudioInput {
  language: ExplanationLanguage;
  part?: number;
}

/**
 * One C-021 audio part (FEAT-008). Duration, index, and count are transport-only headers;
 * the explanation text itself stays in the C-018 version and is never carried here.
 */
export interface ExplanationAudioPart {
  blob: Blob;
  mimeType: 'audio/mpeg';
  durationSeconds: number;
  partIndex: number;
  partCount: number;
}

/** Message.role values from .contracts/schemas/Message.json (C-022, C-023, FEAT-006). */
export type MessageRole = 'patient' | 'agent';

/** Message.kind values from .contracts/schemas/Message.json (C-022, C-023, FEAT-009). */
export type MessageKind = 'question' | 'answer' | 'refusal' | 'escalation' | 'emergency';

/** Message.classification values from .contracts/schemas/Message.json (C-022, C-023). */
export type MessageClassification = 'answerable' | 'unclear' | 'out_of_scope' | 'emergency';

/** Message entity (C-022, C-023). Sensitive health data: one patient question or agent reply. */
export interface Message {
  id: string;
  consultationId: string;
  role: MessageRole;
  kind: MessageKind;
  text: string;
  language: ExplanationLanguage;
  classification: MessageClassification | null;
  reason: string | null;
  nextStep: string | null;
  createdAt: string;
}

/**
 * MessageCitation entity (C-022, C-023). Sensitive health data: transcript or reference
 * source supporting an agent reply. Exactly one of segmentId and medicineReferenceId is set;
 * reference citations carry no timestamp or quote language.
 */
export interface MessageCitation {
  id: string;
  messageId: string;
  segmentId: string | null;
  medicineReferenceId: string | null;
  referenceField: ExplanationReferenceField | null;
  quote: string;
  quoteTranslation: string | null;
  quoteLanguage: ExplanationLanguage | null;
  createdAt: string;
  quoteStartSeconds: number | null;
}

/** C-022 response item: Message fields with reply citations, ordered oldest to newest. */
export interface MessageWithCitations extends Message {
  citations: MessageCitation[];
}

/** C-022 response envelope; messages are ordered oldest to newest, question before reply. */
export interface GetConversationResponse {
  messages: MessageWithCitations[];
}

/** C-023 request body plus the transport-only X-Request-Token header value. */
export interface AskFollowUpInput {
  text: string;
  language: ExplanationLanguage;
  /** Transport-only idempotency token for retrying the same pending question. */
  requestToken: string;
}

/** C-023 response envelope for one accepted follow-up exchange. */
export interface AskFollowUpResponse {
  patientMessage: Message;
  reply: Message;
  citations: MessageCitation[];
}

/** Preference.language values from .contracts/schemas/Preference.json (C-002, C-003). */
export type PreferenceLanguage = ExplanationLanguage;

/** Preference.textSize values from .contracts/schemas/Preference.json (C-003). */
export type PreferenceTextSize = 'default' | 'large' | 'xlarge';

/**
 * `Preference` entity (C-002, C-003). Personal data: display and language preferences for one
 * browser session, bound server-side to the opaque `X-Session-Key`.
 */
export interface Preference {
  id: string;
  sessionKey: string;
  language: PreferenceLanguage;
  textSize: PreferenceTextSize;
  highContrast: boolean;
  autoplay: boolean;
  reduceMotion: boolean;
  updatedAt: string;
}

/** C-002 response envelope; `preference` is null when no preference is saved yet. */
export interface GetPreferencesResponse {
  preference: Preference | null;
}

/** C-003 request body; the server assigns `id`, `sessionKey`, and `updatedAt`. */
export interface SavePreferencesInput {
  language: PreferenceLanguage;
  textSize: PreferenceTextSize;
  highContrast: boolean;
  autoplay: boolean;
  reduceMotion: boolean;
}

/** MedicineCheck.status values from .contracts/schemas/MedicineCheck.json (C-024-C-027, FEAT-010). */
export type MedicineCheckStatus = 'pending' | 'confirmed' | 'mismatch' | 'unverified';

/**
 * MedicineCheck entity (C-024-C-027). Sensitive health data: medicine fields read from a
 * prescription photo or typed in by hand, plus whether the user confirmed the medicine
 * belongs to this consultation. `photoObjectKey` is never exposed by the server (C-024)
 * and is always null on the client; the client never renders it.
 */
export interface MedicineCheck {
  id: string;
  consultationId: string;
  belongsToConsultation: boolean;
  photoObjectKey: string | null;
  medicineName: string;
  strength: string;
  printedDose: string;
  confidence: number | null;
  status: MedicineCheckStatus;
  medicineReferenceId: string | null;
  uploadedAt: string;
  expiresAt: string | null;
  confirmedAt: string | null;
}

/** C-024 response envelope; checks are ordered by uploadedAt ascending. */
export interface ListMedicineChecksResponse {
  checks: MedicineCheck[];
}

/** C-025 request input; the photo is sent as the multipart `photo` part (JPEG, PNG, or WebP, max 10 MB). */
export interface CheckPrescriptionPhotoInput {
  photo: Blob;
  filename?: string;
}

/** C-025 response envelope; one medicine check per medicine read from the photo. */
export interface CheckPrescriptionPhotoResponse {
  checks: MedicineCheck[];
}

/** Chosen medicine fields shared by C-026 manual entry and C-027 confirmation (FEAT-010). */
export interface MedicineCheckFieldsInput {
  medicineName: string;
  strength: string;
  printedDose: string;
  /** Must be true: the user confirms the medicine belongs to this consultation. */
  belongsToConsultation: boolean;
}

/** C-026 request body; stored with belongsToConsultation true, no photo key, and no confidence. */
export type CreateManualMedicineCheckInput = MedicineCheckFieldsInput;

/** C-027 request body; on a mismatch the chosen (visit or photo) name, strength, and printed dose. */
export type ConfirmMedicineCheckInput = MedicineCheckFieldsInput;

