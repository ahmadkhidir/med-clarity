/**
 * Contract-derived types for the HTTP/JSON boundary (`.contracts/api/openapi.yaml`).
 *
 * Entity shapes mirror `.contracts/schemas/*.json` and are never extended locally; every
 * transport-only envelope is kept explicit next to the contract it comes from.
 * Anchors: C-004, C-008, C-009, C-010, C-011, FEAT-001, NFR-015, NFR-021.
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

/** Credentials accepted by consultation-scoped consent routes (C-008-C-011). */
export interface ConsultationAuth {
  accessToken: string;
  sessionKey?: string;
}
