## Screen 2: Consent

**Route:** `/consultations/new/consent`
**Device Classes:** All
**Purpose:** Capture the patient's and the clinician's consent before any recording starts.
**Visual Focus:** The consent summary and the clinician approval control.
**Design note:** The summary, retention, access, and deletion statements own the screen; the patient checkbox and clinician controls follow in one column.
**Entry Points:** [Welcome](01-welcome.md)
**Exit Points:** [Record](03-record.md), [Welcome](01-welcome.md)

### Components

| Component | Type | Purpose | Available On | Priority | Data Source |
|---|---|---|---|---|---|
| App header | Library: App header | Shows the product name and links to History and Settings | All | none | Static |
| Consent summary | Display | Names what is recorded, the retention periods, who can access it, how to delete it, and the clinician's right to decline | All | none | Static |
| Consent script | Display | Shows the sentence the patient can read to the clinician | All | none | Static |
| Play consent summary | Button | Reads the consent summary aloud for the clinician | All | Tertiary | Static |
| Patient consent checkbox | Input (Checkbox) | Confirms the patient's consent | All | none | WRITE[ConsentRecord(patientConsented, patientConsentedAt, consentMethod)] |
| Clinician approve | Button | Captures the clinician's approval, whether given on screen or spoken | All | Primary | WRITE[ConsentRecord(clinicianConsented, clinicianConsentedAt, consentMethod)] |
| Clinician decline | Button | Records the clinician's decline and blocks recording | All | Secondary | WRITE[ConsentRecord(clinicianConsented, declinedAt)] |
| Back to Welcome | Button | Returns to Welcome without recording | All | Tertiary | Static |

### States

| Scope | State | Condition | What the User Sees |
|---|---|---|---|
| Screen | Loading | The consent record is loading | Skeleton for the summary and actions. |
| Screen | Empty | No consent record exists yet | The summary, script, patient checkbox, and disabled clinician controls. |
| Screen | Error | Consent cannot be saved | Inline error with retry; the recorder stays off. |
| Screen | Awaiting patient | The patient has not confirmed | Clinician approve and decline are disabled. |
| Screen | Awaiting clinician | The patient confirmed | Clinician approve and decline are enabled. |
| Screen | Approved | Both parties approved | A brief confirmation appears and the screen opens Record. |
| Screen | Declined | The clinician declined | A recording blocked notice appears with a return to Welcome. |
| Screen | Offline | No connection | Consent cannot be saved; retry; recording remains off. |
