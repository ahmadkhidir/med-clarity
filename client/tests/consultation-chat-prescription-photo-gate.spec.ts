import { expect, test, type Page, type Route, type TestInfo } from '@playwright/test';

/**
 * Phase 9 gate browser acceptance for Consultation Chat prescription photos (screen
 * 04-consultation-chat, FEAT-010, C-024-C-027, NFR-007, NFR-020, NFR-037). Gate journeys
 * rendered at every device class (Mobile, Phablet, Tablet, Desktop) beyond the #123
 * suite: multiple medicines listed separately and confirmed independently, mismatch
 * resolved by choosing the photo medicine, confirmation re-blocked when belonging is
 * unchecked (another patient's photo), manual entry opened from the Open state and
 * surviving close/reopen as unverified with no dose explanation, and the retake path
 * after an unreadable photo. Screenshots capture each gate state per project for
 * visual inspection against the Stitch Consultation Chat design
 * (projects/17458754848807280155: "Add prescription photo" opens the blocking
 * "Check prescription photo" dialog).
 */

const API_PATTERN = /^http:\/\/(localhost|127\.0\.0\.1):8000\/consultations\//;
const ACCESS_TOKEN = 'signed-token-photo';
const SESSION_KEY = 'session-key-photo';
const CONSULTATION_ID = 'consult-photo';
const CHAT_ROUTE = `/consultations/${CONSULTATION_ID}`;

function consultation() {
  return {
    id: CONSULTATION_ID,
    status: 'ready',
    createdAt: '2026-12-14T10:00:00Z',
    updatedAt: '2026-12-14T10:05:00Z',
    followUpDate: null,
    retentionExpiresAt: '2026-12-28T10:00:00Z',
  };
}

function recording() {
  return {
    id: 'recording-photo',
    status: 'transcribed',
    durationSeconds: 372,
    mimeType: 'audio/webm',
    sizeBytes: 2048,
    rejectionReason: null,
    uploadedAt: '2026-12-14T10:00:00Z',
    expiresAt: '2026-12-15T10:00:00Z',
  };
}

function transcripts() {
  return [
    {
      id: 'seg-1',
      consultationId: CONSULTATION_ID,
      recordingId: 'recording-photo',
      speaker: 'clinician',
      startSeconds: 42,
      endSeconds: 55,
      text: 'Take one tablet after breakfast.',
      confidence: 0.91,
      unclear: false,
      createdAt: '2026-12-14T10:05:00Z',
    },
  ];
}

function summaryItems() {
  return [
    {
      id: 'medicine-1',
      summaryId: 'summary-photo',
      section: 'medicines',
      text: 'Amlodipine 5 mg',
      position: 0,
      flags: [],
      genericName: 'Amlodipine',
      createdAt: '2026-12-14T10:06:00Z',
      sources: [
        {
          id: 'source-1',
          summaryItemId: 'medicine-1',
          segmentId: 'seg-1',
          quote: 'Take one tablet after breakfast.',
        },
      ],
    },
  ];
}

function explanationResponse() {
  return {
    explanation: {
      id: 'explanation-photo',
      consultationId: CONSULTATION_ID,
      language: 'en-NG',
      status: 'ready',
      createdAt: '2026-12-14T10:07:00Z',
      updatedAt: '2026-12-14T10:07:30Z',
    },
    statements: [
      {
        id: 'statement-1',
        explanationId: 'explanation-photo',
        section: 'medicines',
        text: 'Take one tablet after breakfast.',
        position: 0,
        createdAt: '2026-12-14T10:07:30Z',
        citations: [
          {
            id: 'explanation-citation-1',
            statementId: 'statement-1',
            segmentId: 'seg-1',
            medicineReferenceId: null,
            referenceField: null,
            quote: 'Take one tablet after breakfast.',
            quoteTranslation: null,
            quoteLanguage: 'en-NG',
            createdAt: '2026-12-14T10:07:30Z',
            quoteStartSeconds: 42,
          },
        ],
      },
    ],
  };
}

function medicineCheck(overrides: Record<string, unknown> = {}) {
  return {
    id: 'check-1',
    consultationId: CONSULTATION_ID,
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

type Reply =
  | { kind: 'json'; status: number; body: unknown }
  | { kind: 'audio'; bytes: number[] };

function json(status: number, body: unknown): Reply {
  return { kind: 'json', status, body };
}

function errorEnvelope(code: string, message: string, retryable: boolean) {
  return { error: { code, message, correlationId: 'corr-server', retryable } };
}

function sequence(replies: Reply[]): () => Reply {
  let index = 0;
  return () => {
    const reply = replies[Math.min(index, replies.length - 1)];
    index += 1;
    return reply;
  };
}

interface RecordedCall {
  method: string;
  path: string;
  body: string | null;
}

interface MockOptions {
  listChecks?: () => Reply;
  photo?: () => Reply;
  manual?: () => Reply;
  confirm?: () => Reply;
}

async function mockPhotoApi(page: Page, options: MockOptions = {}) {
  const listReply = options.listChecks ?? sequence([json(200, { checks: [] })]);
  const photoReply =
    options.photo ??
    sequence([json(201, { checks: [medicineCheck()] })]);
  const manualReply =
    options.manual ??
    sequence([
      json(
        201,
        medicineCheck({
          id: 'manual-1',
          belongsToConsultation: true,
          confirmedAt: '2026-12-17T10:07:00Z',
        }),
      ),
    ]);
  const confirmReply =
    options.confirm ??
    sequence([
      json(
        200,
        medicineCheck({
          belongsToConsultation: true,
          status: 'confirmed',
          confirmedAt: '2026-12-17T10:06:00Z',
        }),
      ),
    ]);
  const calls: RecordedCall[] = [];

  await page.route(/^https?:\/\/(?!localhost|127\.0\.0\.1)/, (route) => route.abort());
  await page.route(API_PATTERN, async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const corsHeaders = {
      'access-control-allow-origin': '*',
      'access-control-allow-methods': 'GET, POST, OPTIONS',
      'access-control-allow-headers':
        'authorization, content-type, x-correlation-id, x-session-key, x-request-token, range',
      'access-control-expose-headers':
        'content-type, content-range, accept-ranges, retry-after',
    };
    if (request.method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: corsHeaders });
      return;
    }
    calls.push({ method: request.method(), path: url.pathname, body: request.postData() });
    const fulfill = async (reply: Reply) => {
      if (reply.kind === 'audio') {
        await route.fulfill({
          status: 200,
          headers: { ...corsHeaders, 'content-type': 'audio/wav', 'accept-ranges': 'bytes' },
          body: Buffer.from(reply.bytes),
        });
        return;
      }
      await route.fulfill({
        status: reply.status,
        headers: { ...corsHeaders, 'content-type': 'application/json' },
        body: JSON.stringify(reply.body),
      });
    };

    const base = `/consultations/${CONSULTATION_ID}`;
    if (url.pathname === base && request.method() === 'GET') {
      await fulfill(json(200, consultation()));
    } else if (url.pathname === `${base}/recording/status`) {
      await fulfill(json(200, { recording: recording() }));
    } else if (url.pathname === `${base}/transcript`) {
      await fulfill(json(200, { segments: transcripts() }));
    } else if (url.pathname === `${base}/summary`) {
      await fulfill(
        json(200, {
          summary: {
            id: 'summary-photo',
            consultationId: CONSULTATION_ID,
            status: 'ready',
            createdAt: '2026-12-14T10:06:00Z',
            updatedAt: '2026-12-14T10:06:00Z',
          },
          items: summaryItems(),
        }),
      );
    } else if (url.pathname === `${base}/explanation`) {
      await fulfill(json(200, explanationResponse()));
    } else if (url.pathname === `${base}/conversation`) {
      await fulfill(json(200, { messages: [] }));
    } else if (url.pathname === `${base}/medicine-checks` && request.method() === 'GET') {
      await fulfill(listReply());
    } else if (
      url.pathname === `${base}/medicine-checks/photo` &&
      request.method() === 'POST'
    ) {
      await fulfill(photoReply());
    } else if (
      url.pathname === `${base}/medicine-checks/manual` &&
      request.method() === 'POST'
    ) {
      await fulfill(manualReply());
    } else if (
      url.pathname.startsWith(`${base}/medicine-checks/`) &&
      url.pathname.endsWith('/confirm') &&
      request.method() === 'POST'
    ) {
      await fulfill(confirmReply());
    } else if (url.pathname === `${base}/recording/audio`) {
      await fulfill({ kind: 'audio', bytes: [1, 2, 3, 4] });
    } else {
      await route.abort('failed');
    }
  });
  return { calls };
}

async function seedFlow(page: Page): Promise<void> {
  await page.addInitScript(
    ({ flow, sessionKey }) => {
      sessionStorage.setItem('medclarity.consultationFlow', JSON.stringify(flow));
      localStorage.setItem('medclarity.sessionKey', sessionKey);
    },
    {
      flow: { consultationId: CONSULTATION_ID, accessToken: ACCESS_TOKEN },
      sessionKey: SESSION_KEY,
    },
  );
}

async function openPhotoDialog(page: Page, testInfo: TestInfo, screenshot = true) {
  await expect(page.locator('main')).toHaveAttribute('data-chat-state', 'explanation');
  await page.getByRole('button', { name: 'Add prescription photo' }).click();
  const dialog = page.getByRole('dialog', { name: 'Check prescription photo' });
  await expect(dialog).toBeVisible();
  if (screenshot) {
    await page.screenshot({ path: testInfo.outputPath('photo-dialog-open.png'), fullPage: false });
  }
  return dialog;
}

const PACK_PHOTO = {
  name: 'pack.jpg',
  mimeType: 'image/jpeg',
  buffer: Buffer.from([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3]),
};

test.describe('Phase 9 gate: Consultation Chat prescription photo (FEAT-010)', () => {
  test('multiple medicines are listed separately and confirmed independently', async ({
    page,
  }, testInfo) => {
    await seedFlow(page);
    const { calls } = await mockPhotoApi(page, {
      photo: sequence([
        json(201, {
          checks: [
            medicineCheck({ id: 'check-1' }),
            medicineCheck({
              id: 'check-2',
              medicineName: 'Metformin',
              strength: '500 mg',
              printedDose: '1 tablet twice daily with meals',
              medicineReferenceId: null,
            }),
          ],
        }),
      ]),
      confirm: sequence([
        json(
          200,
          medicineCheck({
            id: 'check-1',
            belongsToConsultation: true,
            status: 'confirmed',
            confirmedAt: '2026-12-17T10:06:00Z',
          }),
        ),
        json(
          200,
          medicineCheck({
            id: 'check-2',
            medicineName: 'Metformin',
            strength: '500 mg',
            printedDose: '1 tablet twice daily with meals',
            belongsToConsultation: true,
            status: 'confirmed',
            confirmedAt: '2026-12-17T10:07:00Z',
          }),
        ),
      ]),
    });
    await page.goto(CHAT_ROUTE);
    const dialog = await openPhotoDialog(page, testInfo, false);

    await page.locator('input[type="file"]').setInputFiles(PACK_PHOTO);
    const first = dialog.locator('[data-medicine-check="check-1"]');
    const second = dialog.locator('[data-medicine-check="check-2"]');
    await expect(first.getByLabel('Medicine name')).toHaveValue('Amlodipine');
    await expect(second.getByLabel('Medicine name')).toHaveValue('Metformin');
    await expect(second.getByLabel('Strength')).toHaveValue('500 mg');
    await expect(second.getByLabel('Printed dose')).toHaveValue(
      '1 tablet twice daily with meals',
    );
    await page.screenshot({
      path: testInfo.outputPath('gate-photo-multiple.png'),
      fullPage: false,
    });

    // Confirm the first medicine only; the second card stays editable and blocked.
    await first.getByLabel('This medicine is for this consultation').check();
    await first.getByRole('button', { name: 'Confirm medicine' }).click();
    await expect(first.getByText('Confirmed')).toBeVisible();
    await expect(first.getByLabel('Medicine name')).toHaveCount(0);
    await expect(second.getByLabel('Medicine name')).toHaveValue('Metformin');
    await expect(second.getByRole('button', { name: 'Confirm medicine' })).toBeDisabled();
    await page.screenshot({
      path: testInfo.outputPath('gate-photo-multiple-first-confirmed.png'),
      fullPage: false,
    });

    await second.getByLabel('This medicine is for this consultation').check();
    await second.getByRole('button', { name: 'Confirm medicine' }).click();
    await expect(second.getByText('Confirmed')).toBeVisible();

    const confirmCalls = calls.filter((call) => call.path.endsWith('/confirm'));
    expect(confirmCalls).toHaveLength(2);
    expect(JSON.parse(confirmCalls[0]?.body ?? '{}')).toMatchObject({
      medicineName: 'Amlodipine',
      belongsToConsultation: true,
    });
    expect(JSON.parse(confirmCalls[1]?.body ?? '{}')).toMatchObject({
      medicineName: 'Metformin',
      belongsToConsultation: true,
    });
  });

  test('mismatch: choosing the photo medicine sends the photo value on confirm', async ({
    page,
  }, testInfo) => {
    await seedFlow(page);
    const { calls } = await mockPhotoApi(page, {
      photo: sequence([
        json(201, {
          checks: [
            medicineCheck({
              id: 'check-mismatch',
              status: 'mismatch',
              medicineName: 'Metformin',
              strength: '500 mg',
              printedDose: '1 tablet twice daily with meals',
              medicineReferenceId: null,
            }),
          ],
        }),
      ]),
      confirm: sequence([
        json(
          200,
          medicineCheck({
            id: 'check-mismatch',
            medicineName: 'Metformin',
            strength: '500 mg',
            printedDose: '1 tablet twice daily with meals',
            belongsToConsultation: true,
            status: 'confirmed',
            confirmedAt: '2026-12-17T10:06:00Z',
          }),
        ),
      ]),
    });
    await page.goto(CHAT_ROUTE);
    const dialog = await openPhotoDialog(page, testInfo, false);

    await page.locator('input[type="file"]').setInputFiles(PACK_PHOTO);
    await expect(dialog.getByText(/This photo does not match your visit/)).toBeVisible();
    await expect(
      dialog.getByText('Choose which medicine the clinician prescribed before you continue.'),
    ).toBeVisible();
    await page.screenshot({
      path: testInfo.outputPath('gate-photo-mismatch-choice.png'),
      fullPage: false,
    });

    const confirm = dialog.getByRole('button', { name: 'Confirm medicine' });
    await dialog.getByLabel('This medicine is for this consultation').check();
    await expect(confirm).toBeDisabled();
    await dialog.getByLabel(/The medicine in the photo: Metformin 500 mg/).check();
    await expect(confirm).toBeEnabled();
    await confirm.click();

    await expect.poll(() => calls.some((call) => call.path.endsWith('/confirm'))).toBe(true);
    const confirmCall = calls.find((call) => call.path.endsWith('/confirm'));
    expect(JSON.parse(confirmCall?.body ?? '{}')).toMatchObject({
      medicineName: 'Metformin',
      strength: '500 mg',
      belongsToConsultation: true,
    });
    await expect(dialog.getByText('Confirmed')).toBeVisible();
  });

  test("another patient's photo: unchecking belonging re-blocks confirmation", async ({
    page,
  }, testInfo) => {
    await seedFlow(page);
    const { calls } = await mockPhotoApi(page);
    await page.goto(CHAT_ROUTE);
    const dialog = await openPhotoDialog(page, testInfo, false);

    await page.locator('input[type="file"]').setInputFiles(PACK_PHOTO);
    await expect(dialog.getByLabel('Medicine name')).toHaveValue('Amlodipine');

    const belongs = dialog.getByLabel('This medicine is for this consultation');
    const confirm = dialog.getByRole('button', { name: 'Confirm medicine' });
    await belongs.check();
    await expect(confirm).toBeEnabled();

    // The user realizes the photo is not for this consultation: confirmation closes
    // again and no confirm request is ever sent with the other patient's details.
    await belongs.uncheck();
    await expect(confirm).toBeDisabled();
    await expect(
      dialog.getByText('Confirm this medicine is for this consultation before you continue.'),
    ).toBeVisible();
    await page.screenshot({
      path: testInfo.outputPath('gate-photo-belonging-unchecked.png'),
      fullPage: false,
    });
    expect(calls.filter((call) => call.path.endsWith('/confirm'))).toHaveLength(0);
  });

  test('manual entry from Open saves unverified with no dose explanation and survives reopen', async ({
    page,
  }, testInfo) => {
    const manualCheck = medicineCheck({
      id: 'manual-gate-1',
      medicineName: 'Herbal tonic',
      strength: '250 ml',
      printedDose: 'Shake well before use',
      belongsToConsultation: true,
      confidence: null,
      photoObjectKey: null,
      expiresAt: null,
      status: 'unverified',
      medicineReferenceId: null,
      confirmedAt: '2026-12-17T10:07:00Z',
    });
    await seedFlow(page);
    await mockPhotoApi(page, {
      listChecks: sequence([json(200, { checks: [] }), json(200, { checks: [manualCheck] })]),
      manual: sequence([json(201, manualCheck)]),
    });
    await page.goto(CHAT_ROUTE);
    const dialog = await openPhotoDialog(page, testInfo, false);

    await dialog.getByRole('button', { name: 'Type the medicine details instead' }).click();
    await expect(dialog.getByText('Type the medicine details')).toBeVisible();
    await dialog.getByLabel('Medicine name').fill('Herbal tonic');
    await dialog.getByLabel('Strength').fill('250 ml');
    await dialog.getByLabel('Printed dose').fill('Shake well before use');
    const save = dialog.getByRole('button', { name: 'Save medicine' });
    await expect(save).toBeDisabled();
    await dialog.getByLabel('This medicine is for this consultation').check();
    await save.click();

    await expect(dialog.getByText('Unverified')).toBeVisible();
    await expect(
      dialog.getByText(
        'This medicine is not in the medicine reference. Check the pack or ask the clinician.',
      ),
    ).toBeVisible();
    await expect(dialog.getByText('Printed dose: Shake well before use')).toBeVisible();
    await expect(dialog.getByText(/How to use this medicine/)).toHaveCount(0);
    await page.screenshot({
      path: testInfo.outputPath('gate-photo-manual-unverified.png'),
      fullPage: false,
    });

    await dialog.getByRole('button', { name: 'Close' }).click();
    await expect(dialog).toBeHidden();

    const reopened = await openPhotoDialog(page, testInfo, false);
    await expect(reopened.getByText('Printed dose: Shake well before use')).toBeVisible();
    await expect(reopened.getByText('Unverified')).toBeVisible();
    await page.screenshot({
      path: testInfo.outputPath('gate-photo-reopened-saved.png'),
      fullPage: false,
    });
  });

  test('unreadable photo: retake returns to upload and a clear retry shows fields', async ({
    page,
  }, testInfo) => {
    await seedFlow(page);
    await mockPhotoApi(page, {
      photo: sequence([
        json(422, errorEnvelope('photo_unreadable', 'Photo is blurry.', false)),
        json(201, { checks: [medicineCheck()] }),
      ]),
    });
    await page.goto(CHAT_ROUTE);
    const dialog = await openPhotoDialog(page, testInfo, false);

    await page.locator('input[type="file"]').setInputFiles(PACK_PHOTO);
    const alert = dialog.getByRole('alert');
    await expect(alert.getByText(/We could not read this photo/)).toBeVisible();
    await expect(dialog.getByLabel('Medicine name')).toHaveCount(0);
    await page.screenshot({
      path: testInfo.outputPath('gate-photo-unreadable.png'),
      fullPage: false,
    });

    await alert.getByRole('button', { name: 'Take another photo' }).click();
    await page.locator('input[type="file"]').setInputFiles(PACK_PHOTO);
    await expect(dialog.getByLabel('Medicine name')).toHaveValue('Amlodipine');
    await expect(dialog.getByLabel('Strength')).toHaveValue('5 mg');
    await page.screenshot({
      path: testInfo.outputPath('gate-photo-retake-cleared.png'),
      fullPage: false,
    });
  });
});
