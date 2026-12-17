'use client';

import { useEffect, useReducer, useRef, useState } from 'react';
import { ApiError, type MedicineChecksApi } from '@/lib/api/client';
import type { ConsultationAuth, MedicineCheck } from '@/lib/api/types';
import {
  MEDICINE_CHECK_BELONGS_HINT,
  MEDICINE_CHECK_BELONGS_LABEL,
  MEDICINE_CHECK_CLOSE_LABEL,
  MEDICINE_CHECK_CONFIRM_BLOCKED_BELONGS,
  MEDICINE_CHECK_CONFIRM_BLOCKED_MISMATCH,
  MEDICINE_CHECK_CONFIRM_LABEL,
  MEDICINE_CHECK_CONFIRMING_LABEL,
  MEDICINE_CHECK_FIELDS_EMPTY_ERROR,
  MEDICINE_CHECK_LOW_CONFIDENCE_NOTE,
  MEDICINE_CHECK_LOADING_LABEL,
  MEDICINE_CHECK_MANUAL_BACK_LABEL,
  MEDICINE_CHECK_MANUAL_OPEN_LABEL,
  MEDICINE_CHECK_MANUAL_SAVING_LABEL,
  MEDICINE_CHECK_MANUAL_SUBMIT_LABEL,
  MEDICINE_CHECK_MANUAL_TITLE,
  MEDICINE_CHECK_MISMATCH_MESSAGE,
  MEDICINE_CHECK_MISMATCH_NO_VISIT,
  MEDICINE_CHECK_MISMATCH_LEGEND,
  MEDICINE_CHECK_MISMATCH_TITLE,
  MEDICINE_CHECK_NAME_LABEL,
  MEDICINE_CHECK_OFFLINE_MESSAGE,
  MEDICINE_CHECK_OPEN_LABEL,
  MEDICINE_CHECK_PRINTED_DOSE_LABEL,
  MEDICINE_CHECK_PRINTED_DOSE_PREFIX,
  MEDICINE_CHECK_READING_STATUS,
  MEDICINE_CHECK_RETAKE_LABEL,
  MEDICINE_CHECK_RETRY_LABEL,
  MEDICINE_CHECK_SELECTED_PREFIX,
  MEDICINE_CHECK_STATUS_LABELS,
  MEDICINE_CHECK_STRENGTH_LABEL,
  MEDICINE_CHECK_TITLE,
  MEDICINE_CHECK_UNREADABLE_MESSAGE,
  MEDICINE_CHECK_UNREADABLE_TITLE,
  MEDICINE_CHECK_UNVERIFIED_NOTE,
  MEDICINE_CHECK_UPLOAD_HINT,
  MEDICINE_CHECK_UPLOAD_LABEL,
  medicineCheckPhotoOptionLabel,
  medicineCheckVisitOptionLabel,
} from '@/lib/medicine_check/medicineCheckCopy';
import {
  canConfirmCard,
  canSaveManual,
  confirmFailureMessage,
  confirmPayloadForCard,
  confidenceNeedsCheck,
  initialMedicineCheckState,
  loadFailureMessage,
  manualFailureMessage,
  medicineCheckReducer,
  photoUploadFailureMessage,
  validateMedicineFields,
  validatePhotoFile,
  type MedicineCheckCard,
  type VisitMedicineCandidate,
} from '@/lib/medicine_check/medicineCheckState';
import { AlertCircleIcon, AlertTriangleIcon, CameraIcon, RetryIcon } from './ChatIcons';
import styles from './ConsultationChat.module.css';

/**
 * Prescription photo flow for FEAT-010 (screen 04-consultation-chat, Library: Prescription
 * photo, C-024-C-027, Stitch Consultation Chat dialog). "Add prescription photo" opens a
 * modal that blocks the chat until closed: the user takes or chooses a photo, each medicine
 * read from it is listed separately with editable name/strength/printed-dose fields, and
 * nothing is stored as confirmed until the user confirms that medicine belongs to this
 * consultation. A mismatch offers the visit or photo value (C-027); a medicine outside the
 * reference set is marked unverified with no dose explanation added; an unreadable photo
 * (422) offers retake or manual entry (C-026) with no fields guessed; a failed upload keeps
 * the chosen photo here for retry. Loaded checks come from C-024.
 */

const PRIMARY_BUTTON_CLASS =
  'inline-flex min-h-control w-full items-center justify-center gap-space-2 rounded-md bg-primary-700 p-space-4 font-body text-label text-primary-100 transition-colors hover:bg-primary-900 disabled:cursor-not-allowed disabled:bg-surface-secondary disabled:text-text-secondary';
const SECONDARY_BUTTON_CLASS =
  'inline-flex min-h-touch-target items-center justify-center gap-space-2 rounded-md border-1 border-neutral-500 bg-surface px-space-4 py-space-2 font-body text-label text-text-primary transition-colors hover:bg-primary-100 disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary';
const INPUT_CLASS =
  'min-h-control w-full rounded-md border-1 border-neutral-500 bg-surface px-space-4 py-space-2 font-body text-body-md text-text-primary focus:border-primary-500 disabled:cursor-not-allowed disabled:border-neutral-300 disabled:bg-surface-secondary disabled:text-text-secondary';
const FIELD_LABEL_CLASS =
  'font-body text-label text-text-primary';

export interface PrescriptionPhotoTriggerProps {
  onOpen: () => void;
  disabled?: boolean;
}

/** Pill trigger beside the language picker in the Stitch Consultation Chat header. */
export function PrescriptionPhotoTrigger({ onOpen, disabled = false }: PrescriptionPhotoTriggerProps) {
  return (
    <button
      type="button"
      onClick={onOpen}
      disabled={disabled}
      aria-haspopup="dialog"
      className="inline-flex min-h-touch-target items-center justify-center gap-space-2 rounded-full border-1 border-primary-300 bg-surface px-space-3 py-space-1 font-body text-label text-primary-900 transition-colors hover:bg-primary-100 disabled:cursor-not-allowed disabled:text-text-secondary"
    >
      <CameraIcon className="size-icon shrink-0" />
      <span>{MEDICINE_CHECK_OPEN_LABEL}</span>
    </button>
  );
}

export interface PrescriptionPhotoProps {
  api: MedicineChecksApi;
  consultationId: string;
  auth: ConsultationAuth;
  visitCandidates: readonly VisitMedicineCandidate[];
  isOnline: boolean;
  onClose: () => void;
}

function StatusChip({ check }: { check: MedicineCheck }) {
  const label = MEDICINE_CHECK_STATUS_LABELS[check.status];
  const tone =
    check.status === 'mismatch' || check.status === 'unverified'
      ? 'border-warning-500 bg-warning-100 text-warning-900'
      : check.status === 'confirmed'
        ? 'border-primary-300 bg-primary-100 text-primary-900'
        : 'border-neutral-300 bg-surface-secondary text-text-secondary';
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded-full border-1 px-space-2 py-space-1 font-body text-caption ${tone}`}
    >
      {label}
    </span>
  );
}

function MedicineField({
  id,
  label,
  value,
  onChange,
  disabled,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  disabled: boolean;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-space-1">
      <label htmlFor={id} className={FIELD_LABEL_CLASS}>
        {label}
      </label>
      <input
        id={id}
        type="text"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
        autoComplete="off"
        className={INPUT_CLASS}
      />
    </div>
  );
}

interface MedicineCardProps {
  card: MedicineCheckCard;
  index: number;
  visitCandidates: readonly VisitMedicineCandidate[];
  actionsDisabled: boolean;
  onField: (field: 'medicineName' | 'strength' | 'printedDose', value: string) => void;
  onBelongs: (value: boolean) => void;
  onMismatchChoice: (choice: string) => void;
  onConfirm: () => void;
}

function MedicineCard({
  card,
  index,
  visitCandidates,
  actionsDisabled,
  onField,
  onBelongs,
  onMismatchChoice,
  onConfirm,
}: MedicineCardProps) {
  const { check } = card;
  if (card.saved) {
    return (
      <article
        data-medicine-check={check.id}
        data-status={check.status}
        aria-label={`${check.medicineName} ${check.strength}`.trim()}
        className="flex flex-col gap-space-2 rounded-md border-1 border-neutral-300 bg-surface p-space-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-space-2">
          <span className="font-body text-label text-text-primary">
            {[check.medicineName, check.strength].filter(Boolean).join(' ')}
          </span>
          <StatusChip check={check} />
        </div>
        <p className="font-body text-body-md text-text-secondary">
          {MEDICINE_CHECK_PRINTED_DOSE_PREFIX} {check.printedDose}
        </p>
        {check.status === 'unverified' && (
          <p className="font-body text-body-md text-warning-900">
            {MEDICINE_CHECK_UNVERIFIED_NOTE}
          </p>
        )}
      </article>
    );
  }

  const confirmDisabled = actionsDisabled || !canConfirmCard(card);
  const blockedHint =
    check.status === 'mismatch' && card.mismatchChoice === null
      ? MEDICINE_CHECK_CONFIRM_BLOCKED_MISMATCH
      : !card.belongsToConsultation
        ? MEDICINE_CHECK_CONFIRM_BLOCKED_BELONGS
        : validateMedicineFields(card)
          ? MEDICINE_CHECK_FIELDS_EMPTY_ERROR
          : null;
  const heading = `Medicine ${index + 1}`;

  return (
    <article
      data-medicine-check={check.id}
      data-status={check.status}
      aria-labelledby={`medicine-check-title-${check.id}`}
      className="flex flex-col gap-space-3 rounded-md border-1 border-neutral-300 bg-surface p-space-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-space-2">
        <h3
          id={`medicine-check-title-${check.id}`}
          className="font-body text-label text-text-primary"
        >
          {heading}
        </h3>
        <StatusChip check={check} />
      </div>

      {confidenceNeedsCheck(check) && (
        <p className="rounded-md border-1 border-warning-300 bg-warning-100 p-space-3 font-body text-body-md text-warning-900">
          {MEDICINE_CHECK_LOW_CONFIDENCE_NOTE}
        </p>
      )}

      <MedicineField
        id={`medicine-name-${check.id}`}
        label={MEDICINE_CHECK_NAME_LABEL}
        value={card.medicineName}
        onChange={(value) => onField('medicineName', value)}
        disabled={actionsDisabled}
      />
      <MedicineField
        id={`medicine-strength-${check.id}`}
        label={MEDICINE_CHECK_STRENGTH_LABEL}
        value={card.strength}
        onChange={(value) => onField('strength', value)}
        disabled={actionsDisabled}
      />
      <MedicineField
        id={`medicine-dose-${check.id}`}
        label={MEDICINE_CHECK_PRINTED_DOSE_LABEL}
        value={card.printedDose}
        onChange={(value) => onField('printedDose', value)}
        disabled={actionsDisabled}
      />

      {check.status === 'unverified' && (
        <p className="font-body text-body-md text-warning-900">
          {MEDICINE_CHECK_UNVERIFIED_NOTE}
        </p>
      )}

      {check.status === 'mismatch' && (
        <fieldset className="flex flex-col gap-space-2 rounded-md border-1 border-warning-500 bg-warning-100 p-space-3">
          <legend className="sr-only">{MEDICINE_CHECK_MISMATCH_LEGEND}</legend>
          <p className="flex items-start gap-space-2 font-body text-body-md text-warning-900">
            <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
            <span>
              <span className="font-medium">{MEDICINE_CHECK_MISMATCH_TITLE}.</span>{' '}
              {MEDICINE_CHECK_MISMATCH_MESSAGE}
            </span>
          </p>
          <label className="flex min-h-touch-target cursor-pointer items-center gap-space-3 rounded-md border-1 border-warning-300 bg-surface p-space-3">
            <input
              type="radio"
              name={`mismatch-${check.id}`}
              value="photo"
              checked={card.mismatchChoice === 'photo'}
              onChange={() => onMismatchChoice('photo')}
              disabled={actionsDisabled}
              className="size-icon shrink-0 accent-warning-700"
            />
            <span className="font-body text-body-md text-text-primary">
              {medicineCheckPhotoOptionLabel(check.medicineName, check.strength)}
            </span>
          </label>
          {visitCandidates.length > 0 ? (
            visitCandidates.map((candidate) => (
              <label
                key={candidate.id}
                className="flex min-h-touch-target cursor-pointer items-center gap-space-3 rounded-md border-1 border-warning-300 bg-surface p-space-3"
              >
                <input
                  type="radio"
                  name={`mismatch-${check.id}`}
                  value={`visit:${candidate.id}`}
                  checked={card.mismatchChoice === `visit:${candidate.id}`}
                  onChange={() => onMismatchChoice(`visit:${candidate.id}`)}
                  disabled={actionsDisabled}
                  className="size-icon shrink-0 accent-warning-700"
                />
                <span className="font-body text-body-md text-text-primary">
                  {medicineCheckVisitOptionLabel(candidate.label)}
                </span>
              </label>
            ))
          ) : (
            <p className="font-body text-body-md text-warning-900">
              {MEDICINE_CHECK_MISMATCH_NO_VISIT}
            </p>
          )}
        </fieldset>
      )}

      <div className="flex flex-col gap-space-1">
        <label className="flex min-h-touch-target cursor-pointer items-center gap-space-3 rounded-md border-1 border-neutral-300 bg-surface p-space-3 hover:border-primary-500">
          <input
            type="checkbox"
            checked={card.belongsToConsultation}
            onChange={(event) => onBelongs(event.target.checked)}
            disabled={actionsDisabled}
            className="size-icon shrink-0 accent-primary-700"
          />
          <span className="font-body text-body-md text-text-primary">
            {MEDICINE_CHECK_BELONGS_LABEL}
          </span>
        </label>
        <p className="font-body text-caption text-text-secondary">
          {MEDICINE_CHECK_BELONGS_HINT}
        </p>
      </div>

      {card.confirmError && (
        <p
          role="alert"
          className="rounded-md border-1 border-error-300 bg-error-100 p-space-3 font-body text-body-md text-error-900"
        >
          {card.confirmError}
        </p>
      )}

      <button
        type="button"
        onClick={onConfirm}
        disabled={confirmDisabled}
        aria-describedby={
          blockedHint && !card.confirming ? `confirm-hint-${check.id}` : undefined
        }
        className={PRIMARY_BUTTON_CLASS}
      >
        {card.confirming ? MEDICINE_CHECK_CONFIRMING_LABEL : MEDICINE_CHECK_CONFIRM_LABEL}
      </button>
      {blockedHint && !card.confirming && (
        <p id={`confirm-hint-${check.id}`} className="font-body text-caption text-text-secondary">
          {blockedHint}
        </p>
      )}
    </article>
  );
}

export function PrescriptionPhoto({
  api,
  consultationId,
  auth,
  visitCandidates,
  isOnline,
  onClose,
}: PrescriptionPhotoProps) {
  const [state, dispatch] = useReducer(medicineCheckReducer, initialMedicineCheckState);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const stateRef = useRef(state);
  stateRef.current = state;

  const busy =
    state.reading ||
    state.manualSaving ||
    Object.values(state.cards).some((card) => card.confirming);
  const busyRef = useRef(busy);
  busyRef.current = busy;

  const loadChecks = async (signal?: AbortSignal): Promise<void> => {
    dispatch({ type: 'load/start' });
    try {
      const response = await api.listMedicineChecks(consultationId, { auth, signal });
      dispatch({ type: 'load/ready', checks: response.checks });
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') return;
      dispatch({ type: 'load/failed', message: loadFailureMessage(error) });
    }
  };

  useEffect(() => {
    const previousFocus =
      typeof document !== 'undefined' ? (document.activeElement as HTMLElement | null) : null;
    closeButtonRef.current?.focus();
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    void loadChecks(controller.signal);
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        if (busyRef.current) return;
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== 'Tab') return;
      const panel = panelRef.current;
      if (!panel) return;
      const focusable = Array.from(
        panel.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], input:not([disabled]), select, textarea',
        ),
      ).filter((element) => element.getAttribute('aria-hidden') !== 'true');
      if (focusable.length === 0) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;
      if (event.shiftKey && (active === first || !panel.contains(active))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (active === last || !panel.contains(active))) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      controller.abort();
      document.removeEventListener('keydown', handleKeyDown);
      if (previousFocus && typeof previousFocus.focus === 'function') {
        previousFocus.focus();
      }
    };
    // Load once when the dialog opens; the screen mounts a fresh dialog per open.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const submitPhoto = async (file: File): Promise<void> => {
    const validation = validatePhotoFile(file);
    if (validation) {
      dispatch({ type: 'photo/failed', message: validation });
      return;
    }
    dispatch({ type: 'photo/submitStart' });
    try {
      const response = await api.checkPrescriptionPhoto(consultationId, auth, {
        photo: file,
        filename: file.name || undefined,
      });
      dispatch({ type: 'photo/ready', checks: response.checks });
      setSelectedFile(null);
      dispatch({ type: 'photo/selected', fileName: '' });
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') return;
      if (error instanceof ApiError && error.status === 422) {
        // Unreadable/blurry/handwritten: no MedicineCheck exists and no fields are guessed.
        dispatch({ type: 'photo/unreadable' });
        return;
      }
      dispatch({ type: 'photo/failed', message: photoUploadFailureMessage(error) });
    }
  };

  const handleFileChange = (file: File | null): void => {
    if (!file) return;
    setSelectedFile(file);
    dispatch({ type: 'photo/selected', fileName: file.name });
    void submitPhoto(file);
  };

  const handleConfirm = (card: MedicineCheckCard): void => {
    const payload = confirmPayloadForCard(card, visitCandidates);
    if (!payload) return;
    dispatch({ type: 'card/confirmStart', checkId: card.check.id });
    void (async () => {
      try {
        const confirmed = await api.confirmMedicineCheck(
          consultationId,
          auth,
          card.check.id,
          payload,
        );
        dispatch({ type: 'card/confirmed', check: confirmed });
      } catch (error) {
        if (error instanceof DOMException && error.name === 'AbortError') return;
        dispatch({
          type: 'card/confirmFailed',
          checkId: card.check.id,
          message: confirmFailureMessage(error),
        });
        if (error instanceof ApiError && error.status === 409) {
          // Already confirmed elsewhere: refresh the saved state from C-024.
          void loadChecks();
        }
      }
    })();
  };

  const handleManualSave = (): void => {
    const draft = stateRef.current.manual;
    const fieldsError = validateMedicineFields(draft);
    if (fieldsError) {
      dispatch({ type: 'manual/failed', message: fieldsError });
      return;
    }
    if (!canSaveManual(draft)) return;
    dispatch({ type: 'manual/submitStart' });
    void (async () => {
      try {
        const created = await api.createManualMedicineCheck(consultationId, auth, {
          medicineName: draft.medicineName.trim(),
          strength: draft.strength.trim(),
          printedDose: draft.printedDose.trim(),
          belongsToConsultation: true,
        });
        dispatch({ type: 'manual/created', check: created });
      } catch (error) {
        if (error instanceof DOMException && error.name === 'AbortError') return;
        dispatch({ type: 'manual/failed', message: manualFailureMessage(error) });
      }
    })();
  };

  const handleClose = (): void => {
    if (busy) return;
    onClose();
  };

  const interactionsDisabled = busy || !isOnline;
  const cards = state.checks
    .map((check) => state.cards[check.id])
    .filter((card): card is MedicineCheckCard => Boolean(card));

  return (
    <div
      className="fixed inset-0 z-30 flex items-end justify-center bg-neutral-900/40 p-space-4 phablet:items-center"
      onClick={(event) => {
        if (event.target === event.currentTarget) handleClose();
      }}
    >
      <section
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="prescription-photo-title"
        aria-busy={busy}
        data-prescription-photo="dialog"
        className={`flex max-h-full w-full max-w-tablet flex-col gap-space-4 overflow-y-auto rounded-t-xl border-1 border-neutral-300 bg-surface p-space-5 text-text-primary shadow-3 phablet:rounded-xl ${styles.evidencePanelEnter}`}
      >
        <header className="flex items-center justify-between gap-space-3">
          <h2
            id="prescription-photo-title"
            className="font-display text-heading-md text-primary-900"
          >
            {MEDICINE_CHECK_TITLE}
          </h2>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={handleClose}
            disabled={busy}
            className="inline-flex min-h-touch-target items-center justify-center rounded-md px-space-3 py-space-1 font-body text-label text-primary-700 transition-colors hover:bg-primary-100 disabled:cursor-not-allowed disabled:text-text-secondary"
          >
            {MEDICINE_CHECK_CLOSE_LABEL}
          </button>
        </header>

        {!isOnline && (
          <p
            role="status"
            className="rounded-md border-1 border-warning-300 bg-warning-100 p-space-3 font-body text-body-md text-warning-900"
          >
            {MEDICINE_CHECK_OFFLINE_MESSAGE}
          </p>
        )}

        {state.manualOpen ? (
          <div className="flex flex-col gap-space-3" data-manual-entry="true">
            <h3 className="font-display text-heading-md text-primary-900">
              {MEDICINE_CHECK_MANUAL_TITLE}
            </h3>
            <MedicineField
              id="manual-medicine-name"
              label={MEDICINE_CHECK_NAME_LABEL}
              value={state.manual.medicineName}
              onChange={(value) =>
                dispatch({ type: 'manual/field', field: 'medicineName', value })
              }
              disabled={interactionsDisabled}
            />
            <MedicineField
              id="manual-medicine-strength"
              label={MEDICINE_CHECK_STRENGTH_LABEL}
              value={state.manual.strength}
              onChange={(value) =>
                dispatch({ type: 'manual/field', field: 'strength', value })
              }
              disabled={interactionsDisabled}
            />
            <MedicineField
              id="manual-medicine-dose"
              label={MEDICINE_CHECK_PRINTED_DOSE_LABEL}
              value={state.manual.printedDose}
              onChange={(value) =>
                dispatch({ type: 'manual/field', field: 'printedDose', value })
              }
              disabled={interactionsDisabled}
            />
            <div className="flex flex-col gap-space-1">
              <label className="flex min-h-touch-target cursor-pointer items-center gap-space-3 rounded-md border-1 border-neutral-300 bg-surface p-space-3 hover:border-primary-500">
                <input
                  type="checkbox"
                  checked={state.manual.belongsToConsultation}
                  onChange={(event) =>
                    dispatch({ type: 'manual/belongs', value: event.target.checked })
                  }
                  disabled={interactionsDisabled}
                  className="size-icon shrink-0 accent-primary-700"
                />
                <span className="font-body text-body-md text-text-primary">
                  {MEDICINE_CHECK_BELONGS_LABEL}
                </span>
              </label>
              <p className="font-body text-caption text-text-secondary">
                {MEDICINE_CHECK_BELONGS_HINT}
              </p>
            </div>
            {state.manualError && (
              <p
                role="alert"
                className="rounded-md border-1 border-error-300 bg-error-100 p-space-3 font-body text-body-md text-error-900"
              >
                {state.manualError}
              </p>
            )}
            <button
              type="button"
              onClick={handleManualSave}
              disabled={interactionsDisabled || !canSaveManual(state.manual, state.manualSaving)}
              className={PRIMARY_BUTTON_CLASS}
            >
              {state.manualSaving
                ? MEDICINE_CHECK_MANUAL_SAVING_LABEL
                : MEDICINE_CHECK_MANUAL_SUBMIT_LABEL}
            </button>
            <button
              type="button"
              onClick={() => dispatch({ type: 'manual/close' })}
              disabled={state.manualSaving}
              className={SECONDARY_BUTTON_CLASS}
            >
              {MEDICINE_CHECK_MANUAL_BACK_LABEL}
            </button>
          </div>
        ) : (
          <>
            <div className="flex flex-col gap-space-2">
              <label
                htmlFor="prescription-photo-input"
                className={`flex min-h-control cursor-pointer items-center justify-center gap-space-2 rounded-md border-1 border-dashed border-primary-500 bg-primary-100 px-space-4 py-space-3 text-center font-body text-label text-primary-900 ${
                  interactionsDisabled ? 'cursor-not-allowed opacity-60' : ''
                }`}
              >
                <CameraIcon className="size-icon shrink-0" />
                <span>{MEDICINE_CHECK_UPLOAD_LABEL}</span>
              </label>
              <input
                ref={fileInputRef}
                id="prescription-photo-input"
                type="file"
                accept="image/jpeg,image/png,image/webp"
                disabled={interactionsDisabled}
                onChange={(event) => {
                  handleFileChange(event.target.files?.[0] ?? null);
                  event.target.value = '';
                }}
                className="sr-only"
              />
              <p className="font-body text-caption text-text-secondary">
                {MEDICINE_CHECK_UPLOAD_HINT}
              </p>
              {state.selectedPhotoName && (
                <p className="font-body text-caption text-text-secondary">
                  {MEDICINE_CHECK_SELECTED_PREFIX} {state.selectedPhotoName}
                </p>
              )}
              {state.reading && (
                <p role="status" aria-live="polite" className="font-body text-body-md text-primary-900">
                  {MEDICINE_CHECK_READING_STATUS}
                </p>
              )}
              <button
                type="button"
                onClick={() => dispatch({ type: 'manual/open' })}
                disabled={busy}
                className={SECONDARY_BUTTON_CLASS}
              >
                {MEDICINE_CHECK_MANUAL_OPEN_LABEL}
              </button>
            </div>

            {state.uploadError && (
              <div
                role="alert"
                className="flex flex-col gap-space-3 rounded-md border-1 border-error-300 bg-error-100 p-space-3"
              >
                <p className="flex items-start gap-space-2 font-body text-body-md text-error-900">
                  <AlertCircleIcon className="mt-space-1 size-icon shrink-0 text-error-700" />
                  <span>{state.uploadError}</span>
                </p>
                {selectedFile && !state.reading && (
                  <button
                    type="button"
                    onClick={() => void submitPhoto(selectedFile)}
                    disabled={!isOnline}
                    className={SECONDARY_BUTTON_CLASS}
                  >
                    <RetryIcon className="size-icon shrink-0" />
                    <span>{MEDICINE_CHECK_RETRY_LABEL}</span>
                  </button>
                )}
              </div>
            )}

            {state.unreadable && (
              <div
                role="alert"
                data-prescription-photo-state="unreadable"
                className="flex flex-col gap-space-3 rounded-md border-1 border-warning-500 bg-warning-100 p-space-3"
              >
                <p className="flex items-start gap-space-2 font-body text-body-md text-warning-900">
                  <AlertTriangleIcon className="mt-space-1 size-icon shrink-0 text-warning-700" />
                  <span>
                    <span className="font-medium">{MEDICINE_CHECK_UNREADABLE_TITLE}.</span>{' '}
                    {MEDICINE_CHECK_UNREADABLE_MESSAGE}
                  </span>
                </p>
                <div className="flex flex-col gap-space-2 phablet:flex-row">
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={interactionsDisabled}
                    className={SECONDARY_BUTTON_CLASS}
                  >
                    {MEDICINE_CHECK_RETAKE_LABEL}
                  </button>
                  <button
                    type="button"
                    onClick={() => dispatch({ type: 'manual/open' })}
                    disabled={busy}
                    className={SECONDARY_BUTTON_CLASS}
                  >
                    {MEDICINE_CHECK_MANUAL_OPEN_LABEL}
                  </button>
                </div>
              </div>
            )}

            {state.phase === 'loading' && (
              <p
                role="status"
                aria-live="polite"
                aria-busy="true"
                className="font-body text-body-md text-text-secondary"
              >
                {MEDICINE_CHECK_LOADING_LABEL}
              </p>
            )}

            {state.phase === 'loadError' && (
              <div
                role="alert"
                className="flex flex-col gap-space-3 rounded-md border-1 border-error-300 bg-error-100 p-space-3"
              >
                <p className="font-body text-body-md text-error-900">
                  {state.loadError}
                </p>
                <button
                  type="button"
                  onClick={() => void loadChecks()}
                  disabled={!isOnline || busy}
                  className={SECONDARY_BUTTON_CLASS}
                >
                  <RetryIcon className="size-icon shrink-0" />
                  <span>{MEDICINE_CHECK_RETRY_LABEL}</span>
                </button>
              </div>
            )}

            {cards.map((card, index) => (
              <MedicineCard
                key={card.check.id}
                card={card}
                index={index}
                visitCandidates={visitCandidates}
                actionsDisabled={interactionsDisabled}
                onField={(field, value) =>
                  dispatch({ type: 'card/field', checkId: card.check.id, field, value })
                }
                onBelongs={(value) =>
                  dispatch({ type: 'card/belongs', checkId: card.check.id, value })
                }
                onMismatchChoice={(choice) =>
                  dispatch({ type: 'card/mismatchChoice', checkId: card.check.id, choice })
                }
                onConfirm={() => handleConfirm(card)}
              />
            ))}
          </>
        )}
      </section>
    </div>
  );
}