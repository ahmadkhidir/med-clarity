import { describe, expect, it } from 'vitest';
import { ApiError } from '@/lib/api/client';
import type { MedicineCheck, VisitSummaryItem } from '@/lib/api/types';
import {
  MEDICINE_CHECK_CONFIRM_CONFLICT,
  MEDICINE_CHECK_NOT_READY,
  MEDICINE_CHECK_UPLOAD_TOO_LARGE,
  MEDICINE_CHECK_UPLOAD_TYPE,
} from './medicineCheckCopy';
import {
  canConfirmCard,
  canSaveManual,
  confirmFailureMessage,
  confirmPayloadForCard,
  confidenceNeedsCheck,
  initialMedicineCheckState,
  medicineCheckReducer,
  mergeMedicineChecks,
  photoUploadFailureMessage,
  validateMedicineFields,
  validatePhotoFile,
  visitMedicineCandidates,
  type MedicineCheckCard,
} from './medicineCheckState';

function medicineCheck(overrides: Partial<MedicineCheck> = {}): MedicineCheck {
  return {
    id: 'check-1',
    consultationId: 'consult-1',
    belongsToConsultation: false,
    photoObjectKey: null,
    medicineName: 'Amlodipine',
    strength: '5 mg',
    printedDose: '1 tablet once daily in the morning',
    confidence: 0.92,
    status: 'pending',
    medicineReferenceId: 'ref-amlodipine',
    uploadedAt: '2026-12-17T10:00:00Z',
    expiresAt: '2026-12-18T10:00:00Z',
    confirmedAt: null,
    ...overrides,
  };
}

function cardFor(check: MedicineCheck, overrides: Partial<MedicineCheckCard> = {}): MedicineCheckCard {
  return {
    check,
    medicineName: check.medicineName,
    strength: check.strength,
    printedDose: check.printedDose,
    belongsToConsultation: check.belongsToConsultation,
    mismatchChoice: null,
    saved: check.status === 'confirmed' || check.confirmedAt !== null,
    confirming: false,
    confirmError: null,
    ...overrides,
  };
}

function summaryItem(overrides: Partial<VisitSummaryItem> = {}): VisitSummaryItem {
  return {
    id: 'item-1',
    summaryId: 'summary-1',
    section: 'medicines',
    text: 'Amlodipine 5 mg',
    position: 0,
    flags: [],
    genericName: 'Amlodipine',
    createdAt: '2026-12-14T10:06:00Z',
    sources: [],
    ...overrides,
  };
}

describe('prescription photo validation (C-025, FEAT-010)', () => {
  it('accepts JPEG/PNG/WebP within 10 MB and rejects other types and oversize', () => {
    expect(validatePhotoFile({ type: 'image/jpeg', size: 1024 })).toBeNull();
    expect(validatePhotoFile({ type: 'image/png', size: 10485760 })).toBeNull();
    expect(validatePhotoFile({ type: 'image/webp', size: 1024 })).toBeNull();
    expect(validatePhotoFile({ type: 'image/gif', size: 1024 })).toMatch(/JPEG, PNG, or WebP/);
    expect(validatePhotoFile({ type: 'image/jpeg', size: 10485761 })).toMatch(/10 MB/);
    expect(validatePhotoFile({ type: 'image/jpeg', size: 0 })).toMatch(/JPEG, PNG, or WebP/);
  });

  it('requires non-empty trimmed medicine fields within schema lengths', () => {
    expect(
      validateMedicineFields({ medicineName: ' Amlodipine ', strength: '5 mg', printedDose: 'daily' }),
    ).toBeNull();
    expect(
      validateMedicineFields({ medicineName: ' ', strength: '5 mg', printedDose: 'daily' }),
    ).toMatch(/medicine name, strength, and printed dose/);
    expect(
      validateMedicineFields({
        medicineName: 'x'.repeat(201),
        strength: '5 mg',
        printedDose: 'daily',
      }),
    ).toMatch(/too long/);
  });
});

describe('confirmation blocking (FEAT-010 acceptance criteria)', () => {
  it('blocks confirmation until the user confirms the medicine belongs to this consultation', () => {
    const card = cardFor(medicineCheck());
    expect(canConfirmCard(card)).toBe(false);
    expect(confirmPayloadForCard(card, [])).toBeNull();
    const confirmed = cardFor(medicineCheck(), { belongsToConsultation: true });
    expect(canConfirmCard(confirmed)).toBe(true);
    expect(confirmPayloadForCard(confirmed, [])).toMatchObject({
      medicineName: 'Amlodipine',
      belongsToConsultation: true,
    });
  });

  it('blocks a mismatch until the user chooses the visit or photo medicine', () => {
    const mismatch = medicineCheck({ status: 'mismatch', medicineName: 'Metformin', strength: '500 mg' });
    const candidates = visitMedicineCandidates([summaryItem()]);
    const unchosen = cardFor(mismatch, { belongsToConsultation: true });
    expect(canConfirmCard(unchosen)).toBe(false);
    expect(confirmPayloadForCard(unchosen, candidates)).toBeNull();

    // Photo choice sends the photo fields as read/seen by the user.
    const photoChoice = cardFor(mismatch, {
      belongsToConsultation: true,
      mismatchChoice: 'photo',
    });
    expect(confirmPayloadForCard(photoChoice, candidates)).toMatchObject({
      medicineName: 'Metformin',
      strength: '500 mg',
    });

    // Visit choice sends the visit medicine name with the user-checked strength/dose.
    const visitChoice = cardFor(mismatch, {
      belongsToConsultation: true,
      mismatchChoice: 'visit:item-1',
      strength: '5 mg',
      printedDose: '1 tablet once every morning',
    });
    expect(confirmPayloadForCard(visitChoice, candidates)).toEqual({
      medicineName: 'Amlodipine',
      strength: '5 mg',
      printedDose: '1 tablet once every morning',
      belongsToConsultation: true,
    });
  });

  it('never confirms an already saved check and requires complete fields', () => {
    const saved = cardFor(
      medicineCheck({ status: 'confirmed', belongsToConsultation: true, confirmedAt: '2026-12-17T10:05:00Z' }),
      { belongsToConsultation: true },
    );
    expect(canConfirmCard(saved)).toBe(false);
    const blanked = cardFor(medicineCheck(), {
      belongsToConsultation: true,
      strength: ' ',
    });
    expect(canConfirmCard(blanked)).toBe(false);
  });

  it('requires complete fields and belongs confirmation for manual entry (C-026)', () => {
    expect(
      canSaveManual({ medicineName: 'Panadol', strength: '500 mg', printedDose: 'twice daily', belongsToConsultation: false }),
    ).toBe(false);
    expect(
      canSaveManual({ medicineName: 'Panadol', strength: '', printedDose: 'twice daily', belongsToConsultation: true }),
    ).toBe(false);
    expect(
      canSaveManual({ medicineName: 'Panadol', strength: '500 mg', printedDose: 'twice daily', belongsToConsultation: true }),
    ).toBe(true);
  });
});

describe('visit medicine candidates (mismatch visit value, FEAT-004/FEAT-010)', () => {
  it('uses medicines-section items in position order, de-duplicated, generic name preferred', () => {
    const candidates = visitMedicineCandidates([
      summaryItem({ id: 'item-2', text: 'Metformin 500 mg', genericName: null, position: 1 }),
      summaryItem({ id: 'item-1', text: 'Panadol 500 mg', genericName: 'Paracetamol', position: 0 }),
      summaryItem({ id: 'item-dup', text: 'paracetamol', genericName: 'Paracetamol', position: 2 }),
      summaryItem({ id: 'item-other', section: 'condition', text: 'High blood pressure', genericName: null }),
    ]);
    expect(candidates).toEqual([
      { id: 'item-1', label: 'Panadol 500 mg (generic: Paracetamol)', medicineName: 'Paracetamol' },
      { id: 'item-2', label: 'Metformin 500 mg', medicineName: 'Metformin 500 mg' },
    ]);
  });
});

describe('confidence presentation (FEAT-010)', () => {
  it('flags only low-confidence reads for a careful check', () => {
    expect(confidenceNeedsCheck(medicineCheck({ confidence: 0.4 }))).toBe(true);
    expect(confidenceNeedsCheck(medicineCheck({ confidence: 0.7 }))).toBe(false);
    expect(confidenceNeedsCheck(medicineCheck({ confidence: 0.95 }))).toBe(false);
    expect(confidenceNeedsCheck(medicineCheck({ confidence: null }))).toBe(false);
  });
});

describe('failure copy mapping (C-025-C-027)', () => {
  function httpError(status: number): ApiError {
    return new ApiError({ kind: 'http', status, code: 'x', message: 'server', retryable: true });
  }

  it('maps photo upload failures by status', () => {
    expect(photoUploadFailureMessage(httpError(413))).toBe(MEDICINE_CHECK_UPLOAD_TOO_LARGE);
    expect(photoUploadFailureMessage(httpError(415))).toBe(MEDICINE_CHECK_UPLOAD_TYPE);
    expect(photoUploadFailureMessage(httpError(409))).toBe(MEDICINE_CHECK_NOT_READY);
    expect(photoUploadFailureMessage(httpError(502))).toMatch(/could not be uploaded/);
    expect(
      photoUploadFailureMessage(new ApiError({ kind: 'network', message: 'down', retryable: true })),
    ).toMatch(/could not be uploaded/);
  });

  it('maps an already-confirmed confirm failure to the conflict copy', () => {
    expect(confirmFailureMessage(httpError(409))).toBe(MEDICINE_CHECK_CONFIRM_CONFLICT);
    expect(confirmFailureMessage(httpError(422))).toMatch(/could not confirm/);
  });
});

describe('medicine check flow reducer (FEAT-010)', () => {
  it('creates one unconfirmed card per medicine read from a photo', () => {
    const checks = [
      medicineCheck({ id: 'check-1' }),
      medicineCheck({ id: 'check-2', medicineName: 'Metformin', strength: '500 mg' }),
    ];
    const next = medicineCheckReducer(initialMedicineCheckState, { type: 'photo/ready', checks });
    expect(next.reading).toBe(false);
    expect(Object.keys(next.cards).sort()).toEqual(['check-1', 'check-2']);
    expect(next.cards['check-1'].belongsToConsultation).toBe(false);
    expect(canConfirmCard(next.cards['check-1'])).toBe(false);
  });

  it('keeps the chosen photo name on upload failure so retry keeps flow state', () => {
    const selected = medicineCheckReducer(initialMedicineCheckState, {
      type: 'photo/selected',
      fileName: 'pack.jpg',
    });
    const failed = medicineCheckReducer(selected, { type: 'photo/failed', message: 'nope' });
    expect(failed.selectedPhotoName).toBe('pack.jpg');
    expect(failed.uploadError).toBe('nope');
    expect(failed.checks).toEqual([]);
  });

  it('marks an unreadable photo without creating cards or guessing fields', () => {
    const next = medicineCheckReducer(initialMedicineCheckState, { type: 'photo/unreadable' });
    expect(next.unreadable).toBe(true);
    expect(next.checks).toEqual([]);
    expect(next.cards).toEqual({});
    const manual = medicineCheckReducer(next, { type: 'manual/open' });
    expect(manual.manual).toEqual({
      medicineName: '',
      strength: '',
      printedDose: '',
      belongsToConsultation: false,
    });
  });

  it('appends a saved manual card and closes the manual form', () => {
    const opened = medicineCheckReducer(initialMedicineCheckState, { type: 'manual/open' });
    const created = medicineCheck({
      id: 'manual-1',
      belongsToConsultation: true,
      photoObjectKey: null,
      confidence: null,
      expiresAt: null,
      status: 'unverified',
      medicineReferenceId: null,
      confirmedAt: '2026-12-17T10:05:00Z',
    });
    const next = medicineCheckReducer(opened, { type: 'manual/created', check: created });
    expect(next.manualOpen).toBe(false);
    expect(next.cards['manual-1'].saved).toBe(true);
    expect(next.cards['manual-1'].check.status).toBe('unverified');
  });

  it('marks a confirmed card saved with the server-stored values', () => {
    const ready = medicineCheckReducer(initialMedicineCheckState, {
      type: 'photo/ready',
      checks: [medicineCheck()],
    });
    const confirmed = medicineCheck({
      belongsToConsultation: true,
      status: 'confirmed',
      medicineName: 'Amlodipine',
      strength: '5 mg',
      printedDose: '1 tablet every morning',
      confirmedAt: '2026-12-17T10:06:00Z',
    });
    const next = medicineCheckReducer(ready, { type: 'card/confirmed', check: confirmed });
    expect(next.cards['check-1'].saved).toBe(true);
    expect(next.cards['check-1'].printedDose).toBe('1 tablet every morning');
    expect(next.cards['check-1'].confirming).toBe(false);
  });

  it('confirms medicines independently: confirming one leaves the other editable', () => {
    const checks = [medicineCheck({ id: 'check-1' }), medicineCheck({ id: 'check-2', medicineName: 'Metformin' })];
    const ready = medicineCheckReducer(initialMedicineCheckState, { type: 'photo/ready', checks });
    const confirmed = medicineCheck({
      id: 'check-1',
      belongsToConsultation: true,
      status: 'confirmed',
      confirmedAt: '2026-12-17T10:06:00Z',
    });
    const next = medicineCheckReducer(ready, { type: 'card/confirmed', check: confirmed });
    expect(next.cards['check-1'].saved).toBe(true);
    expect(next.cards['check-2'].saved).toBe(false);
    expect(next.cards['check-2'].confirming).toBe(false);
  });

  it('merges checks by id ordered by uploadedAt', () => {
    const merged = mergeMedicineChecks(
      [medicineCheck({ id: 'b', uploadedAt: '2026-12-17T11:00:00Z' })],
      [
        medicineCheck({ id: 'a', uploadedAt: '2026-12-17T10:00:00Z' }),
        medicineCheck({ id: 'b', uploadedAt: '2026-12-17T11:00:00Z', medicineName: 'Changed' }),
      ],
    );
    expect(merged.map((check) => check.id)).toEqual(['a', 'b']);
    expect(merged[1].medicineName).toBe('Changed');
  });
});