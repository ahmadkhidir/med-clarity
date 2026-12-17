import { describe, expect, it, vi } from 'vitest';
import { ApiError, MedClarityApiClient } from './client';
import type { MedicineCheck } from './types';

const auth = { accessToken: 'signed-token', sessionKey: 'session-key-1' };

function jsonResponse(status: number, body: unknown): Response {
  return new Response(body === null ? '' : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function makeClient(fetchImpl: typeof fetch) {
  return new MedClarityApiClient({
    baseUrl: 'http://api.test/',
    fetchImpl,
    createCorrelationId: () => 'corr-123',
  });
}

function headersOf(init: RequestInit | undefined): Record<string, string> {
  return (init?.headers ?? {}) as Record<string, string>;
}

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

describe('MedClarity API client medicine checks (C-024-C-027, FEAT-010)', () => {
  it('lists C-024 checks with auth headers ordered by uploadedAt ascending', async () => {
    const later = medicineCheck({ id: 'check-2', consultationId: 'consult/1', uploadedAt: '2026-12-17T11:00:00Z' });
    const earlier = medicineCheck({ id: 'check-1', consultationId: 'consult/1', uploadedAt: '2026-12-17T10:00:00Z' });
    const fetchImpl = vi.fn(async () => jsonResponse(200, { checks: [later, earlier] })) as unknown as typeof fetch;

    const result = await makeClient(fetchImpl).listMedicineChecks('consult/1', { auth });

    expect(result.checks.map((check) => check.id)).toEqual(['check-1', 'check-2']);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult%2F1/medicine-checks');
    expect(init.method).toBe('GET');
    expect(headersOf(init)).toEqual({
      'X-Correlation-ID': 'corr-123',
      Authorization: 'Bearer signed-token',
      'X-Session-Key': 'session-key-1',
    });
  });

  it('rejects a C-024 response whose checks carry invalid confidence or status', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, { checks: [medicineCheck({ confidence: 1.4 })] }),
    ) as unknown as typeof fetch;
    await expect(makeClient(fetchImpl).listMedicineChecks('consult-1', { auth })).rejects.toMatchObject({
      kind: 'invalid-response',
    });
  });

  it('sends C-025 as multipart photo and parses one check per medicine', async () => {
    const checks = [
      medicineCheck({ id: 'check-1' }),
      medicineCheck({ id: 'check-2', medicineName: 'Metformin', strength: '500 mg', status: 'mismatch' }),
    ];
    const fetchImpl = vi.fn(async () => jsonResponse(201, { checks })) as unknown as typeof fetch;
    const photo = new Blob(['jpeg-bytes'], { type: 'image/jpeg' });

    const result = await makeClient(fetchImpl).checkPrescriptionPhoto('consult-1', auth, {
      photo,
      filename: 'pack.jpg',
    });

    expect(result.checks).toHaveLength(2);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult-1/medicine-checks/photo');
    expect(init.method).toBe('POST');
    const form = init.body as FormData;
    expect(form).toBeInstanceOf(FormData);
    const part = form.get('photo') as File;
    expect(part.name).toBe('pack.jpg');
    expect(part.type).toBe('image/jpeg');
  });

  it('rejects a C-025 response with no checks instead of guessing fields', async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(201, { checks: [] })) as unknown as typeof fetch;
    await expect(
      makeClient(fetchImpl).checkPrescriptionPhoto('consult-1', auth, {
        photo: new Blob(['x'], { type: 'image/png' }),
      }),
    ).rejects.toMatchObject({ kind: 'invalid-response' });
  });

  it('blocks a C-025 upload client-side for an unsupported or oversized photo', async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(201, { checks: [medicineCheck()] })) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);
    await expect(
      client.checkPrescriptionPhoto('consult-1', auth, {
        photo: new Blob(['x'], { type: 'image/gif' }),
      }),
    ).rejects.toMatchObject({ status: 422, kind: 'http' });
    await expect(
      client.checkPrescriptionPhoto('consult-1', auth, {
        photo: new Blob([new Uint8Array(10485761)], { type: 'image/png' }),
      }),
    ).rejects.toMatchObject({ status: 422, kind: 'http' });
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it('maps a C-025 422 unreadable envelope to ApiError status and code', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(422, {
        error: {
          code: 'photo_unreadable',
          message: 'Photo is blurry.',
          correlationId: 'corr-server',
          retryable: false,
        },
      }),
    ) as unknown as typeof fetch;
    const failure = await makeClient(fetchImpl)
      .checkPrescriptionPhoto('consult-1', auth, { photo: new Blob(['x'], { type: 'image/jpeg' }) })
      .catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 422, code: 'photo_unreadable', retryable: false });
  });

  it('sends C-026 manual entry trimmed with belongsToConsultation true', async () => {
    const created = medicineCheck({
      belongsToConsultation: true,
      photoObjectKey: null,
      confidence: null,
      expiresAt: null,
      status: 'confirmed',
      confirmedAt: '2026-12-17T10:05:00Z',
    });
    const fetchImpl = vi.fn(async () => jsonResponse(201, created)) as unknown as typeof fetch;

    const result = await makeClient(fetchImpl).createManualMedicineCheck('consult-1', auth, {
      medicineName: '  Amlodipine ',
      strength: ' 5 mg ',
      printedDose: ' 1 tablet once daily ',
      belongsToConsultation: true,
    });

    expect(result).toEqual(created);
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://api.test/consultations/consult-1/medicine-checks/manual');
    expect(JSON.parse(init.body as string)).toEqual({
      medicineName: 'Amlodipine',
      strength: '5 mg',
      printedDose: '1 tablet once daily',
      belongsToConsultation: true,
    });
  });

  it('blocks C-026/C-027 client-side when belongsToConsultation is false or a field is empty', async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(200, medicineCheck())) as unknown as typeof fetch;
    const client = makeClient(fetchImpl);
    await expect(
      client.createManualMedicineCheck('consult-1', auth, {
        medicineName: 'Amlodipine',
        strength: '5 mg',
        printedDose: '1 tablet daily',
        belongsToConsultation: false,
      }),
    ).rejects.toMatchObject({ status: 422, kind: 'http' });
    await expect(
      client.confirmMedicineCheck('consult-1', auth, 'check-1', {
        medicineName: ' ',
        strength: '5 mg',
        printedDose: '1 tablet daily',
        belongsToConsultation: true,
      }),
    ).rejects.toMatchObject({ status: 422, kind: 'http' });
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it('sends C-027 to the encoded check path and parses the confirmed check', async () => {
    const confirmed = medicineCheck({
      id: 'check/1',
      consultationId: 'consult/1',
      belongsToConsultation: true,
      status: 'confirmed',
      confirmedAt: '2026-12-17T10:06:00Z',
    });
    const fetchImpl = vi.fn(async () => jsonResponse(200, confirmed)) as unknown as typeof fetch;

    const result = await makeClient(fetchImpl).confirmMedicineCheck('consult/1', auth, 'check/1', {
      medicineName: 'Amlodipine',
      strength: '5 mg',
      printedDose: '1 tablet once daily in the morning',
      belongsToConsultation: true,
    });

    expect(result.status).toBe('confirmed');
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe(
      'http://api.test/consultations/consult%2F1/medicine-checks/check%2F1/confirm',
    );
    expect(JSON.parse(init.body as string).belongsToConsultation).toBe(true);
  });

  it('rejects a C-027 response for a different medicine check', async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(200, medicineCheck({ id: 'check-other' })),
    ) as unknown as typeof fetch;
    await expect(
      makeClient(fetchImpl).confirmMedicineCheck('consult-1', auth, 'check-1', {
        medicineName: 'Amlodipine',
        strength: '5 mg',
        printedDose: '1 tablet daily',
        belongsToConsultation: true,
      }),
    ).rejects.toMatchObject({ kind: 'invalid-response' });
  });
});