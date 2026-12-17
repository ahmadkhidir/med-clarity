import { ApiError } from '@/lib/api/client';
import type {
  MedicineCheck,
  MedicineCheckFieldsInput,
  VisitSummaryItem,
} from '@/lib/api/types';
import {
  normalizeMedicineName,
  summaryItemDisplayText,
} from '@/lib/summary/summaryView';
import {
  MEDICINE_CHECK_BLOCKED_COPY,
  MEDICINE_CHECK_CONFIRM_CONFLICT,
  MEDICINE_CHECK_CONFIRM_ERROR,
  MEDICINE_CHECK_FIELDS_EMPTY_ERROR,
  MEDICINE_CHECK_FIELDS_TOO_LONG_ERROR,
  MEDICINE_CHECK_LOAD_ERROR,
  MEDICINE_CHECK_MANUAL_ERROR,
  MEDICINE_CHECK_NOT_READY,
  MEDICINE_CHECK_PHOTO_SIZE_ERROR,
  MEDICINE_CHECK_PHOTO_TYPE_ERROR,
  MEDICINE_CHECK_UPLOAD_ERROR,
  MEDICINE_CHECK_UPLOAD_TOO_LARGE,
  MEDICINE_CHECK_UPLOAD_TYPE,
} from './medicineCheckCopy';

/**
 * Prescription-photo flow state for FEAT-010 (C-024-C-027, screen 04-consultation-chat).
 *
 * One pending MedicineCheck per medicine read from a photo (C-025) is shown as its own
 * card with editable name, strength, and printed dose. Nothing is stored as confirmed
 * until the user confirms that medicine belongs to this consultation and confirms the
 * fields (C-027); an unreadable photo (422) keeps the flow on the retake/manual path
 * with no fields guessed and no MedicineCheck created. Photo text is untrusted data
 * (NFR-020) and never enters logs; the photo object key is never rendered (C-024).
 */

export const MAX_PHOTO_SIZE_BYTES = 10485760;
export const ACCEPTED_PHOTO_MIME_TYPES = ['image/jpeg', 'image/png', 'image/webp'] as const;
/** Below this confidence the read is presented with a check-carefully note (FEAT-010). */
export const LOW_CONFIDENCE_THRESHOLD = 0.7;
export const MAX_MEDICINE_NAME_LENGTH = 200;
export const MAX_MEDICINE_STRENGTH_LENGTH = 100;
export const MAX_MEDICINE_PRINTED_DOSE_LENGTH = 200;

/** A medicine named in the visit summary, offered as the visit value on a mismatch. */
export interface VisitMedicineCandidate {
  /** SummaryItem id, used in the mismatch choice key. */
  id: string;
  /** Patient-visible visit text, e.g. "Panadol (generic: Paracetamol)". */
  label: string;
  /** Name sent when the user chooses the visit value on confirm (C-027). */
  medicineName: string;
}

export interface MedicineCheckCard {
  check: MedicineCheck;
  medicineName: string;
  strength: string;
  printedDose: string;
  belongsToConsultation: boolean;
  /** 'photo', or 'visit:<summary item id>' after a mismatch choice (C-027). */
  mismatchChoice: string | null;
  /** True once the server has the fields confirmed/saved, so the card is read-only. */
  saved: boolean;
  confirming: boolean;
  confirmError: string | null;
}

export interface ManualMedicineDraft {
  medicineName: string;
  strength: string;
  printedDose: string;
  belongsToConsultation: boolean;
}

export interface MedicineCheckFlowState {
  phase: 'loading' | 'ready' | 'loadError';
  loadError: string | null;
  checks: MedicineCheck[];
  cards: Record<string, MedicineCheckCard>;
  reading: boolean;
  unreadable: boolean;
  uploadError: string | null;
  selectedPhotoName: string | null;
  manualOpen: boolean;
  manual: ManualMedicineDraft;
  manualSaving: boolean;
  manualError: string | null;
}

export type MedicineCheckAction =
  | { type: 'reset' }
  | { type: 'load/start' }
  | { type: 'load/ready'; checks: MedicineCheck[] }
  | { type: 'load/failed'; message: string }
  | { type: 'photo/selected'; fileName: string }
  | { type: 'photo/submitStart' }
  | { type: 'photo/ready'; checks: MedicineCheck[] }
  | { type: 'photo/unreadable' }
  | { type: 'photo/failed'; message: string }
  | { type: 'manual/open' }
  | { type: 'manual/close' }
  | { type: 'manual/field'; field: 'medicineName' | 'strength' | 'printedDose'; value: string }
  | { type: 'manual/belongs'; value: boolean }
  | { type: 'manual/submitStart' }
  | { type: 'manual/created'; check: MedicineCheck }
  | { type: 'manual/failed'; message: string }
  | {
      type: 'card/field';
      checkId: string;
      field: 'medicineName' | 'strength' | 'printedDose';
      value: string;
    }
  | { type: 'card/belongs'; checkId: string; value: boolean }
  | { type: 'card/mismatchChoice'; checkId: string; choice: string }
  | { type: 'card/confirmStart'; checkId: string }
  | { type: 'card/confirmed'; check: MedicineCheck }
  | { type: 'card/confirmFailed'; checkId: string; message: string };

export const emptyManualDraft: ManualMedicineDraft = {
  medicineName: '',
  strength: '',
  printedDose: '',
  belongsToConsultation: false,
};

export const initialMedicineCheckState: MedicineCheckFlowState = {
  phase: 'loading',
  loadError: null,
  checks: [],
  cards: {},
  reading: false,
  unreadable: false,
  uploadError: null,
  selectedPhotoName: null,
  manualOpen: false,
  manual: { ...emptyManualDraft },
  manualSaving: false,
  manualError: null,
};

/** Merges checks by id (incoming wins) ordered by uploadedAt ascending (C-024). */
export function mergeMedicineChecks(
  existing: readonly MedicineCheck[],
  incoming: readonly MedicineCheck[],
): MedicineCheck[] {
  const byId = new Map<string, MedicineCheck>();
  for (const check of existing) byId.set(check.id, check);
  for (const check of incoming) byId.set(check.id, check);
  return Array.from(byId.values()).sort(
    (left, right) => Date.parse(left.uploadedAt) - Date.parse(right.uploadedAt),
  );
}

function cardForCheck(
  check: MedicineCheck,
  previous: MedicineCheckCard | undefined,
  savedOverride?: boolean,
): MedicineCheckCard {
  const saved =
    savedOverride ?? (check.status === 'confirmed' || check.confirmedAt !== null);
  if (previous && !saved) {
    return {
      ...previous,
      check,
      saved,
      confirming: false,
      confirmError: null,
    };
  }
  return {
    check,
    medicineName: check.medicineName,
    strength: check.strength,
    printedDose: check.printedDose,
    belongsToConsultation: check.belongsToConsultation,
    mismatchChoice: null,
    saved,
    confirming: false,
    confirmError: null,
  };
}

function cardsFromChecks(
  checks: readonly MedicineCheck[],
  previous: Readonly<Record<string, MedicineCheckCard>>,
): Record<string, MedicineCheckCard> {
  const cards: Record<string, MedicineCheckCard> = {};
  for (const check of checks) {
    cards[check.id] = cardForCheck(check, previous[check.id]);
  }
  return cards;
}

/** Returns the validation message for a chosen photo file, or null when it may be uploaded. */
export function validatePhotoFile(file: { type: string; size: number }): string | null {
  if (!(ACCEPTED_PHOTO_MIME_TYPES as readonly string[]).includes(file.type)) {
    return MEDICINE_CHECK_PHOTO_TYPE_ERROR;
  }
  if (file.size === 0) return MEDICINE_CHECK_PHOTO_TYPE_ERROR;
  if (file.size > MAX_PHOTO_SIZE_BYTES) return MEDICINE_CHECK_PHOTO_SIZE_ERROR;
  return null;
}

/** Returns the validation message for typed/edited medicine fields, or null when complete. */
export function validateMedicineFields(fields: {
  medicineName: string;
  strength: string;
  printedDose: string;
}): string | null {
  const medicineName = fields.medicineName.trim();
  const strength = fields.strength.trim();
  const printedDose = fields.printedDose.trim();
  if (!medicineName || !strength || !printedDose) {
    return MEDICINE_CHECK_FIELDS_EMPTY_ERROR;
  }
  if (
    medicineName.length > MAX_MEDICINE_NAME_LENGTH ||
    strength.length > MAX_MEDICINE_STRENGTH_LENGTH ||
    printedDose.length > MAX_MEDICINE_PRINTED_DOSE_LENGTH
  ) {
    return MEDICINE_CHECK_FIELDS_TOO_LONG_ERROR;
  }
  return null;
}

/** True when the photo read confidence is low enough to ask for a careful check. */
export function confidenceNeedsCheck(check: MedicineCheck): boolean {
  return check.confidence !== null && check.confidence < LOW_CONFIDENCE_THRESHOLD;
}

/** Visit medicines from the ready visit summary, de-duplicated by normalized name (FEAT-004). */
export function visitMedicineCandidates(
  items: readonly VisitSummaryItem[],
): VisitMedicineCandidate[] {
  const seen = new Set<string>();
  const candidates: VisitMedicineCandidate[] = [];
  const medicines = items
    .filter((item) => item.section === 'medicines')
    .slice()
    .sort((left, right) => left.position - right.position);
  for (const item of medicines) {
    const medicineName = (item.genericName ?? item.text).trim();
    if (!medicineName) continue;
    const key = normalizeMedicineName(medicineName);
    if (seen.has(key)) continue;
    seen.add(key);
    candidates.push({
      id: item.id,
      label: summaryItemDisplayText(item),
      medicineName,
    });
  }
  return candidates;
}

/** True when a card may be confirmed: belongs confirmed, fields complete, mismatch chosen. */
export function canConfirmCard(card: MedicineCheckCard): boolean {
  if (card.saved || card.confirming) return false;
  if (!card.belongsToConsultation) return false;
  if (validateMedicineFields(card) !== null) return false;
  if (card.check.status === 'mismatch' && card.mismatchChoice === null) return false;
  return true;
}

/**
 * Resolves the C-027 payload for a card, or null when confirmation is blocked. On a
 * mismatch the chosen visit candidate supplies the medicine name while strength and
 * printed dose stay the editable field values the user checked against the pack; the
 * photo choice sends the field values as read/edited.
 */
export function confirmPayloadForCard(
  card: MedicineCheckCard,
  candidates: readonly VisitMedicineCandidate[],
): MedicineCheckFieldsInput | null {
  if (!canConfirmCard(card)) return null;
  let medicineName = card.medicineName.trim();
  if (card.check.status === 'mismatch') {
    if (card.mismatchChoice === 'photo') {
      // Photo value: the (possibly edited) fields are sent as they stand.
    } else if (card.mismatchChoice?.startsWith('visit:')) {
      const candidateId = card.mismatchChoice.slice('visit:'.length);
      const candidate = candidates.find((entry) => entry.id === candidateId);
      if (!candidate) return null;
      medicineName = candidate.medicineName;
    } else {
      return null;
    }
  }
  const payload: MedicineCheckFieldsInput = {
    medicineName,
    strength: card.strength.trim(),
    printedDose: card.printedDose.trim(),
    belongsToConsultation: true,
  };
  if (validateMedicineFields(payload) !== null) return null;
  return payload;
}

/** True when the manual-entry form may be saved (C-026): complete fields, belongs confirmed. */
export function canSaveManual(draft: ManualMedicineDraft, saving = false): boolean {
  if (saving || !draft.belongsToConsultation) return false;
  return validateMedicineFields(draft) === null;
}

function messageForStatus(
  status: number | null,
  fallback: string,
): string {
  switch (status) {
    case 401:
      return MEDICINE_CHECK_BLOCKED_COPY.unauthorized;
    case 403:
      return MEDICINE_CHECK_BLOCKED_COPY.consent;
    case 404:
      return MEDICINE_CHECK_BLOCKED_COPY.not_found;
    case 410:
      return MEDICINE_CHECK_BLOCKED_COPY.expired;
    default:
      return fallback;
  }
}

/** Maps a C-025 failure to upload copy; 422 (unreadable) is reported by the caller. */
export function photoUploadFailureMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.kind === 'network') return MEDICINE_CHECK_UPLOAD_ERROR;
    if (error.status === 413) return MEDICINE_CHECK_UPLOAD_TOO_LARGE;
    if (error.status === 415) return MEDICINE_CHECK_UPLOAD_TYPE;
    if (error.status === 409) return MEDICINE_CHECK_NOT_READY;
    return messageForStatus(error.status, MEDICINE_CHECK_UPLOAD_ERROR);
  }
  return MEDICINE_CHECK_UPLOAD_ERROR;
}

/** Maps a C-027 failure to confirm copy for one card. */
export function confirmFailureMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 409) return MEDICINE_CHECK_CONFIRM_CONFLICT;
    if (error.status === 422) return MEDICINE_CHECK_CONFIRM_ERROR;
    return messageForStatus(error.status, MEDICINE_CHECK_CONFIRM_ERROR);
  }
  return MEDICINE_CHECK_CONFIRM_ERROR;
}

/** Maps a C-026 failure to manual-entry copy. */
export function manualFailureMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 422) return MEDICINE_CHECK_MANUAL_ERROR;
    return messageForStatus(error.status, MEDICINE_CHECK_MANUAL_ERROR);
  }
  return MEDICINE_CHECK_MANUAL_ERROR;
}

/** Maps a C-024 failure to list-loading copy. */
export function loadFailureMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return messageForStatus(error.status, MEDICINE_CHECK_LOAD_ERROR);
  }
  return MEDICINE_CHECK_LOAD_ERROR;
}

function withCard(
  state: MedicineCheckFlowState,
  checkId: string,
  update: (card: MedicineCheckCard) => MedicineCheckCard,
): MedicineCheckFlowState {
  const card = state.cards[checkId];
  if (!card) return state;
  return { ...state, cards: { ...state.cards, [checkId]: update(card) } };
}

export function medicineCheckReducer(
  state: MedicineCheckFlowState,
  action: MedicineCheckAction,
): MedicineCheckFlowState {
  switch (action.type) {
    case 'reset':
      return { ...initialMedicineCheckState, manual: { ...emptyManualDraft } };
    case 'load/start':
      return { ...state, phase: 'loading', loadError: null };
    case 'load/ready': {
      const checks = mergeMedicineChecks(state.checks, action.checks);
      return {
        ...state,
        phase: 'ready',
        loadError: null,
        checks,
        cards: cardsFromChecks(checks, state.cards),
      };
    }
    case 'load/failed':
      return { ...state, phase: 'loadError', loadError: action.message };
    case 'photo/selected':
      return {
        ...state,
        selectedPhotoName: action.fileName,
        unreadable: false,
        uploadError: null,
      };
    case 'photo/submitStart':
      return { ...state, reading: true, unreadable: false, uploadError: null };
    case 'photo/ready': {
      const checks = mergeMedicineChecks(state.checks, action.checks);
      return {
        ...state,
        reading: false,
        unreadable: false,
        uploadError: null,
        checks,
        cards: cardsFromChecks(checks, state.cards),
      };
    }
    case 'photo/unreadable':
      return { ...state, reading: false, unreadable: true, uploadError: null };
    case 'photo/failed':
      return { ...state, reading: false, uploadError: action.message };
    case 'manual/open':
      return {
        ...state,
        manualOpen: true,
        manualError: null,
        // Manual entry starts empty: no fields are guessed from an unreadable photo.
        manual: { ...emptyManualDraft },
      };
    case 'manual/close':
      return { ...state, manualOpen: false, manualError: null, manualSaving: false };
    case 'manual/field':
      return {
        ...state,
        manualError: null,
        manual: { ...state.manual, [action.field]: action.value },
      };
    case 'manual/belongs':
      return {
        ...state,
        manual: { ...state.manual, belongsToConsultation: action.value },
      };
    case 'manual/submitStart':
      return { ...state, manualSaving: true, manualError: null };
    case 'manual/created': {
      const checks = mergeMedicineChecks(state.checks, [action.check]);
      const cards = cardsFromChecks(checks, state.cards);
      cards[action.check.id] = cardForCheck(action.check, cards[action.check.id], true);
      return {
        ...state,
        checks,
        cards,
        manualOpen: false,
        manualSaving: false,
        manualError: null,
        manual: { ...emptyManualDraft },
        unreadable: false,
      };
    }
    case 'manual/failed':
      return { ...state, manualSaving: false, manualError: action.message };
    case 'card/field':
      return withCard(state, action.checkId, (card) => ({
        ...card,
        [action.field]: action.value,
        confirmError: null,
      }));
    case 'card/belongs':
      return withCard(state, action.checkId, (card) => ({
        ...card,
        belongsToConsultation: action.value,
      }));
    case 'card/mismatchChoice':
      return withCard(state, action.checkId, (card) => ({
        ...card,
        mismatchChoice: action.choice,
      }));
    case 'card/confirmStart':
      return withCard(state, action.checkId, (card) => ({
        ...card,
        confirming: true,
        confirmError: null,
      }));
    case 'card/confirmed': {
      const checks = mergeMedicineChecks(state.checks, [action.check]);
      const cards = cardsFromChecks(checks, state.cards);
      cards[action.check.id] = cardForCheck(action.check, cards[action.check.id], true);
      // The confirmed values are what the server stored (C-027), so the saved card
      // shows them read-only.
      cards[action.check.id] = {
        ...cards[action.check.id],
        medicineName: action.check.medicineName,
        strength: action.check.strength,
        printedDose: action.check.printedDose,
        belongsToConsultation: true,
      };
      return { ...state, checks, cards };
    }
    case 'card/confirmFailed':
      return withCard(state, action.checkId, (card) => ({
        ...card,
        confirming: false,
        confirmError: action.message,
      }));
  }
}
