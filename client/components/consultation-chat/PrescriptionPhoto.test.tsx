import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ApiError, type MedicineChecksApi } from '@/lib/api/client';
import type { MedicineCheck } from '@/lib/api/types';
import {
  MEDICINE_CHECK_BELONGS_LABEL,
  MEDICINE_CHECK_CLOSE_LABEL,
  MEDICINE_CHECK_CONFIRM_LABEL,
  MEDICINE_CHECK_MANUAL_OPEN_LABEL,
  MEDICINE_CHECK_MANUAL_SUBMIT_LABEL,
  MEDICINE_CHECK_MISMATCH_TITLE,
  MEDICINE_CHECK_NAME_LABEL,
  MEDICINE_CHECK_OPEN_LABEL,
  MEDICINE_CHECK_PRINTED_DOSE_LABEL,
  MEDICINE_CHECK_RETAKE_LABEL,
  MEDICINE_CHECK_RETRY_LABEL,
  MEDICINE_CHECK_STRENGTH_LABEL,
  MEDICINE_CHECK_TITLE,
  MEDICINE_CHECK_UNREADABLE_TITLE,
  MEDICINE_CHECK_UNVERIFIED_NOTE,
} from '@/lib/medicine_check/medicineCheckCopy';
import { PrescriptionPhoto, PrescriptionPhotoTrigger } from './PrescriptionPhoto';

/**
 * Prescription photo dialog states for FEAT-010 (C-024-C-027, screen
 * 04-consultation-chat): Open with per-medicine fields, confirmation blocked until the
 * medicine is confirmed to belong to this consultation, Photo mismatch with the
 * prescribed-medicine choice, Photo unverified with no dose explanation, Unreadable
 * with retake/manual entry, and Upload error with retry keeping the chosen photo.
 */

const auth = { accessToken: 'signed-token', sessionKey: 'session-key-1' };
const visitCandidates = [
  { id: 'item-1', label: 'Amlodipine 5 mg', medicineName: 'Amlodipine' },
];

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

function httpError(status: number): ApiError {
  return new ApiError({
    kind: 'http',
    status,
    code: `status_${status}`,
    message: 'server error',
    retryable: status >= 500,
    correlationId: 'corr-server',
  });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function makeApi(overrides: Partial<MedicineChecksApi> = {}) {
  const api: MedicineChecksApi = {
    listMedicineChecks: vi.fn(async () => ({ checks: [] })),
    checkPrescriptionPhoto: vi.fn(async () => ({ checks: [medicineCheck()] })),
    createManualMedicineCheck: vi.fn(async () => {
      throw new Error('createManualMedicineCheck was not stubbed');
    }),
    confirmMedicineCheck: vi.fn(async () => {
      throw new Error('confirmMedicineCheck was not stubbed');
    }),
    ...overrides,
  };
  return api;
}

function renderDialog(api: MedicineChecksApi, onClose = vi.fn()) {
  return render(
    <PrescriptionPhoto
      api={api}
      consultationId="consult-1"
      auth={auth}
      visitCandidates={visitCandidates}
      isOnline
      onClose={onClose}
    />,
  );
}

function photoInput(container: HTMLElement): HTMLInputElement {
  const input = container.querySelector<HTMLInputElement>('input[type="file"]');
  if (!input) throw new Error('photo input missing');
  return input;
}

describe('PrescriptionPhoto trigger (FEAT-010)', () => {
  it('renders the Stitch "Add prescription photo" pill', () => {
    const onOpen = vi.fn();
    render(<PrescriptionPhotoTrigger onOpen={onOpen} />);
    expect(screen.getByRole('button', { name: MEDICINE_CHECK_OPEN_LABEL })).toBeVisible();
  });
});

describe('PrescriptionPhoto dialog (FEAT-010, C-024-C-027)', () => {
  it('shows loaded fields, blocks confirm until belongs is confirmed, then confirms and saves read-only', async () => {
    const confirmed = medicineCheck({
      belongsToConsultation: true,
      status: 'confirmed',
      confirmedAt: '2026-12-17T10:06:00Z',
    });
    const confirmMedicineCheck = vi.fn(async () => confirmed);
    const api = makeApi({
      listMedicineChecks: vi.fn(async () => ({ checks: [medicineCheck()] })),
      confirmMedicineCheck,
    });
    const user = userEvent.setup();
    renderDialog(api);

    expect(screen.getByRole('dialog', { name: MEDICINE_CHECK_TITLE })).toBeVisible();
    const nameInput = await screen.findByLabelText(MEDICINE_CHECK_NAME_LABEL);
    expect(nameInput).toHaveValue('Amlodipine');
    expect(screen.getByLabelText(MEDICINE_CHECK_STRENGTH_LABEL)).toHaveValue('5 mg');
    expect(screen.getByLabelText(MEDICINE_CHECK_PRINTED_DOSE_LABEL)).toHaveValue(
      '1 tablet once daily in the morning',
    );

    const confirm = screen.getByRole('button', { name: MEDICINE_CHECK_CONFIRM_LABEL });
    expect(confirm).toBeDisabled();
    await user.click(screen.getByLabelText(MEDICINE_CHECK_BELONGS_LABEL));
    expect(confirm).toBeEnabled();
    await user.click(confirm);

    await waitFor(() =>
      expect(confirmMedicineCheck).toHaveBeenCalledWith(
        'consult-1',
        auth,
        'check-1',
        expect.objectContaining({
          medicineName: 'Amlodipine',
          strength: '5 mg',
          printedDose: '1 tablet once daily in the morning',
          belongsToConsultation: true,
        }),
      ),
    );
    expect(await screen.findByText('Confirmed')).toBeVisible();
    expect(screen.queryByLabelText(MEDICINE_CHECK_NAME_LABEL)).toBeNull();
    expect(screen.getByText(/Printed dose: 1 tablet once daily/)).toBeVisible();
  });

  it('flags a mismatch and sends the visit value when the user chooses the visit medicine', async () => {
    const mismatch = medicineCheck({
      status: 'mismatch',
      medicineName: 'Metformin',
      strength: '500 mg',
      printedDose: '1 tablet twice daily with meals',
      medicineReferenceId: null,
    });
    const confirmMedicineCheck = vi.fn(async (_c: string, _a: unknown, _id: string, input: unknown) =>
      medicineCheck({
        ...(input as object),
        belongsToConsultation: true,
        status: 'confirmed',
        confirmedAt: '2026-12-17T10:06:00Z',
      } as Partial<MedicineCheck>),
    );
    const api = makeApi({
      listMedicineChecks: vi.fn(async () => ({ checks: [mismatch] })),
      confirmMedicineCheck,
    });
    const user = userEvent.setup();
    renderDialog(api);
    await screen.findByLabelText(MEDICINE_CHECK_NAME_LABEL);

    expect(screen.getByText(new RegExp(MEDICINE_CHECK_MISMATCH_TITLE))).toBeVisible();
    const confirm = screen.getByRole('button', { name: MEDICINE_CHECK_CONFIRM_LABEL });
    await user.click(screen.getByLabelText(MEDICINE_CHECK_BELONGS_LABEL));
    // No prescribed-medicine choice yet: confirmation stays blocked.
    expect(confirm).toBeDisabled();

    await user.click(
      screen.getByLabelText(/The medicine in this visit: Amlodipine 5 mg/),
    );
    expect(confirm).toBeEnabled();
    await user.click(confirm);

    await waitFor(() => expect(confirmMedicineCheck).toHaveBeenCalled());
    const payload = confirmMedicineCheck.mock.calls[0][3] as {
      medicineName: string;
      strength: string;
      printedDose: string;
      belongsToConsultation: boolean;
    };
    expect(payload.medicineName).toBe('Amlodipine');
    expect(payload.strength).toBe('500 mg');
    expect(payload.belongsToConsultation).toBe(true);
  });

  it('marks a medicine outside the reference set unverified and adds no dose explanation', async () => {
    const unverified = medicineCheck({
      status: 'unverified',
      medicineName: 'Herbal tonic',
      strength: '250 ml',
      printedDose: 'Shake well before use',
      medicineReferenceId: null,
    });
    const api = makeApi({
      listMedicineChecks: vi.fn(async () => ({ checks: [unverified] })),
    });
    renderDialog(api);
    await screen.findByLabelText(MEDICINE_CHECK_NAME_LABEL);

    const dialog = screen.getByRole('dialog', { name: MEDICINE_CHECK_TITLE });
    expect(within(dialog).getByText('Unverified')).toBeVisible();
    expect(within(dialog).getByText(MEDICINE_CHECK_UNVERIFIED_NOTE)).toBeVisible();
    // The only dose text present is the printed field value itself.
    expect(within(dialog).getByLabelText(MEDICINE_CHECK_PRINTED_DOSE_LABEL)).toHaveValue(
      'Shake well before use',
    );
    expect(within(dialog).queryByText(/reference dose|How to use this medicine/i)).toBeNull();
  });

  it('lists multiple medicines separately and confirms each independently', async () => {
    const first = medicineCheck({ id: 'check-1' });
    const second = medicineCheck({
      id: 'check-2',
      medicineName: 'Metformin',
      strength: '500 mg',
      printedDose: '1 tablet twice daily with meals',
      uploadedAt: '2026-12-17T10:00:01Z',
    });
    const confirmMedicineCheck = vi.fn(async (_c: string, _a: unknown, id: string) =>
      medicineCheck({
        id,
        belongsToConsultation: true,
        status: 'confirmed',
        confirmedAt: '2026-12-17T10:06:00Z',
      }),
    );
    const api = makeApi({
      listMedicineChecks: vi.fn(async () => ({ checks: [first, second] })),
      confirmMedicineCheck,
    });
    const user = userEvent.setup();
    renderDialog(api);
    await screen.findAllByLabelText(MEDICINE_CHECK_NAME_LABEL);

    const nameInputs = screen.getAllByLabelText(MEDICINE_CHECK_NAME_LABEL);
    expect(nameInputs).toHaveLength(2);
    expect(nameInputs[0]).toHaveValue('Amlodipine');
    expect(nameInputs[1]).toHaveValue('Metformin');

    const belongsBoxes = screen.getAllByLabelText(MEDICINE_CHECK_BELONGS_LABEL);
    const confirmButtons = screen.getAllByRole('button', { name: MEDICINE_CHECK_CONFIRM_LABEL });
    await user.click(belongsBoxes[0]);
    await user.click(confirmButtons[0]);
    await waitFor(() =>
      expect(confirmMedicineCheck).toHaveBeenCalledWith(
        'consult-1',
        auth,
        'check-1',
        expect.anything(),
      ),
    );
    // The second medicine is untouched: still editable and unconfirmed.
    await waitFor(() => expect(screen.getAllByText('Confirmed')).toHaveLength(1));
    expect(screen.getAllByLabelText(MEDICINE_CHECK_NAME_LABEL)).toHaveLength(1);
    expect(screen.getAllByLabelText(MEDICINE_CHECK_NAME_LABEL)[0]).toHaveValue('Metformin');
  });

  it('routes an unreadable photo to retake/manual entry with empty fields, then saves manual entry', async () => {
    const created = medicineCheck({
      id: 'manual-1',
      belongsToConsultation: true,
      medicineName: 'Panadol',
      strength: '500 mg',
      printedDose: '2 tablets when in pain',
      confidence: null,
      photoObjectKey: null,
      expiresAt: null,
      status: 'unverified',
      medicineReferenceId: null,
      confirmedAt: '2026-12-17T10:07:00Z',
    });
    const createManualMedicineCheck = vi.fn(async () => created);
    const checkPrescriptionPhoto = vi.fn(async () => {
      throw httpError(422);
    });
    const api = makeApi({ checkPrescriptionPhoto, createManualMedicineCheck });
    const user = userEvent.setup();
    const { container } = renderDialog(api);
    await waitFor(() => expect(screen.queryByText(MEDICINE_CHECK_TITLE)).toBeVisible());

    const file = new File(['blurry'], 'blurry.jpg', { type: 'image/jpeg' });
    await user.upload(photoInput(container), file);

    expect(await screen.findByText(new RegExp(MEDICINE_CHECK_UNREADABLE_TITLE))).toBeVisible();
    expect(screen.getByRole('button', { name: MEDICINE_CHECK_RETAKE_LABEL })).toBeVisible();
    // Nothing was guessed: no medicine field inputs are populated from the photo.
    expect(screen.queryByLabelText(MEDICINE_CHECK_NAME_LABEL)).toBeNull();

    await user.click(
      within(screen.getByRole('alert')).getByRole('button', {
        name: MEDICINE_CHECK_MANUAL_OPEN_LABEL,
      }),
    );
    const nameInput = screen.getByLabelText(MEDICINE_CHECK_NAME_LABEL);
    expect(nameInput).toHaveValue('');
    await user.type(nameInput, 'Panadol');
    await user.type(screen.getByLabelText(MEDICINE_CHECK_STRENGTH_LABEL), '500 mg');
    await user.type(screen.getByLabelText(MEDICINE_CHECK_PRINTED_DOSE_LABEL), '2 tablets when in pain');
    const save = screen.getByRole('button', { name: MEDICINE_CHECK_MANUAL_SUBMIT_LABEL });
    expect(save).toBeDisabled();
    await user.click(screen.getByLabelText(MEDICINE_CHECK_BELONGS_LABEL));
    expect(save).toBeEnabled();
    await user.click(save);

    await waitFor(() =>
      expect(createManualMedicineCheck).toHaveBeenCalledWith(
        'consult-1',
        auth,
        expect.objectContaining({
          medicineName: 'Panadol',
          belongsToConsultation: true,
        }),
      ),
    );
    expect(await screen.findByText(/Printed dose: 2 tablets when in pain/)).toBeVisible();
    expect(screen.getByText('Unverified')).toBeVisible();
  });

  it('keeps the chosen photo on upload failure and retries the same file', async () => {
    let attempt = 0;
    const checkPrescriptionPhoto = vi.fn(
      async (_consultationId: string, _auth: unknown, _input: { photo: File }) => {
        attempt += 1;
        if (attempt === 1) throw httpError(502);
        return { checks: [medicineCheck()] };
      },
    );
    const api = makeApi({ checkPrescriptionPhoto });
    const user = userEvent.setup();
    const { container } = renderDialog(api);
    await waitFor(() => expect(screen.queryByText(MEDICINE_CHECK_TITLE)).toBeVisible());

    const file = new File(['pack'], 'pack.jpg', { type: 'image/jpeg' });
    await user.upload(photoInput(container), file);

    expect(await screen.findByRole('alert')).toBeVisible();
    expect(screen.getByText(/pack\.jpg/)).toBeVisible();
    const retry = screen.getByRole('button', { name: MEDICINE_CHECK_RETRY_LABEL });
    await user.click(retry);

    expect(await screen.findByLabelText(MEDICINE_CHECK_NAME_LABEL)).toHaveValue('Amlodipine');
    expect(checkPrescriptionPhoto).toHaveBeenCalledTimes(2);
    const firstCall = checkPrescriptionPhoto.mock.calls[0];
    const secondCall = checkPrescriptionPhoto.mock.calls[1];
    expect(firstCall).toBeDefined();
    expect(secondCall).toBeDefined();
    expect(secondCall?.[2].photo).toBe(firstCall?.[2].photo);
  });

  it('rejects an unsupported photo type client-side without uploading', async () => {
    const checkPrescriptionPhoto = vi.fn(async () => ({ checks: [medicineCheck()] }));
    const api = makeApi({ checkPrescriptionPhoto });
    const user = userEvent.setup();
    const { container } = renderDialog(api);
    await waitFor(() => expect(screen.queryByText(MEDICINE_CHECK_TITLE)).toBeVisible());

    // fireEvent bypasses the input accept filter so the client-side type guard runs.
    fireEvent.change(photoInput(container), {
      target: { files: [new File(['gif'], 'dance.gif', { type: 'image/gif' })] },
    });
    expect(await screen.findByRole('alert')).toBeVisible();
    expect(screen.getByRole('alert')).toHaveTextContent(/JPEG, PNG, or WebP/);
    expect(checkPrescriptionPhoto).not.toHaveBeenCalled();
  });

  it('blocks closing the dialog while a photo is being read', async () => {
    const reading = deferred<{ checks: MedicineCheck[] }>();
    const checkPrescriptionPhoto = vi.fn(async () => reading.promise);
    const api = makeApi({ checkPrescriptionPhoto });
    const onClose = vi.fn();
    const user = userEvent.setup();
    const { container } = renderDialog(api, onClose);
    await waitFor(() => expect(screen.queryByText(MEDICINE_CHECK_TITLE)).toBeVisible());

    await user.upload(
      photoInput(container),
      new File(['pack'], 'pack.jpg', { type: 'image/jpeg' }),
    );
    const close = screen.getByRole('button', { name: MEDICINE_CHECK_CLOSE_LABEL });
    expect(close).toBeDisabled();
    await user.keyboard('{Escape}');
    expect(onClose).not.toHaveBeenCalled();

    reading.resolve({ checks: [medicineCheck()] });
    expect(await screen.findByLabelText(MEDICINE_CHECK_NAME_LABEL)).toBeVisible();
    expect(close).toBeEnabled();
    await user.click(close);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('shows a load error with retry when existing checks cannot be loaded', async () => {
    let attempt = 0;
    const listMedicineChecks = vi.fn(async () => {
      attempt += 1;
      if (attempt === 1) throw httpError(502);
      return { checks: [medicineCheck()] };
    });
    const api = makeApi({ listMedicineChecks });
    const user = userEvent.setup();
    renderDialog(api);

    expect(await screen.findByRole('alert')).toBeVisible();
    await user.click(screen.getByRole('button', { name: MEDICINE_CHECK_RETRY_LABEL }));
    expect(await screen.findByLabelText(MEDICINE_CHECK_NAME_LABEL)).toHaveValue('Amlodipine');
    expect(listMedicineChecks).toHaveBeenCalledTimes(2);
  });
});